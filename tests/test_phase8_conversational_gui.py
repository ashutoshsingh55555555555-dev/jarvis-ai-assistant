"""Comprehensive tests for Phase 8: ChatGPT-Level Conversational Intelligence & Premium GUI."""

import unittest
from unittest.mock import MagicMock, patch
import tkinter as tk
from core.assistant import JarvisAssistant
from core.context import ExecutionContext
from memory.conversation_store import ConversationStore
from ui.components.chat_view import ChatView
from ui.components.voice_visualizer import VoiceVisualizerHUD
from voice.voice_manager import VoiceState


class TestPhase8ConversationalIntelligence(unittest.TestCase):
    """Verifies Phase 8 Hinglish comprehension, conversational context, and streaming."""

    def setUp(self):
        self.context = ExecutionContext(user_name="Ashutosh")
        self.assistant = JarvisAssistant(context=self.context)

    def test_easy_language_anaphora_resolution(self):
        """Verifies 'isko thoda aur easy language mein samjhao' resolves to previous response."""
        self.context.add_assistant_message("Recursion is a programming method where a function calls itself directly or indirectly.")

        with patch.object(self.assistant.brain, "think") as mock_think:
            mock_resp = MagicMock()
            mock_resp.content = "Bhai recursion ka matlab hai jab ek function apne aap ko call kare!"
            mock_resp.tool_calls = []
            mock_resp.error = None
            mock_think.return_value = mock_resp

            resp = self.assistant.process_text("isko thoda aur easy language mein samjhao")

            mock_think.assert_called_once()
            called_input = mock_think.call_args[0][0]
            # Must reference the previous explanation
            self.assertIn("Recursion is a programming method", called_input)
            self.assertIn("Bhai recursion ka matlab", resp)

    def test_streaming_token_callback_dispatch(self):
        """Verifies that on_token callback is properly forwarded to Brain.think."""
        tokens_received = []

        def token_collector(token: str):
            tokens_received.append(token)

        with patch.object(self.assistant.brain, "think") as mock_think:
            mock_resp = MagicMock()
            mock_resp.content = "Python list comprehension is concise."
            mock_resp.tool_calls = []
            mock_resp.error = None
            mock_think.return_value = mock_resp

            self.assistant.process_text("Explain list comprehension", on_token=token_collector)

            mock_think.assert_called_once()
            _, kwargs = mock_think.call_args
            self.assertEqual(kwargs.get("stream_callback"), token_collector)

    def test_session_lifecycle_persistence(self):
        """Verifies start_new_session, list_stored_sessions, load_stored_session, and clear_current_session."""
        # Add messages to current session
        self.assistant.context.add_user_message("Bhai mujhe list comprehension samjhao")
        self.assistant.context.add_assistant_message("List comprehension Python ka compact syntax hai.")

        old_session_id = self.assistant.context.session_id

        # Start new session
        new_session_id = self.assistant.start_new_session()
        self.assertNotEqual(old_session_id, new_session_id)
        self.assertEqual(len(self.assistant.context.messages), 0)

        # Verify old session was saved to store
        sessions = self.assistant.list_stored_sessions()
        self.assertIn(old_session_id, sessions)

        # Load old session back
        restored = self.assistant.load_stored_session(old_session_id)
        self.assertIsNotNone(restored)
        self.assertEqual(len(self.assistant.context.messages), 2)
        self.assertEqual(self.assistant.context.messages[0].content, "Bhai mujhe list comprehension samjhao")

        # Clear current session
        self.assistant.clear_current_session()
        self.assertEqual(len(self.assistant.context.messages), 0)


class TestPhase8GuiComponents(unittest.TestCase):
    """Verifies Tkinter GUI rendering, multiline shortcuts, and Voice Visualizer."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except Exception:
            cls.root = None

    @classmethod
    def tearDownClass(cls):
        if cls.root:
            try:
                cls.root.destroy()
            except Exception:
                pass

    def test_chat_view_markdown_and_welcome(self):
        """Verifies ChatView renders formatted markdown, code blocks, and welcome screen."""
        if not self.root:
            self.skipTest("Tkinter GUI not available in headless environment")

        chat = ChatView(self.root)
        chat.show_welcome("Ashutosh")
        content = chat.text_area.get("1.0", "end-1c")
        self.assertIn("J.A.R.V.I.S.", content)
        self.assertIn("Namaste Ashutosh", content)

        # Test message with code block
        sample_code_msg = "Here is the code:\n```python\n[x**2 for x in range(5)]\n```\nEnjoy coding!"
        chat.append_message("assistant", sample_code_msg)
        rendered = chat.text_area.get("1.0", "end-1c")
        self.assertIn("[PYTHON]", rendered)
        self.assertIn("[x**2 for x in range(5)]", rendered)

    def test_chat_view_token_streaming(self):
        """Verifies start_assistant_streaming and append_stream_token."""
        if not self.root:
            self.skipTest("Tkinter GUI not available in headless environment")

        chat = ChatView(self.root)
        chat.start_assistant_streaming()
        chat.append_stream_token("Namaste ")
        chat.append_stream_token("Sir, ")
        chat.append_stream_token("kaise hain aap?")
        chat.finish_assistant_streaming()

        content = chat.text_area.get("1.0", "end-1c")
        self.assertIn("JARVIS", content)
        self.assertIn("Namaste Sir, kaise hain aap?", content)

    def test_voice_visualizer_hud_states(self):
        """Verifies VoiceVisualizerHUD updates its internal animation state across all voice states."""
        if not self.root:
            self.skipTest("Tkinter GUI not available in headless environment")

        hud = VoiceVisualizerHUD(self.root, width=100, height=24)
        for state in [VoiceState.STANDBY, VoiceState.LISTENING, VoiceState.PROCESSING, VoiceState.SPEAKING]:
            hud.set_state(state)
            self.assertEqual(hud._state_str, state.value.upper())

    def test_entry_multiline_key_interception(self):
        """Verifies that Shift+Enter allows newline while Enter alone sends."""
        from ui.desktop_app import JarvisDesktopApp
        if not self.root:
            self.skipTest("Tkinter GUI not available in headless environment")

        # Mock event objects
        class MockEvent:
            def __init__(self, state):
                self.keysym = "Return"
                self.state = state  # 0x0001 = Shift, 0x0000 = None

        shift_event = MockEvent(state=0x0001)
        plain_event = MockEvent(state=0x0000)

        with patch("ui.desktop_app.JarvisAssistant"):
            app = JarvisDesktopApp(self.root)
            # Shift+Return returns None (allowing newline)
            res_shift = app._on_entry_key(shift_event)
            self.assertIsNone(res_shift)

            # Plain Return returns 'break' (intercepted for send)
            with patch.object(app, "_on_send_pressed") as mock_send:
                res_plain = app._on_entry_key(plain_event)
                self.assertEqual(res_plain, "break")
                mock_send.assert_called_once()


if __name__ == "__main__":
    unittest.main()

