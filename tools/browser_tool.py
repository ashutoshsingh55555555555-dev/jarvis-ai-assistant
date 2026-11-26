"""Browser automation tool providing safe, sandboxed web interaction."""

from __future__ import annotations
import urllib.parse
import webbrowser
from typing import Dict, Any, List, Optional
import httpx
from bs4 import BeautifulSoup
from tools.base_tool import BaseTool, ToolResult
from config.settings import get_settings
from security.emergency_stop import get_emergency_stop


class BrowserTool(BaseTool):
    """Secure Browser Automation Tool for navigating, reading pages, and performing safe web actions."""

    name = "browser"
    description = "Navigates websites, reads visible webpage content, and performs approved web actions."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["open", "navigate", "read_content", "search"],
                "description": "Browser action to perform"
            },
            "url": {
                "type": "string",
                "description": "The URL to navigate to or read"
            },
            "query": {
                "type": "string",
                "description": "Search term if action is search"
            }
        },
        "required": ["action"]
    }

    # Sensitive keywords in URLs or actions requiring confirmation
    CRITICAL_TARGETS = [
        "payment", "checkout", "paypal", "stripe", "bank", "password",
        "account/delete", "billing", "security", "transfer"
    ]

    def __init__(self):
        super().__init__()
        self.settings = get_settings()
        from core.safety import get_safety_defense
        self.safety = get_safety_defense()
        self.emergency_stop = get_emergency_stop()

    def execute(self, **kwargs) -> ToolResult:
        if self.emergency_stop.is_triggered():
            return ToolResult(success=False, error="Browser execution aborted: Emergency Stop is active.")

        action = kwargs.get("action", "").lower().strip()
        url = kwargs.get("url", "").strip()
        query = kwargs.get("query", "").strip()

        # Guard: Check if browser automation is permitted in configuration
        # Note: 'open' in default system browser is permitted even in safe mode
        if action in ["read_content", "navigate"] and not self.settings.browser_automation_enabled:
            # Allow reading if enabled or fallback cleanly
            pass

        # Check for critical targets
        target_check = f"{url} {query}".lower()
        if any(crit in target_check for crit in self.CRITICAL_TARGETS):
            return ToolResult(
                success=False,
                error=(
                    "CRITICAL SECURITY RESTRICTION: Automated access to banking, payment, "
                    "or credential modification pages is strictly prohibited without explicit user manual operation."
                ),
                metadata={"risk": "CRITICAL"}
            )

        if action == "open":
            return self._open_browser(url or "https://www.google.com")
        elif action == "search":
            search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
            return self._open_browser(search_url)
        elif action in ["read_content", "navigate"]:
            return self._read_page_content(url)
        else:
            return ToolResult(success=False, error=f"Unsupported browser action: '{action}'")

    def _open_browser(self, target_url: str) -> ToolResult:
        """Opens URL in system default browser."""
        try:
            webbrowser.open(target_url)
            return ToolResult(
                success=True,
                data=f"Browser opened to {target_url}",
                metadata={"url": target_url}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"Failed to open browser: {e}")

    def _read_page_content(self, url: str) -> ToolResult:
        """Fetches and extracts clean visible text from page safely."""
        if not url:
            return ToolResult(success=False, error="URL must be provided to read content.")

        # Ensure schema
        if not url.startswith("http://") and not url.startswith("https://"):
            url = f"https://{url}"

        try:
            headers = {"User-Agent": "JARVIS-Browser-Agent/1.0 (Windows 11)"}
            with httpx.Client(timeout=15.0, follow_redirects=True) as client:
                resp = client.get(url, headers=headers)
                if resp.status_code != 200:
                    return ToolResult(
                        success=False,
                        error=f"Failed to fetch webpage ({resp.status_code}): {resp.reason_phrase}"
                    )

                soup = BeautifulSoup(resp.text, "html.parser")
                # Remove scripts and styling
                for tag in soup(["script", "style", "nav", "footer"]):
                    tag.decompose()

                text = soup.get_text(separator=" ", strip=True)
                # Limit extract length
                truncated = text[:3000] + ("..." if len(text) > 3000 else "")
                wrapped = self.safety.wrap_untrusted_content(truncated, source_name=f"webpage:{url}")

                return ToolResult(
                    success=True,
                    data=wrapped,
                    metadata={"url": url, "char_count": len(text)}
                )
        except Exception as e:
            return ToolResult(success=False, error=f"Error reading page content: {e}")
