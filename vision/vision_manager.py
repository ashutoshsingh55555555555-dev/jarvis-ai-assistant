"""Vision manager orchestrating desktop capture and visual reasoning for JARVIS."""

from __future__ import annotations
from typing import Optional
from config.settings import get_settings
from vision.screen_capture import ScreenCapture
from vision.screen_analyzer import ScreenAnalyzer
from tools.base_tool import BaseTool, ToolResult
from security.audit_logger import get_audit_logger


class VisionTool(BaseTool):
    """Tool allowing JARVIS to inspect and describe the desktop screen."""

    name = "vision"
    description = "Captures and analyzes what is currently displayed on the user's screen."
    input_schema = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Specific question or target to inspect on screen (e.g. 'What is the error on screen?')",
                "default": "Describe what is currently visible on the desktop screen."
            }
        }
    }
    requires_confirmation = False

    def __init__(self, manager: VisionManager):
        super().__init__()
        self.manager = manager

    def execute(self, **kwargs) -> ToolResult:
        query = kwargs.get("query", "Describe what is currently visible on the desktop screen.")
        res = self.manager.capture_and_describe(query)
        return ToolResult(success=True, data=res)


class VisionManager:
    """Coordinates screen capture and multimodal analysis."""

    _instance: Optional[VisionManager] = None

    def __init__(self):
        self.settings = get_settings()
        self.capture = ScreenCapture()
        self.analyzer = ScreenAnalyzer()
        self._audit = get_audit_logger()
        self.tool = VisionTool(manager=self)

    @classmethod
    def get_instance(cls) -> VisionManager:
        if cls._instance is None:
            cls._instance = VisionManager()
        return cls._instance

    def capture_and_describe(self, query: str = "Describe what is currently visible on screen.") -> str:
        """Captures screen and sends to analyzer."""
        if not self.settings.vision_enabled:
            return (
                "Screen Vision is currently disabled in your configuration. "
                "Enable VISION_ENABLED=true in settings or .env to activate screen capture."
            )

        b64 = self.capture.capture_to_base64()
        if not b64:
            return "Failed to capture desktop screenshot buffer."

        self._audit.info("Screen captured for multimodal analysis.")
        return self.analyzer.analyze_image_base64(b64, prompt=query)


_vision_manager: Optional[VisionManager] = None


def get_vision_manager() -> VisionManager:
    global _vision_manager
    if _vision_manager is None:
        _vision_manager = VisionManager()
    return _vision_manager
