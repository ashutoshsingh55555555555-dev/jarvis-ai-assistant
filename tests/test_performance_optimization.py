"""Unit and integration tests for GUI Performance, Speech Recognition Accuracy, and Latency Optimization."""

from __future__ import annotations
import unittest
import queue
import time
import threading
from unittest.mock import MagicMock, patch
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from voice.speech_to_text import SystemSTT, MockSTT
from voice.text_to_speech import MockTTS
from voice.voice_manager import VoiceManager, VoiceState
from voice.wake_word import WakeWordDetector
from core.assistant import JarvisAssistant
from security.emergency_stop import get_emergency_stop


class TestPerformanceOptimization(unittest.TestCase):
    """Test suite verifying GUI thread safety, STT accuracy, latency tracking, and turn-taking."""

    def setUp(self):
        self.settings = get_settings()
        self.emergency_stop = get_emergency_stop()
        self.emergency_stop.reset()

    def tearDown(self):
        self.emergency_stop.reset()

    # =========================================================================
    # Task 1: GUI Performance & Thread Safety Tests
    # =========================================================================

    def test_gui_thread_safe_queue_draining(self):
        """Verifies GUI tasks queued from background threads execute safely on main thread."""
        task_queue = queue.Queue()
        executed_tasks = []

        def sample_ui_action(val: str, num: int):
            executed_tasks.append((val, num))

        # Enqueue from multiple background threads
        def worker(thread_id: int):
            for i in range(5):
                task_queue.put((sample_ui_action, (f"t{thread_id}", i), {}))

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(task_queue.qsize(), 15)

        # Simulate main-thread queue drain loop
        while not task_queue.empty():
            func, args, kwargs = task_queue.get_nowait()
            func(*args, **kwargs)

        self.assertEqual(len(executed_tasks), 15)

    def test_status_bar_hud_avoids_redundant_widget_updates(self):
        """Verifies StatusBarHUD tracks previous values and skips unchanged reconfigurations."""
        from ui.components.status_bar import StatusBarHUD
        import tkinter as tk

        try:
            root = tk.Tk()
            root.withdraw()
            hud = StatusBarHUD(root)

            diag = {
                "llm_provider": "groq",
                "general_model": "qwen3.8-27b",
                "confirmation_policy": "HIGH_RISK",
                "memory_enabled": True,
                "vision_enabled": False,
                "voice_state": "STANDBY",
                "stt_available": True,
                "voice_muted": False
            }

            # First update sets initial cache
            hud.update_hud("STANDBY", diag)
            self.assertEqual(hud._last_state, "STANDBY")
            self.assertEqual(hud._last_voice_txt, "🎙️ MIC: STANDBY")

            # Mock config to count invocations on second identical tick
            with patch.object(hud.lbl_state, "config") as mock_state_config, \
                 patch.object(hud.lbl_voice, "config") as mock_voice_config:
                hud.update_hud("STANDBY", diag)
                mock_state_config.assert_not_called()
                mock_voice_config.assert_not_called()

            # State change triggers only the affected widget
            with patch.object(hud.lbl_state, "config") as mock_state_config:
                hud.update_hud("LISTENING", diag)
                mock_state_config.assert_called_once()
                self.assertEqual(hud._last_state, "LISTENING")

            root.destroy()
        except tk.TclError:
            self.skipTest("Tkinter display unavailable in test environment")

    # =========================================================================
    # Task 2: Speech Recognition Accuracy & Noise Filtering
    # =========================================================================

    def test_stt_language_configuration_support(self):
        """Verifies configurable language settings (auto, en, hi, hinglish)."""
        stt = SystemSTT()
        self.assertIn(self.settings.stt_language.lower(), ["auto", "en", "hi", "hinglish"])
        self.assertIsNotNone(stt.WHISPER_PROMPT)
        self.assertIn("Hinglish", stt.WHISPER_PROMPT)
        self.assertIn("Hindi", stt.WHISPER_PROMPT)

    def test_stt_filters_youtube_subtitle_hallucinations(self):
        """Verifies Vietnamese and English YouTube subtitle hallucination patterns are suppressed."""
        # Foreign channel subscription hallucination
        vietnamese_hallucination = "Hãy subscribe cho kênh La La School Để không bỏ lỡ những video hấp dẫn"
        self.assertTrue(SystemSTT.is_noise_or_hallucination(vietnamese_hallucination))

        # English subtitle credits hallucinations
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Please like and subscribe to the channel"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Subtitles by Amara.org"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Thanks for watching!"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Transcribed by YouTube"))

    def test_stt_filters_isolated_silence_noise_particles(self):
        """Verifies random single-syllable particles hallucinated on silence are filtered."""
        self.assertTrue(SystemSTT.is_noise_or_hallucination("झाल"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("झाल."))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("है."))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("है"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("हुआ है"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("ने ने"))

    def test_stt_preserves_valid_short_voice_commands(self):
        """Verifies legitimate short commands are not filtered as noise."""
        valid_commands = ["stop", "ruko", "kholo", "close", "open", "help", "calc", "code", "notepad"]
        for cmd in valid_commands:
            self.assertFalse(SystemSTT.is_noise_or_hallucination(cmd), f"Command '{cmd}' must be valid speech")

    def test_stt_microphone_error_handled_without_crash(self):
        """Verifies missing microphone or device index failure returns None gracefully."""
        stt = SystemSTT()
        with patch.object(stt, "_get_microphone", side_effect=OSError("No recording device found")):
            res = stt.listen_and_transcribe(timeout_sec=0.5)
            self.assertIsNone(res)

    # =========================================================================
    # Task 3: Faster Response & Latency Metrics
    # =========================================================================

    def test_assistant_get_status_uses_cached_health_check(self):
        """Verifies assistant.get_status() does not query the network synchronously every tick."""
        ast = JarvisAssistant()
        with patch.object(ast.brain.router.registry, "get_provider") as mock_get_provider:
            mock_prov = MagicMock()
            mock_prov.health_check.return_value = {"status": "AVAILABLE", "message": "OK"}
            mock_get_provider.return_value = mock_prov

            # First call executes health check
            status1 = ast.get_status(refresh_health=True)
            self.assertEqual(status1["provider_status"], "AVAILABLE")
            self.assertEqual(mock_prov.health_check.call_count, 1)

            # Subsequent call within TTL reuses cached health check
            status2 = ast.get_status()
            self.assertEqual(status2["provider_status"], "AVAILABLE")
            self.assertEqual(mock_prov.health_check.call_count, 1)

    def test_latency_metrics_are_strictly_non_overlapping(self):
        """Verifies granular stage timing metrics across capture, STT, planning, tool, AI, and TTS."""
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        metrics = vm._record_turn_timing(
            capture_sec=1.20,
            stt_sec=0.45,
            ai_sec=1.10,
            tts_sec=0.80,
            planning_sec=0.15,
            tool_sec=0.25
        )
        self.assertEqual(metrics["capture_duration_sec"], 1.2)
        self.assertEqual(metrics["stt_duration_sec"], 0.45)
        self.assertEqual(metrics["planning_duration_sec"], 0.15)
        self.assertEqual(metrics["tool_duration_sec"], 0.25)
        self.assertEqual(metrics["ai_duration_sec"], 1.1)
        self.assertEqual(metrics["tts_duration_sec"], 0.8)
        self.assertAlmostEqual(metrics["total_turn_sec"], 3.95, places=2)

    def test_rapid_duplicate_command_suppression(self):
        """Verifies identical voice commands captured in quick succession are safely suppressed."""
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        cmd = "open notepad.exe"

        # First dispatch should be accepted
        self.assertTrue(vm._should_process_command(cmd))

        # Duplicate dispatch within 1.0s must be suppressed
        self.assertFalse(vm._should_process_command(cmd))

        # Distinct command is accepted
        self.assertTrue(vm._should_process_command("open calc.exe"))

    # =========================================================================
    # Task 4: Voice Turn-Taking & Conversational Follow-up Experience
    # =========================================================================

    def test_conversational_follow_up_window_activation(self):
        """Verifies voice manager supports conversational follow-ups without repeating wake word."""
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        self.assertFalse(vm._follow_up_active)

        # Trigger follow-up window
        vm._follow_up_active = True
        vm._follow_up_deadline = time.time() + 4.5
        self.assertTrue(vm._follow_up_active)
        self.assertGreater(vm._follow_up_deadline, time.time())

        # Emergency stop immediately invalidates follow-up window
        self.emergency_stop.trigger(reason="Test Stop")
        vm._on_emergency_stop(reason="Test Stop")
        self.assertFalse(vm._follow_up_active)

    def test_emergency_stop_halts_active_speech_and_processing(self):
        """Verifies emergency stop terminates TTS playback and resets states."""
        tts = MockTTS()
        vm = VoiceManager(stt=MockSTT([]), tts=tts)
        vm.unmute()

        # While Emergency Stop is triggered, speak must return False
        self.emergency_stop.trigger(reason="Safety test")
        res = vm.speak("This should not play")
        self.assertFalse(res)
        self.assertEqual(len(tts.spoken_phrases), 0)


if __name__ == "__main__":
    unittest.main()

