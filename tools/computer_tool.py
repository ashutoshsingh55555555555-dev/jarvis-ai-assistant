"""Computer control tool for safe, rate-limited mouse and keyboard automation on Windows 11."""

from __future__ import annotations
import ctypes
import time
from typing import Dict, Any, Tuple, Optional
from tools.base_tool import BaseTool, ToolResult
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class ComputerTool(BaseTool):
    """Provides sandboxed, rate-limited desktop automation (mouse, keyboard) on Windows 11."""

    name = "computer"
    description = "Controls mouse and keyboard: move, click, type text, or inspect cursor position."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["move_mouse", "click", "type_text", "get_cursor_position"],
                "description": "Desktop automation action"
            },
            "x": {
                "type": "integer",
                "description": "Screen X coordinate"
            },
            "y": {
                "type": "integer",
                "description": "Screen Y coordinate"
            },
            "text": {
                "type": "string",
                "description": "Text to type when action is 'type_text'"
            }
        },
        "required": ["action"]
    }
    requires_confirmation = False

    # Mouse event flags (Windows API)
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010

    def __init__(self):
        super().__init__()
        self.emergency_stop = get_emergency_stop()
        self._user32 = ctypes.windll.user32
        self._audit = get_audit_logger()
        self._last_action_time = 0.0
        self._min_action_interval = 0.1  # Rate-limiting: minimum 100ms between actions

    def _check_rate_limit(self) -> None:
        elapsed = time.time() - self._last_action_time
        if elapsed < self._min_action_interval:
            time.sleep(self._min_action_interval - elapsed)
        self._last_action_time = time.time()

    def _get_screen_size(self) -> Tuple[int, int]:
        w = self._user32.GetSystemMetrics(0)
        h = self._user32.GetSystemMetrics(1)
        return w, h

    def execute(self, **kwargs) -> ToolResult:
        if self.emergency_stop.is_triggered():
            return ToolResult(success=False, error="Computer control aborted: Emergency Stop is active.")

        self._check_rate_limit()

        action = kwargs.get("action", "").lower().strip()
        screen_w, screen_h = self._get_screen_size()

        if action == "get_cursor_position":
            pt = POINT()
            self._user32.GetCursorPos(ctypes.byref(pt))
            return ToolResult(success=True, data={"x": pt.x, "y": pt.y, "screen_w": screen_w, "screen_h": screen_h})

        elif action == "move_mouse":
            x = kwargs.get("x")
            y = kwargs.get("y")
            if x is None or y is None:
                return ToolResult(success=False, error="x and y coordinates are required for move_mouse.")

            # Bounds check
            x = max(0, min(screen_w - 1, int(x)))
            y = max(0, min(screen_h - 1, int(y)))
            self._user32.SetCursorPos(x, y)
            return ToolResult(success=True, data=f"Mouse moved to ({x}, {y})")

        elif action == "click":
            x = kwargs.get("x")
            y = kwargs.get("y")
            button = kwargs.get("button", "left").lower()

            if x is not None and y is not None:
                x = max(0, min(screen_w - 1, int(x)))
                y = max(0, min(screen_h - 1, int(y)))
                self._user32.SetCursorPos(x, y)

            if button == "right":
                down_flag = self.MOUSEEVENTF_RIGHTDOWN
                up_flag = self.MOUSEEVENTF_RIGHTUP
            else:
                down_flag = self.MOUSEEVENTF_LEFTDOWN
                up_flag = self.MOUSEEVENTF_LEFTUP

            self._user32.mouse_event(down_flag, 0, 0, 0, 0)
            time.sleep(0.05)
            self._user32.mouse_event(up_flag, 0, 0, 0, 0)
            return ToolResult(success=True, data=f"Clicked {button} button")

        elif action == "type_text":
            text = kwargs.get("text", "")
            if not text:
                return ToolResult(success=False, error="Text parameter is required for type_text.")

            # Disallow typing excessively long strings in one burst
            if len(text) > 200:
                return ToolResult(success=False, error="Text exceeds 200 character safety limit for single typing burst.")

            # Use SendKeys via PowerShell or native keybd_event
            # Windows PowerShell SendKeys handles character mappings safely
            escaped_text = text.replace("{", "{{}").replace("}", "{}}").replace("+", "{+}").replace("^", "{^}").replace("%", "{%}")
            escaped_text = escaped_text.replace('"', '`"').replace("'", "''")
            import subprocess
            cmd = f'Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.SendKeys]::SendWait("{escaped_text}")'
            subprocess.run(["powershell", "-NoProfile", "-Command", cmd], timeout=5.0)

            return ToolResult(success=True, data=f"Typed {len(text)} characters.")

        else:
            return ToolResult(success=False, error=f"Unsupported computer action: '{action}'")
