"""Unit tests for Tool Registry and Web Search Tool."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.tool_registry import ToolRegistry
from tools.web_search_tool import WebSearchTool
from security.emergency_stop import get_emergency_stop


class TestTools(unittest.TestCase):

    def setUp(self):
        self.registry = ToolRegistry()
        self.search_tool = WebSearchTool()
        self.registry.register_tool(self.search_tool)

    def test_tool_registration_and_schemas(self):
        tools = self.registry.list_tools()
        self.assertIn("web_search", tools)

        schemas = self.registry.get_schemas()
        self.assertTrue(len(schemas) > 0)
        self.assertEqual(schemas[0]["function"]["name"], "web_search")

    def test_web_search_execution_and_wrapping(self):
        result = self.registry.execute_tool("web_search", {"query": "Python programming"})
        self.assertTrue(result.success)
        self.assertIn("<UNTRUSTED_EXTERNAL_DATA", result.data)
        self.assertIn("Python", result.data)

    def test_tool_execution_blocks_on_emergency_stop(self):
        es = get_emergency_stop()
        es.reset()
        es.trigger("Emergency halt during tool test")

        result = self.registry.execute_tool("web_search", {"query": "test"})
        self.assertFalse(result.success)
        self.assertIn("Emergency Stop is active", result.error)

        es.reset()

    def test_browser_tool_critical_blocking(self):
        from tools.browser_tool import BrowserTool
        bt = BrowserTool()
        self.registry.register_tool(bt)

        # Attempt to access checkout / payment URL
        res = self.registry.execute_tool("browser", {"action": "navigate", "url": "https://bank.com/checkout/payment"})
        self.assertFalse(res.success)
        self.assertIn("CRITICAL SECURITY RESTRICTION", res.error)

    def test_browser_tool_read_content_wrapping(self):
        from tools.browser_tool import BrowserTool
        bt = BrowserTool()
        res = bt._read_page_content("https://example.com")
        if res.success:
            self.assertIn("<UNTRUSTED_EXTERNAL_DATA", res.data)
            self.assertIn("example", res.data.lower())


if __name__ == "__main__":
    unittest.main()
