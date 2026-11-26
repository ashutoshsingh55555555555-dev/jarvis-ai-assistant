"""Multimodal screen analysis and vision reasoning engine for JARVIS."""

from __future__ import annotations
import httpx
from typing import Dict, Any, Optional
from config.settings import get_settings
from security.audit_logger import get_audit_logger
from security.secret_manager import redact_text
from core.safety import get_safety_defense


class ScreenAnalyzer:
    """Analyzes desktop screenshot buffers using configured vision models."""

    def __init__(self):
        self.settings = get_settings()
        self._audit = get_audit_logger()
        self.safety = get_safety_defense()

    def analyze_image_base64(self, b64_image: str, prompt: str = "Describe what is currently visible on screen.") -> str:
        """Sends base64 image and question to vision provider."""
        if not b64_image:
            return "No screen capture available to analyze."

        # Privacy mode check
        if self.settings.privacy_mode:
            return "Vision analysis blocked: Privacy Mode is currently active in configuration."

        # Verify API configuration
        api_key = self.settings.vision_api_key or self.settings.llm_api_key
        if not api_key:
            return (
                "Vision analysis is currently unavailable: No VISION_API_KEY or LLM_API_KEY configured. "
                "Configure your key in .env to enable multimodal screen understanding."
            )

        provider = self.settings.vision_provider.lower().strip()
        model = self.settings.vision_model

        if provider == "groq":
            return self._call_groq_vision(b64_image, prompt, api_key, model)
        else:
            return f"Vision provider '{provider}' is not currently configured for cloud analysis."

    def _call_groq_vision(self, b64_image: str, prompt: str, api_key: str, model: str) -> str:
        """Calls Groq multimodal endpoint with base64 data URI."""
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        data_uri = f"data:image/jpeg;base64,{b64_image}"

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_uri}}
                    ]
                }
            ],
            "max_tokens": 1024
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                res = client.post(url, headers=headers, json=payload)
                if res.status_code != 200:
                    err_msg = f"Vision API error ({res.status_code}): {redact_text(res.text)}"
                    self._audit.error(err_msg)
                    return f"Vision model encountered an error: {err_msg}"

                data = res.json()
                content = data["choices"][0]["message"]["content"]
                return self.safety.wrap_untrusted_content(content, source_name="vision_analysis")
        except Exception as e:
            err = f"Vision analysis request failed: {redact_text(str(e))}"
            self._audit.error(err)
            return err
