"""Secret management and redaction utilities for JARVIS."""

from __future__ import annotations
import re
from typing import Set, Optional
from config.settings import get_settings


class SecretManager:
    """Manages secret registry and redacts sensitive credentials from strings, logs, and outputs."""

    _instance: Optional[SecretManager] = None

    def __init__(self):
        self._registered_secrets: Set[str] = set()
        self._load_from_settings()

    @classmethod
    def get_instance(cls) -> SecretManager:
        if cls._instance is None:
            cls._instance = SecretManager()
        return cls._instance

    def _load_from_settings(self) -> None:
        """Loads secrets from settings to ensure automatic redaction."""
        settings = get_settings()
        for key in [settings.llm_api_key, settings.vision_api_key, settings.web_search_api_key]:
            if key and len(key.strip()) > 3:
                self.register_secret(key.strip())

    def register_secret(self, secret: str) -> None:
        """Registers a secret string to be masked in all outputs."""
        if secret and len(secret) >= 4:
            self._registered_secrets.add(secret)

    def mask_secret(self, secret: str) -> str:
        """Masks a secret showing the first 4 characters and ending with asterisks."""
        if not secret:
            return ""
        if len(secret) <= 6:
            return "***"
        return f"{secret[:4]}...***"

    def redact(self, text: str) -> str:
        """Redacts registered secrets and common token patterns from arbitrary text."""
        if not text:
            return ""

        # Dynamically refresh registered secrets from settings
        try:
            self._load_from_settings()
        except Exception:
            pass

        redacted = str(text)

        # 1. Mask exact registered secrets
        for secret in list(self._registered_secrets):
            if secret in redacted:
                masked = self.mask_secret(secret)
                redacted = redacted.replace(secret, masked)

        # 2. Mask common token patterns (OpenAI, Groq, Anthropic, Bearer tokens)
        patterns = [
            (r"(gsk_[a-zA-Z0-9_-]{10,})", r"gsk_***REDACTED***"),
            (r"(sk-[a-zA-Z0-9_-]{10,})", r"sk-***REDACTED***"),
            (r"(Bearer\s+)[a-zA-Z0-9_\-\.]{15,}", r"\1***REDACTED_TOKEN***"),
            (r"(api[_-]?key[\"']?\s*[:=]\s*[\"']?)([a-zA-Z0-9_\-]{8,})", r"\1***REDACTED***"),
            (r"(password[\"']?\s*[:=]\s*[\"']?)([^\s\"',]+)", r"\1***REDACTED***")
        ]

        for pattern, replacement in patterns:
            redacted = re.sub(pattern, replacement, redacted, flags=re.IGNORECASE)

        return redacted


_secret_manager = SecretManager.get_instance()


def get_secret_manager() -> SecretManager:
    """Returns singleton SecretManager instance."""
    return SecretManager.get_instance()


def redact_text(text: str) -> str:
    """Convenience function to redact secrets from text."""
    return _secret_manager.redact(text)
