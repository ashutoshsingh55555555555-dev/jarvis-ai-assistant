"""Base classes and data contracts for LLM providers."""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Callable
from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    id: str = Field(default="")
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    content: str = ""
    tool_calls: List[ToolCall] = Field(default_factory=list)
    model_used: str = ""
    provider: str = ""
    finish_reason: str = "stop"
    usage: Dict[str, int] = Field(default_factory=dict)
    error: Optional[str] = None
    success: bool = True

    def __init__(self, **data):
        # Automatically infer success based on error if not explicitly supplied
        if "success" not in data:
            data["success"] = (data.get("error") is None)
        # Allow passing 'model' as alias for 'model_used'
        if "model" in data and "model_used" not in data:
            data["model_used"] = data.pop("model")
        super().__init__(**data)

    @property
    def model(self) -> str:
        """Alias for model_used."""
        return self.model_used


class BaseLLMProvider(ABC):
    """Abstract Base Class for LLM providers."""

    @abstractmethod
    def get_provider_name(self) -> str:
        """Returns the identifier of the provider."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Returns True if the provider is properly configured and reachable."""
        pass

    @abstractmethod
    def generate(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 2048,
        tools: Optional[List[Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """Generates a text completion or tool call response from the configured model."""
        pass

    def health_check(self, timeout_sec: float = 5.0) -> Dict[str, Any]:
        """
        Performs a safe provider connectivity check without leaking secrets.
        Default implementation returns basic availability.
        """
        available = self.is_available()
        return {
            "provider": self.get_provider_name(),
            "status": "AVAILABLE" if available else "UNAVAILABLE",
            "configured": available,
            "api_key_present": available,
            "message": "Health check reported provider ready" if available else "Provider is not configured or unavailable"
        }
