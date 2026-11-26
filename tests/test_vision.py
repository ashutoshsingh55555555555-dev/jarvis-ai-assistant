"""Unit tests for Screen Vision Subsystem."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from vision.screen_capture import ScreenCapture
from vision.screen_analyzer import ScreenAnalyzer
from vision.vision_manager import VisionManager


class TestVisionSubsystem(unittest.TestCase):

    def setUp(self):
        self.capture = ScreenCapture()
        self.analyzer = ScreenAnalyzer()
        self.manager = VisionManager()

    def test_screen_capture_respects_vision_enabled_flag(self):
        from unittest.mock import patch
        from PIL import Image

        # By default in test environment, vision is disabled
        self.capture.settings.vision_enabled = False
        img = self.capture.capture_to_image()
        self.assertIsNone(img)

        # When enabled with display, capture should return an image object
        self.capture.settings.vision_enabled = True
        fake_img = Image.new("RGB", (100, 100), color="blue")
        with patch("PIL.ImageGrab.grab", return_value=fake_img):
            img2 = self.capture.capture_to_image()
            self.assertIsNotNone(img2)
            self.assertEqual(img2.width, 100)
            self.assertEqual(img2.height, 100)

        # Reset flag
        self.capture.settings.vision_enabled = False

    def test_vision_analyzer_truthful_without_api_key(self):
        # Without key configured, it must truthfully inform the user
        self.analyzer.settings.vision_api_key = None
        self.analyzer.settings.llm_api_key = None
        res = self.analyzer.analyze_image_base64("dummy_base64", "What is on screen?")
        self.assertIn("Vision analysis is currently unavailable", res)
        self.assertIn("VISION_API_KEY", res)

    def test_vision_analyzer_respects_privacy_mode(self):
        self.analyzer.settings.privacy_mode = True
        res = self.analyzer.analyze_image_base64("dummy_base64", "What is on screen?")
        self.assertIn("Privacy Mode is currently active", res)
        self.analyzer.settings.privacy_mode = False

    def test_vision_manager_disabled_message(self):
        self.manager.settings.vision_enabled = False
        msg = self.manager.capture_and_describe("Test query")
        self.assertIn("Screen Vision is currently disabled", msg)


if __name__ == "__main__":
    unittest.main()
