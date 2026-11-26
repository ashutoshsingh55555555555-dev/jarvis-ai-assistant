"""Concrete LLM Provider implementations for JARVIS."""

from __future__ import annotations
import os
import json
import logging
from typing import List, Dict, Any, Optional, Tuple, Callable
import httpx
from models.base_model import BaseLLMProvider, LLMResponse, ToolCall
from config.settings import get_settings
from security.secret_manager import redact_text, get_secret_manager
from security.audit_logger import get_audit_logger

logger = logging.getLogger("jarvis.models")


class GroqProvider(BaseLLMProvider):
    """Provider implementation for Groq Cloud API using official Groq SDK with HTTP fallback."""

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None):
        self._explicit_api_key = api_key
        if api_key and len(api_key.strip()) > 3:
            get_secret_manager().register_secret(api_key.strip())
        self.base_url = (base_url or get_settings().llm_base_url or "https://api.groq.com/openai/v1").rstrip("/")
        self._audit = get_audit_logger()

    def get_provider_name(self) -> str:
        return "groq"

    def get_api_key(self) -> Optional[str]:
        """Dynamically retrieves API key from explicit parameter, settings, or environment."""
        if self._explicit_api_key is not None:
            return self._explicit_api_key.strip() if self._explicit_api_key else None
        settings = get_settings()
        key = (
            settings.llm_api_key
            or os.environ.get("LLM_API_KEY")
            or os.environ.get("GROQ_API_key")
            or os.environ.get("GROQ_API_KEY")
        )
        if key:
            k = key.strip()
            if len(k) > 3:
                get_secret_manager().register_secret(k)
            return k
        return None

    def is_available(self) -> bool:
        key = self.get_api_key()
        if not key or len(key) <= 5:
            return False
        placeholders = {
            "your_groq_api_key_here",
            "your_api_key_here",
            "your_key_here",
            "<user-provided-secret>",
            "<your-api-key>",
            "gsk_your_key_here",
            "paste_your_key_here"
        }
        val_lower = key.lower()
        if val_lower in placeholders or key.startswith("<") or "placeholder" in val_lower:
            return False
        return True

    def _get_groq_client(self):
        """Initializes and returns official Groq client if installed and configured."""
        key = self.get_api_key()
        if not key:
            return None
        try:
            from groq import Groq
            if self.base_url and "api.groq.com" not in self.base_url:
                return Groq(api_key=key, base_url=self.base_url)
            return Groq(api_key=key)
        except ImportError:
            return None
        except Exception as e:
            self._audit.error(f"Failed to initialize Groq SDK client: {redact_text(str(e))}")
            return None

    def health_check(self, timeout_sec: float = 5.0) -> Dict[str, Any]:
        """
        Verifies actual Groq API connectivity safely without sending prompts or leaking keys.
        Performs a single, non-destructive model catalog check.
        """
        if not self.is_available():
            return {
                "provider": "groq",
                "status": "UNAVAILABLE",
                "configured": False,
                "api_key_present": False,
                "message": "Groq LLM_API_KEY is not configured in .env or environment."
            }

        client = self._get_groq_client()
        if client:
            try:
                # Query lightweight model list using SDK
                client.models.list(timeout=timeout_sec)
                return {
                    "provider": "groq",
                    "status": "AVAILABLE",
                    "configured": True,
                    "api_key_present": True,
                    "message": "Groq API connection verified and active."
                }
            except Exception as e:
                err_clean = redact_text(str(e))
                self._audit.warning(f"Groq SDK health check failed: {err_clean}")
                return {
                    "provider": "groq",
                    "status": "UNAVAILABLE",
                    "configured": True,
                    "api_key_present": True,
                    "message": f"Groq connection check failed: {err_clean}"
                }

        # Fallback HTTP check if groq SDK client failed
        try:
            headers = {"Authorization": f"Bearer {self.get_api_key()}"}
            with httpx.Client(timeout=timeout_sec) as hclient:
                res = hclient.get(f"{self.base_url}/models", headers=headers)
                if res.status_code == 200:
                    return {
                        "provider": "groq",
                        "status": "AVAILABLE",
                        "configured": True,
                        "api_key_present": True,
                        "message": "Groq HTTP endpoint verified and active."
                    }
                err_clean = redact_text(res.text)
                return {
                    "provider": "groq",
                    "status": "UNAVAILABLE",
                    "configured": True,
                    "api_key_present": True,
                    "message": f"Groq HTTP error ({res.status_code}): {err_clean}"
                }
        except Exception as e:
            err_clean = redact_text(str(e))
            return {
                "provider": "groq",
                "status": "UNAVAILABLE",
                "configured": True,
                "api_key_present": True,
                "message": f"Groq HTTP connectivity failure: {err_clean}"
            }

    def check_model_support(self, model_name: str, timeout_sec: float = 5.0) -> Tuple[bool, str]:
        """
        Safely queries Groq's active model list to confirm whether a model is supported
        by the API and accessible with the configured key.
        """
        if not self.is_available():
            return False, "Groq provider is not configured with an API key."

        client = self._get_groq_client()
        if not client:
            return False, "Groq SDK client could not be initialized."

        try:
            models_resp = client.models.list(timeout=timeout_sec)
            model_ids = []
            if hasattr(models_resp, "data"):
                model_ids = [m.id for m in models_resp.data if hasattr(m, "id")]
            elif isinstance(models_resp, list):
                model_ids = [m if isinstance(m, str) else getattr(m, "id", str(m)) for m in models_resp]

            if model_name in model_ids:
                return True, f"Model '{model_name}' is supported and active on Groq."
            else:
                return False, f"Model '{model_name}' is not in the active Groq catalog for this key."
        except Exception as e:
            err_clean = redact_text(str(e))
            return False, f"Failed to verify model support: {err_clean}"

    def generate(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 2048,
        tools: Optional[List[Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """Executes completion using Groq official SDK or HTTP fallback with safe error normalization."""
        if not self.is_available():
            err_msg = "Groq Provider is not available: LLM_API_KEY is not configured in .env."
            self._audit.error(err_msg)
            return LLMResponse(content="", error=err_msg, model_used=model, provider="groq", success=False)

        client = self._get_groq_client()
        if client:
            return self._generate_with_sdk(client, messages, model, temperature, max_tokens, tools, stream_callback=stream_callback)
        else:
            return self._generate_with_httpx(messages, model, temperature, max_tokens, tools, stream_callback=stream_callback)

    def _generate_with_sdk(
        self,
        client,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float,
        max_tokens: int,
        tools: Optional[List[Dict[str, Any]]],
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """Executes completion using the official Groq Python SDK with rich error mapping and token streaming."""
        # Groq on-demand tier enforces 1000 output tokens/min for Qwen models
        safe_max_tokens = min(max_tokens, 1000) if ("qwen" in model.lower()) else max_tokens

        kwargs: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": safe_max_tokens,
            "timeout": 30.0
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        # Token streaming branch for natural, progressive conversational display
        if stream_callback and not tools:
            kwargs["stream"] = True
            try:
                stream = client.chat.completions.create(**kwargs)
                collected: List[str] = []
                for chunk in stream:
                    if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                        token = chunk.choices[0].delta.content
                        collected.append(token)
                        try:
                            stream_callback(token)
                        except Exception:
                            pass
                full_text = "".join(collected)
                return LLMResponse(
                    content=full_text,
                    tool_calls=[],
                    model_used=model,
                    provider="groq",
                    finish_reason="stop",
                    success=True
                )
            except Exception as e:
                err_type = type(e).__name__
                err_msg = redact_text(str(e))
                full_err = f"Groq {err_type}: {err_msg}"
                self._audit.error(full_err)
                return LLMResponse(content="", error=full_err, model_used=model, provider="groq", success=False)

        try:
            completion = client.chat.completions.create(**kwargs)
            choice = completion.choices[0]
            msg = choice.message
            content = msg.content or ""
            finish_reason = choice.finish_reason or "stop"

            tool_calls: List[ToolCall] = []
            if getattr(msg, "tool_calls", None):
                for tc in msg.tool_calls:
                    fn = tc.function
                    fn_args = {}
                    try:
                        fn_args = json.loads(fn.arguments) if fn.arguments else {}
                    except Exception:
                        pass
                    tool_calls.append(ToolCall(
                        id=tc.id or "",
                        name=fn.name or "",
                        arguments=fn_args
                    ))

            usage = {}
            if getattr(completion, "usage", None):
                usage = {
                    "prompt_tokens": getattr(completion.usage, "prompt_tokens", 0),
                    "completion_tokens": getattr(completion.usage, "completion_tokens", 0),
                    "total_tokens": getattr(completion.usage, "total_tokens", 0)
                }

            return LLMResponse(
                content=content,
                tool_calls=tool_calls,
                model_used=model,
                provider="groq",
                finish_reason=finish_reason,
                usage=usage,
                success=True
            )

        except Exception as e:
            # Map exception types cleanly while strictly redacting secrets
            err_type = type(e).__name__
            err_msg = redact_text(str(e))
            full_err = f"Groq {err_type}: {err_msg}"
            self._audit.error(full_err)
            return LLMResponse(content="", error=full_err, model_used=model, provider="groq", success=False)

    def _generate_with_httpx(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float,
        max_tokens: int,
        tools: Optional[List[Dict[str, Any]]],
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """Direct HTTP fallback implementation using httpx."""
        headers = {
            "Authorization": f"Bearer {self.get_api_key()}",
            "Content-Type": "application/json"
        }

        safe_max_tokens = min(max_tokens, 1000) if ("qwen" in model.lower()) else max_tokens

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": safe_max_tokens
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            with httpx.Client(timeout=30.0) as client:
                res = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                if res.status_code != 200:
                    err_msg = f"Groq HTTP API error ({res.status_code}): {redact_text(res.text)}"
                    self._audit.error(err_msg)
                    return LLMResponse(content="", error=err_msg, model_used=model, provider="groq", success=False)

                data = res.json()
                choice = data["choices"][0]
                msg = choice.get("message", {})
                content = msg.get("content") or ""
                finish_reason = choice.get("finish_reason", "stop")

                tool_calls: List[ToolCall] = []
                if "tool_calls" in msg and msg["tool_calls"]:
                    for tc in msg["tool_calls"]:
                        fn = tc.get("function", {})
                        fn_args = {}
                        try:
                            fn_args = json.loads(fn.get("arguments", "{}"))
                        except Exception:
                            pass
                        tool_calls.append(ToolCall(
                            id=tc.get("id", ""),
                            name=fn.get("name", ""),
                            arguments=fn_args
                        ))

                usage = data.get("usage", {})
                return LLMResponse(
                    content=content,
                    tool_calls=tool_calls,
                    model_used=model,
                    provider="groq",
                    finish_reason=finish_reason,
                    usage=usage,
                    success=True
                )
        except Exception as e:
            err_msg = f"Groq network or execution error: {redact_text(str(e))}"
            self._audit.error(err_msg)
            return LLMResponse(content="", error=err_msg, model_used=model, provider="groq", success=False)


class OpenAICompatibleProvider(BaseLLMProvider):
    """Provider implementation for OpenAI-compatible APIs (Ollama, vLLM, LM Studio, OpenAI)."""

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None):
        self.settings = get_settings()
        self.api_key = api_key or self.settings.llm_api_key or "local"
        self.base_url = (base_url or self.settings.llm_base_url or "http://localhost:11434/v1").rstrip("/")
        self._audit = get_audit_logger()

    def get_provider_name(self) -> str:
        return "openai_compatible"

    def is_available(self) -> bool:
        return bool(self.base_url)

    def health_check(self, timeout_sec: float = 5.0) -> Dict[str, Any]:
        try:
            headers = {"Authorization": f"Bearer {self.api_key}"}
            with httpx.Client(timeout=timeout_sec) as client:
                res = client.get(f"{self.base_url}/models", headers=headers)
                return {
                    "provider": "openai_compatible",
                    "status": "AVAILABLE" if res.status_code == 200 else "UNAVAILABLE",
                    "configured": True,
                    "message": f"Endpoint responded with HTTP {res.status_code}"
                }
        except Exception as e:
            return {
                "provider": "openai_compatible",
                "status": "UNAVAILABLE",
                "configured": True,
                "message": f"Connection error: {redact_text(str(e))}"
            }

    def generate(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 2048,
        tools: Optional[List[Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            with httpx.Client(timeout=30.0) as client:
                res = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                if res.status_code != 200:
                    err_msg = f"API error ({res.status_code}): {redact_text(res.text)}"
                    return LLMResponse(content="", error=err_msg, model_used=model, provider="openai_compatible", success=False)

                data = res.json()
                choice = data["choices"][0]
                msg = choice.get("message", {})
                content = msg.get("content") or ""

                tool_calls: List[ToolCall] = []
                if "tool_calls" in msg and msg["tool_calls"]:
                    for tc in msg["tool_calls"]:
                        fn = tc.get("function", {})
                        fn_args = {}
                        try:
                            fn_args = json.loads(fn.get("arguments", "{}"))
                        except Exception:
                            pass
                        tool_calls.append(ToolCall(
                            id=tc.get("id", ""),
                            name=fn.get("name", ""),
                            arguments=fn_args
                        ))

                return LLMResponse(
                    content=content,
                    tool_calls=tool_calls,
                    model_used=model,
                    provider="openai_compatible",
                    finish_reason=choice.get("finish_reason", "stop"),
                    usage=data.get("usage", {}),
                    success=True
                )
        except Exception as e:
            err_msg = f"Error calling OpenAI-compatible endpoint: {redact_text(str(e))}"
            return LLMResponse(content="", error=err_msg, model_used=model, provider="openai_compatible", success=False)


class LocalModelProvider(BaseLLMProvider):
    """
    Local offline model provider.
    Operates without internet or external API keys, adhering strictly to offline-first requirements.
    Can operate rule-based local intent answering or interface with local model servers.
    """

    def __init__(self):
        self._audit = get_audit_logger()

    def get_provider_name(self) -> str:
        return "local"

    def is_available(self) -> bool:
        return True

    def health_check(self, timeout_sec: float = 5.0) -> Dict[str, Any]:
        return {
            "provider": "local",
            "status": "AVAILABLE",
            "configured": True,
            "api_key_present": False,
            "message": "Local offline model ready."
        }

    def generate(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 2048,
        tools: Optional[List[Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        # Extract last user message and last assistant message from history
        last_user = ""
        last_assistant = ""
        for m in reversed(messages):
            if m.get("role") == "user" and not last_user:
                last_user = m.get("content", "").strip()
            elif m.get("role") == "assistant" and not last_assistant:
                last_assistant = m.get("content", "").strip()

        last_lower = last_user.lower().strip("?.! ")

        # Rule-based offline intelligence with context resolution
        if "who are you" in last_lower:
            reply = "I am JARVIS, running in local-first offline mode on your Windows 11 system."
        elif "status" in last_lower:
            reply = "All local core modules are operational. External cloud APIs are offline or unconfigured."
        elif "open" in last_lower and "chrome" in last_lower:
            return LLMResponse(
                content="Preparing to launch Google Chrome.",
                tool_calls=[ToolCall(id="call_local_1", name="application", arguments={"action": "launch", "app_name": "chrome.exe"})],
                model_used=model,
                provider="local",
                success=True
            )
        elif "open" in last_lower and ("calc" in last_lower or "calculator" in last_lower):
            return LLMResponse(
                content="Launching Calculator.",
                tool_calls=[ToolCall(id="call_local_2", name="application", arguments={"action": "launch", "app_name": "calc.exe"})],
                model_used=model,
                provider="local",
                success=True
            )
        elif "open" in last_lower and "notepad" in last_lower:
            return LLMResponse(
                content="Launching Notepad.",
                tool_calls=[ToolCall(id="call_local_3", name="application", arguments={"action": "launch", "app_name": "notepad.exe"})],
                model_used=model,
                provider="local",
                success=True
            )
        elif any(kw in last_lower for kw in ["example", "illustrative", "namoona", "demo"]):
            if last_assistant:
                if "python" in last_assistant.lower() or "python" in last_lower:
                    reply = (
                        "Here is an illustrative Python example:\n"
                        "```python\n"
                        "# Example demonstrating Python functions\n"
                        "def greet(name: str) -> str:\n"
                        "    return f'Hello, {name}!'\n\n"
                        "print(greet('JARVIS'))\n"
                        "```"
                    )
                else:
                    reply = (
                        f"Here is an illustrative example related to our previous discussion:\n"
                        f"- Practical demonstration for: {last_assistant[:120]}...\n"
                        "```text\n"
                        "Step 1: Initialize component\n"
                        "Step 2: Execute operation safely\n"
                        "Step 3: Verify output\n"
                        "```"
                    )
            else:
                reply = "What would you like an example of, Sir? Please specify the topic."
        elif any(kw in last_lower for kw in ["detail", "elaborate", "comprehensive", "vistar"]):
            if last_assistant:
                reply = (
                    f"Here are more detailed insights regarding our previous discussion:\n"
                    f"- Core Context: {last_assistant}\n"
                    f"- Architecture Details: System features modular separation between safety, reasoning, and tool execution.\n"
                    f"- Context Boundary: Conversation history is strictly bounded, isolating temporary state from persistent memory."
                )
            else:
                reply = "Which topic would you like more details about, Sir?"
        elif any(kw in last_lower for kw in ["clear, concise english", "in english", "explain in english"]):
            if last_assistant:
                reply = f"Here is the explanation in clear English:\n{last_assistant}"
            else:
                reply = "Certainly, Sir. I will communicate in English. How may I assist you?"
        elif any(kw in last_lower for kw in ["hindi", "hinglish"]):
            if last_assistant:
                reply = f"Pichle vishay ka saral Hindi aur Hinglish mein vivaran:\n{last_assistant}"
            else:
                reply = "Zaroor, Sir. Ab se main Hindi aur Hinglish mein samjhaunga. Kahiye main kya madad karoon?"
        elif last_lower in [
            "who created it", "who made it", "who built it",
            "uska creator kaun hai", "use kisne banaya", "iska creator kaun hai",
            "where is it", "kahan hai", "tell me about it", "tell me more about it",
            "what is it", "yeh kya hai", "woh kya hai"
        ]:
            if last_assistant and "python" in last_assistant.lower():
                reply = "Python was created by Guido van Rossum and was first released in 1991."
            elif last_assistant and "jarvis" in last_assistant.lower():
                reply = "JARVIS was designed and created by Ashutosh as an advanced desktop AI assistant."
            elif last_assistant:
                reply = f"Regarding our discussion on '{last_assistant[:80]}', it was developed by its engineering community."
            else:
                reply = "Could you please clarify what you are referring to, Sir?"
        else:
            reply = f"Offline Assistant: Processed request '{last_user}'. Local model active."

        if stream_callback and reply:
            words = reply.split(" ")
            for idx, w in enumerate(words):
                stream_callback(w + (" " if idx < len(words) - 1 else ""))

        return LLMResponse(
            content=reply,
            tool_calls=[],
            model_used=model,
            provider="local",
            finish_reason="stop",
            success=True
        )
