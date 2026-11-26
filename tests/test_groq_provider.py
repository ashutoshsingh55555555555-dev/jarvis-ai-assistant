"""Unit tests for GroqProvider, health checks, error mapping, and fallback preservation."""

import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models.llm_provider import GroqProvider
from models.base_model import LLMResponse
from models.provider_registry import get_provider_registry
from core.router import ModelRouter
from config.model_config import ModelRole
import os
from config.settings import get_settings, reload_settings


class TestGroqProvider(unittest.TestCase):
    """Verifies GroqProvider behavior, normalized responses, secret protection, and health checks."""

    def setUp(self):
        self.settings = get_settings()
        self.registry = get_provider_registry()
        self.router = ModelRouter()

    def test_missing_groq_api_key(self):
        """1. Missing Groq API key returns clean normalized error and is_available=False."""
        prov = GroqProvider(api_key="")
        self.assertFalse(prov.is_available())

        res = prov.generate(
            messages=[{"role": "user", "content": "Hello"}],
            model="llama-3.3-70b-versatile"
        )
        self.assertFalse(res.success)
        self.assertIn("LLM_API_KEY is not configured", res.error)
        self.assertEqual(res.provider, "groq")
        self.assertEqual(res.model_used, "llama-3.3-70b-versatile")

    def test_provider_configuration(self):
        """2. Provider configuration and registry presence."""
        prov = self.registry.get_provider("groq")
        self.assertIsNotNone(prov)
        self.assertEqual(prov.get_provider_name(), "groq")

    def test_model_configuration_preservation(self):
        """3. Fallback must never mutate the configured primary model or provider."""
        original_provider = self.settings.llm_provider
        original_model = self.settings.general_model

        # Attempt call when groq key is missing; router triggers fallback
        prov_without_key = GroqProvider(api_key="")
        self.registry.register_provider("groq", prov_without_key)

        res = self.router.execute_call(
            role=ModelRole.GENERAL,
            messages=[{"role": "user", "content": "Status report"}]
        )

        # Fallback was engaged and reported to user
        self.assertIn("Notice: Primary model unavailable", res.content)
        # Crucial Rule: Configuration MUST NOT be changed automatically
        self.assertEqual(self.settings.llm_provider, original_provider)
        self.assertEqual(self.settings.general_model, original_model)

        # Restore default provider
        self.registry.register_provider("groq", GroqProvider())

    def test_secret_redaction_in_groq_errors(self):
        """4. Groq errors never expose API keys or credentials."""
        secret_key = "gsk_testsecretkey9876543210abcdef9876543210"
        prov = GroqProvider(api_key=secret_key)

        # Simulate exception containing the secret key
        with patch.object(prov, "_get_groq_client") as mock_client:
            mock_inst = MagicMock()
            mock_inst.chat.completions.create.side_effect = Exception(
                f"Unauthorized request using key {secret_key}"
            )
            mock_client.return_value = mock_inst

            res = prov.generate(
                messages=[{"role": "user", "content": "Test"}],
                model="llama-3.3-70b-versatile"
            )

            self.assertFalse(res.success)
            self.assertNotIn(secret_key, res.error)
            self.assertIn("***", res.error)

    def test_fallback_after_provider_failure(self):
        """5. Fallback triggers gracefully upon API exception without crash."""
        failing_prov = GroqProvider(api_key="gsk_valid_looking_key_for_testing")
        with patch.object(failing_prov, "_generate_with_sdk") as mock_gen:
            mock_gen.return_value = LLMResponse(
                content="",
                error="Groq APIConnectionError: Host unreachable",
                model_used="llama-3.3-70b-versatile",
                provider="groq",
                success=False
            )
            self.registry.register_provider("groq", failing_prov)

            resp = self.router.execute_call(
                role=ModelRole.GENERAL,
                messages=[{"role": "user", "content": "Who are you?"}]
            )

            self.assertIn("Notice: Primary model unavailable", resp.content)
            self.assertIn("Host unreachable", resp.content)

            # Restore
            self.registry.register_provider("groq", GroqProvider())

    def test_successful_normalized_response_mocked(self):
        """6. Successful response normalization from Groq SDK completion."""
        prov = GroqProvider(api_key="gsk_mock_valid_key_123456789")

        # Mock ChatCompletion structure
        mock_choice = MagicMock()
        mock_choice.message.content = "Greetings Sir, all systems operational."
        mock_choice.message.tool_calls = None
        mock_choice.finish_reason = "stop"

        mock_usage = MagicMock()
        mock_usage.prompt_tokens = 15
        mock_usage.completion_tokens = 10
        mock_usage.total_tokens = 25

        mock_completion = MagicMock()
        mock_completion.choices = [mock_choice]
        mock_completion.usage = mock_usage

        with patch.object(prov, "_get_groq_client") as mock_client_factory:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = mock_completion
            mock_client_factory.return_value = mock_client

            res = prov.generate(
                messages=[{"role": "user", "content": "Status"}],
                model="llama-3.3-70b-versatile"
            )

            self.assertTrue(res.success)
            self.assertIsNone(res.error)
            self.assertEqual(res.content, "Greetings Sir, all systems operational.")
            self.assertEqual(res.model_used, "llama-3.3-70b-versatile")
            self.assertEqual(res.model, "llama-3.3-70b-versatile")
            self.assertEqual(res.provider, "groq")
            self.assertEqual(res.usage["total_tokens"], 25)

    def test_provider_health_check_behavior(self):
        """7. Safe health-check behavior for configured, unconfigured, and failing states."""
        # Unconfigured state
        unconfigured_prov = GroqProvider(api_key="")
        hc_unconf = unconfigured_prov.health_check()
        self.assertEqual(hc_unconf["status"], "UNAVAILABLE")
        self.assertFalse(hc_unconf["api_key_present"])
        self.assertFalse(hc_unconf["configured"])

        # Configured & Available state
        configured_prov = GroqProvider(api_key="gsk_test_mock_key_123456789")
        with patch.object(configured_prov, "_get_groq_client") as mock_client_factory:
            mock_client = MagicMock()
            mock_client.models.list.return_value = ["llama-3.3-70b-versatile"]
            mock_client_factory.return_value = mock_client

            hc_conf = configured_prov.health_check(timeout_sec=1.0)
            self.assertEqual(hc_conf["status"], "AVAILABLE")
            self.assertTrue(hc_conf["api_key_present"])
            self.assertTrue(hc_conf["configured"])

        # Configured but Failing state
        with patch.object(configured_prov, "_get_groq_client") as mock_client_factory:
            mock_client = MagicMock()
            mock_client.models.list.side_effect = Exception("401 Unauthorized API key")
            mock_client_factory.return_value = mock_client

            hc_fail = configured_prov.health_check(timeout_sec=1.0)
            self.assertEqual(hc_fail["status"], "UNAVAILABLE")
            self.assertTrue(hc_fail["api_key_present"])
            self.assertIn("Unauthorized", hc_fail["message"])

    def test_placeholder_api_keys_treated_as_unconfigured(self):
        """8. Placeholder values must be detected as unconfigured, not valid keys."""
        placeholders = [
            "your_groq_api_key_here",
            "your_api_key_here",
            "<user-provided-secret>",
            "<your-api-key>",
            "gsk_your_key_here",
            "paste_your_key_here",
            "   ",
            "short"
        ]
        for ph in placeholders:
            prov = GroqProvider(api_key=ph)
            self.assertFalse(prov.is_available(), f"Placeholder '{ph}' should not be considered available.")
            hc = prov.health_check()
            self.assertEqual(hc["status"], "UNAVAILABLE")
            self.assertFalse(hc["api_key_present"])

    def test_environment_variable_resolution_and_aliases(self):
        """9. Resolves GROQ_API_KEY alias and respects LLM_API_KEY precedence."""
        original_llm_key = os.environ.get("LLM_API_KEY")
        original_groq_key = os.environ.get("GROQ_API_KEY")

        try:
            # 1. Test GROQ_API_KEY alias alone
            if "LLM_API_KEY" in os.environ:
                del os.environ["LLM_API_KEY"]
            os.environ["GROQ_API_KEY"] = "gsk_test_alias_from_groq_env"
            s = reload_settings()
            self.assertEqual(s.llm_api_key, "gsk_test_alias_from_groq_env")

            prov = GroqProvider()
            self.assertEqual(prov.get_api_key(), "gsk_test_alias_from_groq_env")
            self.assertTrue(prov.is_available())

            # 2. Test LLM_API_KEY precedence over GROQ_API_KEY
            os.environ["LLM_API_KEY"] = "gsk_test_primary_from_llm_env"
            s2 = reload_settings()
            self.assertEqual(s2.llm_api_key, "gsk_test_primary_from_llm_env")
            prov2 = GroqProvider()
            self.assertEqual(prov2.get_api_key(), "gsk_test_primary_from_llm_env")

        finally:
            # Clean up environment
            if original_llm_key is not None:
                os.environ["LLM_API_KEY"] = original_llm_key
            elif "LLM_API_KEY" in os.environ:
                del os.environ["LLM_API_KEY"]

            if original_groq_key is not None:
                os.environ["GROQ_API_KEY"] = original_groq_key
            elif "GROQ_API_KEY" in os.environ:
                del os.environ["GROQ_API_KEY"]

            reload_settings()

    def test_graceful_api_failures_rate_limit_and_timeout(self):
        """10. Simulates RateLimit (429), Timeout, and NotFound (404) gracefully handled without crash."""
        prov = GroqProvider(api_key="gsk_test_resilient_key_12345")

        # Test Rate Limit
        with patch.object(prov, "_get_groq_client") as mock_factory:
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = Exception("RateLimitError: Error code 429 - rate limit exceeded")
            mock_factory.return_value = mock_client

            res = prov.generate([{"role": "user", "content": "hi"}], model="llama-3.3-70b-versatile")
            self.assertFalse(res.success)
            self.assertIn("RateLimitError", res.error)
            self.assertEqual(res.provider, "groq")

        # Test Timeout
        with patch.object(prov, "_get_groq_client") as mock_factory:
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = Exception("APITimeoutError: Request timed out after 30.0 seconds")
            mock_factory.return_value = mock_client

            res = prov.generate([{"role": "user", "content": "hi"}], model="llama-3.3-70b-versatile")
            self.assertFalse(res.success)
            self.assertIn("APITimeoutError", res.error)

        # Test Model Not Found (404)
        with patch.object(prov, "_get_groq_client") as mock_factory:
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = Exception("NotFoundError: Error code 404 - model not found")
            mock_factory.return_value = mock_client

            res = prov.generate([{"role": "user", "content": "hi"}], model="llama-3.3-70b-versatile")
            self.assertFalse(res.success)
            self.assertIn("NotFoundError", res.error)

    def test_local_fallback_never_reported_as_groq_success(self):
        """11. When primary Groq provider fails, response must never masquerade as Groq."""
        original_model = self.settings.general_model
        failing_prov = GroqProvider(api_key="gsk_key_that_fails_gracefully")
        with patch.object(failing_prov, "_generate_with_sdk") as mock_gen:
            mock_gen.return_value = LLMResponse(
                content="",
                error="Groq NotFoundError: Error code: 404 - The model llama-3.3-70b-versatile does not exist",
                model_used="llama-3.3-70b-versatile",
                provider="groq",
                success=False
            )
            self.registry.register_provider("groq", failing_prov)

            resp = self.router.execute_call(
                role=ModelRole.GENERAL,
                messages=[{"role": "user", "content": "System status"}]
            )

            # Response must report local provider, NOT groq
            self.assertEqual(resp.provider, "local")
            self.assertEqual(resp.model_used, "local-default")
            # User must be notified about the offline fallback
            self.assertIn("Notice: Primary model unavailable", resp.content)
            self.assertIn("NotFoundError", resp.content)

            # Settings must preserve the original configured provider and model
            self.assertEqual(self.settings.llm_provider, "groq")
            self.assertEqual(self.settings.general_model, original_model)

            # Restore default provider
            self.registry.register_provider("groq", GroqProvider())

    def test_check_model_support_catalog_verification(self):
        """12. Verifies check_model_support correctly reports supported vs unsupported models."""
        prov = GroqProvider(api_key="gsk_test_catalog_key")
        with patch.object(prov, "_get_groq_client") as mock_factory:
            mock_client = MagicMock()
            mock_item1 = MagicMock()
            mock_item1.id = "qwen/qwen3.8-27b"
            mock_item2 = MagicMock()
            mock_item2.id = "openai/gpt-oss-120b"
            mock_response = MagicMock()
            mock_response.data = [mock_item1, mock_item2]
            mock_client.models.list.return_value = mock_response
            mock_factory.return_value = mock_client

            is_supported, msg = prov.check_model_support("qwen/qwen3.8-27b")
            self.assertTrue(is_supported)
            self.assertIn("supported and active", msg)

            is_supported_not, msg_not = prov.check_model_support("llama-3.3-70b-versatile")
            self.assertFalse(is_supported_not)
            self.assertIn("not in the active Groq catalog", msg_not)

    def test_tool_calling_passes_schemas_and_sets_tool_choice_auto(self):
        """13. Regression: Verifies that passing tools sets tool_choice='auto' in SDK kwargs."""
        prov = GroqProvider(api_key="gsk_mock_test_key_tool_calling")
        test_tools = [{
            "type": "function",
            "function": {
                "name": "system_info",
                "description": "Inspects system resources",
                "parameters": {"type": "object", "properties": {}}
            }
        }]

        with patch.object(prov, "_get_groq_client") as mock_factory:
            mock_client = MagicMock()
            mock_choice = MagicMock()
            mock_choice.message.content = ""
            mock_tc = MagicMock()
            mock_tc.id = "call_123"
            mock_tc.function.name = "system_info"
            mock_tc.function.arguments = '{"metric": "all"}'
            mock_choice.message.tool_calls = [mock_tc]
            mock_choice.finish_reason = "tool_calls"

            mock_completion = MagicMock()
            mock_completion.choices = [mock_choice]
            mock_completion.usage = MagicMock(prompt_tokens=10, completion_tokens=5, total_tokens=15)
            mock_client.chat.completions.create.return_value = mock_completion
            mock_factory.return_value = mock_client

            res = prov.generate(
                messages=[{"role": "user", "content": "system_info"}],
                model="qwen/qwen3.8-27b",
                tools=test_tools
            )

            create_kwargs = mock_client.chat.completions.create.call_args[1]
            self.assertIn("tools", create_kwargs)
            self.assertEqual(create_kwargs["tools"], test_tools)
            self.assertEqual(create_kwargs["tool_choice"], "auto")

            self.assertTrue(res.success)
            self.assertEqual(len(res.tool_calls), 1)
            self.assertEqual(res.tool_calls[0].name, "system_info")
            self.assertEqual(res.tool_calls[0].arguments, {"metric": "all"})

    def test_tool_registry_alias_and_repo_browser_schema(self):
        """14. Regression: Verifies tool registry supports repo_browser.list_files and aliases."""
        from tools.tool_registry import get_tool_registry
        from tools.filesystem_tool import FilesystemTool
        t_reg = get_tool_registry()
        t_reg.register_tool(FilesystemTool())

        schemas = t_reg.get_schemas()
        schema_names = [s["function"]["name"] for s in schemas]
        self.assertIn("repo_browser.list_files", schema_names)
        self.assertIn("filesystem", schema_names)

        tool = t_reg.get_tool("repo_browser.list_files")
        self.assertIsNotNone(tool)
        self.assertEqual(tool.name, "filesystem")

    def test_brain_think_provides_tools_schema_by_default(self):
        """15. Regression: Brain.think() defaults to providing registered tool schemas."""
        from core.brain import Brain
        from tools.tool_registry import get_tool_registry
        from tools.system_info_tool import SystemInfoTool
        get_tool_registry().register_tool(SystemInfoTool())

        brain = Brain()
        with patch.object(brain.router, "execute_call") as mock_exec:
            mock_exec.return_value = LLMResponse(content="OK", model_used="test", provider="groq", success=True)
            brain.think("Check system info")
            call_kwargs = mock_exec.call_args[1]
            self.assertIsNotNone(call_kwargs.get("tools"))
            schema_names = [s["function"]["name"] for s in call_kwargs["tools"]]
            self.assertIn("system_info", schema_names)


if __name__ == "__main__":
    unittest.main()
