"""Screen capture utilities for Windows 11 using Pillow ImageGrab."""

from __future__ import annotations
import base64
import io
from pathlib import Path
from typing import Optional, Tuple
from PIL import Image, ImageGrab
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class ScreenCapture:
    """Captures and encodes desktop screenshots safely."""

    def __init__(self):
        self.settings = get_settings()
        self._audit = get_audit_logger()

    def capture_to_image(self, bbox: Optional[Tuple[int, int, int, int]] = None) -> Optional[Image.Image]:
        """Captures a screenshot of the desktop or bounding box."""
        if not self.settings.vision_enabled:
            self._audit.warning("Screen capture attempted but VISION_ENABLED is false in configuration.")
            return None

        try:
            img = ImageGrab.grab(bbox=bbox, all_screens=True)
            return img
        except Exception as e:
            self._audit.error(f"Failed to capture screen: {e}")
            return None

    def capture_to_base64(self, max_width: int = 1280, max_height: int = 720) -> Optional[str]:
        """Captures screen, resizes for efficient vision model inference, and returns base64 string."""
        img = self.capture_to_image()
        if not img:
            return None

        try:
            # Resize while preserving aspect ratio
            img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
            buffered = io.BytesIO()
            img.save(buffered, format="JPEG", quality=80)
            encoded = base64.b64encode(buffered.getvalue()).decode("utf-8")
            return encoded
        except Exception as e:
            self._audit.error(f"Failed to encode screenshot to base64: {e}")
            return None

    def capture_to_file(self, target_path: Path) -> bool:
        """Captures and saves screenshot directly to path."""
        img = self.capture_to_image()
        if not img:
            return False
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            img.save(str(target_path), format="PNG")
            return True
        except Exception as e:
            self._audit.error(f"Failed to save screenshot file: {e}")
            return False
