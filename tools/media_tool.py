"""Desktop media playback and master volume control tool for Windows 11."""

from __future__ import annotations
import ctypes
import time
from typing import Dict, Any, Optional
from tools.base_tool import BaseTool, ToolResult
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger


class MediaTool(BaseTool):
    """Controls Windows audio volume and media playback keys safely."""

    name = "media_control"
    description = "Controls system volume (volume up, volume down, mute, unmute) and media playback (play, pause, next, previous)."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["volume_up", "volume_down", "mute", "unmute", "play_pause", "next_track", "prev_track"],
                "description": "Media or volume action to perform"
            },
            "steps": {
                "type": "integer",
                "description": "Number of step increments for volume adjustment (default: 5)"
            }
        },
        "required": ["action"]
    }
    requires_confirmation = False

    # Virtual-Key codes on Windows
    VK_VOLUME_MUTE = 0xAD
    VK_VOLUME_DOWN = 0xAE
    VK_VOLUME_UP = 0xAF
    VK_MEDIA_NEXT_TRACK = 0xB0
    VK_MEDIA_PREV_TRACK = 0xB1
    VK_MEDIA_PLAY_PAUSE = 0xB3
    KEYEVENTF_KEYUP = 0x0002

    def __init__(self):
        super().__init__()
        self._emergency_stop = get_emergency_stop()
        self._audit = get_audit_logger()
        self._user32 = ctypes.windll.user32

    def _press_key(self, vk_code: int) -> None:
        self._user32.keybd_event(vk_code, 0, 0, 0)
        time.sleep(0.02)
        self._user32.keybd_event(vk_code, 0, self.KEYEVENTF_KEYUP, 0)

    def execute(self, **kwargs) -> ToolResult:
        if self._emergency_stop.is_triggered():
            return ToolResult(success=False, error="Media control aborted: Emergency Stop is active.")

        action = kwargs.get("action", "").lower().strip()
        steps = max(1, min(20, int(kwargs.get("steps", 5))))

        try:
            if action in ["volume_up", "vol_up"]:
                for _ in range(steps):
                    self._press_key(self.VK_VOLUME_UP)
                    time.sleep(0.01)
                return ToolResult(success=True, data=f"System volume increased by {steps * 2}%.")

            elif action in ["volume_down", "vol_down"]:
                for _ in range(steps):
                    self._press_key(self.VK_VOLUME_DOWN)
                    time.sleep(0.01)
                return ToolResult(success=True, data=f"System volume decreased by {steps * 2}%.")

            elif action in ["mute", "unmute", "toggle_mute"]:
                self._press_key(self.VK_VOLUME_MUTE)
                return ToolResult(success=True, data="Master audio volume mute toggled.")

            elif action in ["play_pause", "pause", "play"]:
                self._press_key(self.VK_MEDIA_PLAY_PAUSE)
                return ToolResult(success=True, data="Media play/pause toggled.")

            elif action in ["next_track", "next"]:
                self._press_key(self.VK_MEDIA_NEXT_TRACK)
                return ToolResult(success=True, data="Skipped to next media track.")

            elif action in ["prev_track", "previous", "prev"]:
                self._press_key(self.VK_MEDIA_PREV_TRACK)
                return ToolResult(success=True, data="Returned to previous media track.")

            else:
                return ToolResult(
                    success=False,
                    error=f"Unrecognized media action '{action}'. Valid actions: volume_up, volume_down, mute, play_pause, next_track, prev_track."
                )

        except Exception as e:
            self._audit.error(f"Media tool execution failed: {e}")
            return ToolResult(success=False, error=f"Failed to control media: {e}")
