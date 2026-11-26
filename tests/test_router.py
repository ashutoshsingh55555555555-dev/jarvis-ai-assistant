"""Unit tests for ModelRouter and Provider Registry."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.model_config import ModelRole
from core.router import ModelRouter
from models.provider_registry import get_provider_registry
from models.base_model import BaseLLMProvider, LLMResponse


class MockFailingProvider(BaseLLMProvider):
    def get_provider_name(self) -> str:
        return "mock_fail"

    def is_available(self) -> bool:
        return True

    def generate(self, messages, model, temperature=0.5, max_tokens=2048, tools=None):
        return LLMResponse(content="", error="Simulated API Failure", model_used=model, provider="mock_fail")


class TestModelRouter(unittest.TestCase):

    def setUp(self):
        self.router = ModelRouter()
        self.registry = get_provider_registry()

    def test_route_info(self):
        prov, model = self.router.get_route_info(ModelRole.GENERAL)
        self.assertIsNotNone(prov)
        self.assertIsNotNone(model)

        f_prov, f_model = self.router.get_route_info(ModelRole.FAST)
        self.assertIsNotNone(f_prov)
        self.assertIsNotNone(f_model)

    def test_provider_registry_contains_defaults(self):
        providers = self.registry.list_providers()
        self.assertIn("groq", providers)
        self.assertIn("openai_compatible", providers)
        self.assertIn("local", providers)

    def test_deterministic_routing_and_fallback(self):
        # Register a mock failing provider
        self.registry.register_provider("mock_fail", MockFailingProvider())
        self.router.settings.llm_provider = "mock_fail"

        # Execute call
        messages = [{"role": "user", "content": "Hello JARVIS"}]
        resp = self.router.execute_call(ModelRole.GENERAL, messages)

        # Fallback must be triggered, notice must be present, no silent failure
        self.assertIn("Notice: Primary model unavailable", resp.content)
        self.assertIn("Simulated API Failure", resp.content)
        # Provider config in settings must NOT have changed automatically
        self.assertEqual(self.router.settings.llm_provider, "mock_fail")

    def test_local_provider_offline_response(self):
        local_prov = self.registry.get_provider("local")
        self.assertTrue(local_prov.is_available())
        resp = local_prov.generate([{"role": "user", "content": "Who are you?"}], model="local-default")
        self.assertIn("JARVIS", resp.content)
        self.assertEqual(resp.provider, "local")


if __name__ == "__main__":
    unittest.main()
