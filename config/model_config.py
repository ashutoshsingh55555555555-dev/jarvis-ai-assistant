"""Model specifications, capabilities, and routing configuration for JARVIS."""

from __future__ import annotations
from enum import Enum
from typing import Dict, Optional, List
from pydantic import BaseModel, Field
from config.settings import get_settings


class ModelRole(str, Enum):
    GENERAL = "general"
    FAST = "fast"
    VISION = "vision"
    EMBEDDING = "embedding"


class ProviderType(str, Enum):
    GROQ = "groq"
    OPENAI_COMPATIBLE = "openai_compatible"
    LOCAL = "local"
    MOCK = "mock"


class ModelSpec(BaseModel):
    name: str
    provider: ProviderType
    role: ModelRole
    context_window: int = 8192
    supports_vision: bool = False
    supports_tools: bool = True
    supports_streaming: bool = True
    description: str = ""


class ModelConfig:
    """Manages model catalog, active assignments, and fallback constraints."""

    KNOWN_MODELS: Dict[str, ModelSpec] = {
        # Groq active catalog models
        "qwen/qwen3.8-27b": ModelSpec(
            name="qwen/qwen3.8-27b",
            provider=ProviderType.GROQ,
            role=ModelRole.GENERAL,
            context_window=32768,
            supports_vision=False,
            supports_tools=True,
            description="Qwen 3.8 27B high-performance model on Groq"
        ),
        "openai/gpt-oss-120b": ModelSpec(
            name="openai/gpt-oss-120b",
            provider=ProviderType.GROQ,
            role=ModelRole.GENERAL,
            context_window=128000,
            supports_vision=False,
            supports_tools=True,
            description="GPT-OSS 120B reasoning model on Groq"
        ),
        "openai/gpt-oss-20b": ModelSpec(
            name="openai/gpt-oss-20b",
            provider=ProviderType.GROQ,
            role=ModelRole.FAST,
            context_window=128000,
            supports_vision=False,
            supports_tools=True,
            description="Ultra-fast GPT-OSS 20B routing and conversation model on Groq"
        ),
        # Legacy / Alternative Groq models
        "llama-3.3-70b-versatile": ModelSpec(
            name="llama-3.3-70b-versatile",
            provider=ProviderType.GROQ,
            role=ModelRole.GENERAL,
            context_window=128000,
            supports_vision=False,
            supports_tools=True,
            description="State-of-the-art reasoning model on Groq"
        ),
        "llama-3.1-8b-instant": ModelSpec(
            name="llama-3.1-8b-instant",
            provider=ProviderType.GROQ,
            role=ModelRole.FAST,
            context_window=128000,
            supports_vision=False,
            supports_tools=True,
            description="Ultra-fast routing and intent detection on Groq"
        ),
        "llama-3.2-11b-vision-preview": ModelSpec(
            name="llama-3.2-11b-vision-preview",
            provider=ProviderType.GROQ,
            role=ModelRole.VISION,
            context_window=128000,
            supports_vision=True,
            supports_tools=False,
            description="Multimodal screen & image understanding on Groq"
        ),
        # Local / Generic fallback models
        "local-default": ModelSpec(
            name="local-default",
            provider=ProviderType.LOCAL,
            role=ModelRole.GENERAL,
            context_window=4096,
            supports_vision=False,
            supports_tools=False,
            description="Local offline fallback model (Ollama / vLLM / llama.cpp)"
        )
    }

    def __init__(self):
        self.settings = get_settings()

    def get_model_for_role(self, role: ModelRole) -> str:
        """Returns the configured model string for a given role."""
        if role == ModelRole.GENERAL:
            return self.settings.general_model
        elif role == ModelRole.FAST:
            return self.settings.fast_model
        elif role == ModelRole.VISION:
            return self.settings.vision_model
        elif role == ModelRole.EMBEDDING:
            return self.settings.embedding_model
        return self.settings.general_model

    def get_provider_for_role(self, role: ModelRole) -> str:
        """Returns the provider name configured for a given role."""
        if role == ModelRole.VISION:
            return self.settings.vision_provider
        return self.settings.llm_provider

    def get_spec(self, model_name: str) -> Optional[ModelSpec]:
        """Returns known spec for a model or constructs a dynamic spec."""
        if model_name in self.KNOWN_MODELS:
            return self.KNOWN_MODELS[model_name]
        
        # Build dynamic spec for custom models
        is_vision = "vision" in model_name.lower()
        return ModelSpec(
            name=model_name,
            provider=ProviderType(self.settings.llm_provider) if self.settings.llm_provider in [p.value for p in ProviderType] else ProviderType.LOCAL,
            role=ModelRole.VISION if is_vision else ModelRole.GENERAL,
            context_window=8192,
            supports_vision=is_vision,
            supports_tools=not is_vision
        )

    def validate_configuration(self) -> List[str]:
        """Validates current model configuration and returns warnings/errors."""
        issues: List[str] = []
        if not self.settings.llm_api_key and self.settings.llm_provider == "groq":
            issues.append("Groq provider selected but LLM_API_KEY is not configured in .env.")
        
        if self.settings.vision_enabled and not self.settings.vision_api_key and not self.settings.llm_api_key:
            issues.append("Vision is enabled but no API key configured.")

        return issues


def get_model_config() -> ModelConfig:
    return ModelConfig()
