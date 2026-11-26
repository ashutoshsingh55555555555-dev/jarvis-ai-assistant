"""Model Router for selecting appropriate models based on role and task constraints."""

from __future__ import annotations
from typing import List, Dict, Any, Optional, Tuple, Callable
from config.settings import get_settings
from config.model_config import ModelRole, get_model_config
from models.base_model import LLMResponse
from models.provider_registry import get_provider_registry
from security.audit_logger import get_audit_logger


class ModelRouter:
    """
    Directs model requests to the appropriate provider and model according to role.
    Guarantees deterministic routing: never switches models silently or randomly.
    """

    def __init__(self):
        self.settings = get_settings()
        self.model_config = get_model_config()
        self.registry = get_provider_registry()
        self.audit_logger = get_audit_logger()

    def get_route_info(self, role: ModelRole) -> Tuple[str, str]:
        """Returns (provider_name, model_name) for a given role."""
        provider_name = self.model_config.get_provider_for_role(role)
        model_name = self.model_config.get_model_for_role(role)
        return provider_name, model_name

    def execute_call(
        self,
        role: ModelRole,
        messages: List[Dict[str, str]],
        temperature: float = 0.5,
        max_tokens: int = 2048,
        tools: Optional[List[Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """Executes an LLM call strictly using configured provider and model, with explicit audited fallback."""
        provider_name, model_name = self.get_route_info(role)
        provider = self.registry.get_provider(provider_name)

        if not provider:
            err_msg = f"Configured provider '{provider_name}' not found in registry."
            self.audit_logger.error(err_msg)
            return self._handle_fallback(role, messages, temperature, max_tokens, tools, err_msg, stream_callback=stream_callback)

        if not provider.is_available():
            err_msg = f"Provider '{provider_name}' is unavailable (e.g. missing API key or offline)."
            self.audit_logger.warning(err_msg)
            return self._handle_fallback(role, messages, temperature, max_tokens, tools, err_msg, stream_callback=stream_callback)

        # Primary call
        self.audit_logger.debug(f"Routing to role={role.value} | provider={provider_name} | model={model_name}")
        gen_kwargs = {
            "messages": messages,
            "model": model_name,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "tools": tools,
        }
        if stream_callback is not None:
            import inspect
            sig = inspect.signature(provider.generate)
            if "stream_callback" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                gen_kwargs["stream_callback"] = stream_callback

        response = provider.generate(**gen_kwargs)

        if response.error:
            self.audit_logger.warning(f"Primary model execution returned error: {response.error}")
            return self._handle_fallback(role, messages, temperature, max_tokens, tools, response.error, stream_callback=stream_callback)

        return response

    def _handle_fallback(
        self,
        role: ModelRole,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: int,
        tools: Optional[List[Dict[str, Any]]],
        original_reason: str,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """
        Executes strictly configured fallback when primary model is unreachable.
        Adheres to Section 5:
        1. Log the reason
        2. Notify the user in the response
        3. Use explicitly configured fallback
        4. Never change provider configuration automatically
        """
        fallback_provider_name = self.settings.llm_fallback_provider or "local"
        fallback_model_name = self.settings.llm_fallback_model or "local-default"

        self.audit_logger.log_event(
            event="MODEL_FALLBACK_TRIGGERED",
            target=f"role={role.value}",
            status="FALLBACK_ACTIVE",
            error=f"Reason: {original_reason} -> Falling back to {fallback_provider_name}:{fallback_model_name}"
        )

        fallback_provider = self.registry.get_provider(fallback_provider_name)
        if not fallback_provider or not fallback_provider.is_available():
            # If even the fallback is unavailable, use the built-in local provider
            fallback_provider = self.registry.get_provider("local")
            fallback_provider_name = "local"

        if not fallback_provider:
            return LLMResponse(
                content="",
                error=f"Primary model failed ({original_reason}) and fallback is unavailable.",
                provider="none"
            )

        fb_kwargs = {
            "messages": messages,
            "model": fallback_model_name,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "tools": tools,
        }
        if stream_callback is not None:
            import inspect
            sig = inspect.signature(fallback_provider.generate)
            if "stream_callback" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                fb_kwargs["stream_callback"] = stream_callback

        resp = fallback_provider.generate(**fb_kwargs)

        # Prepend notification to user about fallback
        notice = f"[Notice: Primary model unavailable ({original_reason}). Using offline fallback '{fallback_model_name}'.]\n\n"
        resp.content = notice + (resp.content or "")
        return resp


_router: Optional[ModelRouter] = None


def get_model_router() -> ModelRouter:
    global _router
    if _router is None:
        _router = ModelRouter()
    return _router
