"""Provider registry for AI models in JARVIS."""

from __future__ import annotations
from typing import Dict, Optional, Type
from models.base_model import BaseLLMProvider
from models.llm_provider import GroqProvider, OpenAICompatibleProvider, LocalModelProvider
from security.audit_logger import get_audit_logger


class ProviderRegistry:
    """Registry maintaining available LLM and vision providers."""

    _instance: Optional[ProviderRegistry] = None

    def __init__(self):
        self._providers: Dict[str, BaseLLMProvider] = {}
        self._audit = get_audit_logger()
        self._register_default_providers()

    @classmethod
    def get_instance(cls) -> ProviderRegistry:
        if cls._instance is None:
            cls._instance = ProviderRegistry()
        return cls._instance

    def _register_default_providers(self) -> None:
        """Initializes default built-in providers."""
        self.register_provider("groq", GroqProvider())
        self.register_provider("openai_compatible", OpenAICompatibleProvider())
        self.register_provider("local", LocalModelProvider())

    def register_provider(self, name: str, provider: BaseLLMProvider) -> None:
        """Registers a provider instance."""
        clean_name = name.lower().strip()
        self._providers[clean_name] = provider
        self._audit.debug(f"Registered LLM Provider: '{clean_name}'")

    def get_provider(self, name: str) -> Optional[BaseLLMProvider]:
        """Retrieves provider by identifier."""
        clean_name = name.lower().strip()
        return self._providers.get(clean_name)

    def list_providers(self) -> Dict[str, bool]:
        """Returns map of provider names to their availability status."""
        return {name: prov.is_available() for name, prov in self._providers.items()}


_provider_registry: Optional[ProviderRegistry] = None


def get_provider_registry() -> ProviderRegistry:
    global _provider_registry
    if _provider_registry is None:
        _provider_registry = ProviderRegistry.get_instance()
    return _provider_registry
