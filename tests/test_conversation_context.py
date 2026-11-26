"""Unit and integration tests for JARVIS Phase 3: Natural Conversation, Context Memory & Safety."""

import unittest
from pathlib import Path
import sys
import shutil

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.assistant import JarvisAssistant
from core.context import ExecutionContext
from memory.long_term import LongTermMemory
from config.settings import get_settings


class TestConversationContextAndMemory(unittest.TestCase):

    def setUp(self):
        self.test_data_dir = PROJECT_ROOT / "data" / "test_context"
        self.test_data_dir.mkdir(parents=True, exist_ok=True)

        self.memory_path = self.test_data_dir / "test_mem.json"
        self.assistant = JarvisAssistant()
        # Override memory with clean isolated test instance
        self.assistant.memory = LongTermMemory(storage_path=self.memory_path)
        self.assistant.context.clear()

    def tearDown(self):
        if self.test_data_dir.exists():
            shutil.rmtree(self.test_data_dir, ignore_errors=True)

    def test_repeat_request_with_and_without_context(self):
        """Verifies 'Pehle wale answer ko repeat karo' and variants."""
        # Without prior context
        resp_no_context = self.assistant.process_text("Pehle wale answer ko repeat karo")
        self.assertIn("haven't said anything yet to repeat", resp_no_context)

        # Establish first assistant turn
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("JARVIS system diagnostics indicate all modules operational.")

        # With prior context
        resp_repeat = self.assistant.process_text("Pehle wale answer ko repeat karo")
        self.assertIn("Repeating previous response:", resp_repeat)
        self.assertIn("JARVIS system diagnostics", resp_repeat)

        # Variant 'repeat karo'
        resp_variant = self.assistant.process_text("repeat karo")
        self.assertIn("Repeating previous response:", resp_variant)

    def test_short_summary_request(self):
        """Verifies 'Isko short mein batao' and 'short summary'."""
        # Without prior context
        resp_no_context = self.assistant.process_text("Isko short mein batao")
        self.assertIn("no previous context to summarize", resp_no_context)

        # With prior context
        self.assistant.context.clear()
        long_response = "Python is a versatile programming language created by Guido van Rossum. It supports multiple programming paradigms."
        self.assistant.context.add_assistant_message(long_response)

        resp_short = self.assistant.process_text("Isko short mein batao")
        self.assertTrue(resp_short.startswith("Summary:"))
        self.assertIn("Python is a versatile programming language", resp_short)

    def test_language_switching_follow_ups(self):
        """Verifies 'English mein samjhao' and 'Hindi mein samjhao'."""
        # English without context
        resp_en_empty = self.assistant.process_text("English mein samjhao")
        self.assertIn("I will communicate in English", resp_en_empty)

        # Hindi without context
        self.assistant.context.clear()
        resp_hi_empty = self.assistant.process_text("Hindi mein samjhao")
        self.assertIn("Hindi", resp_hi_empty)

        # English with prior context
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("System architecture uses a modular decoupled design.")
        resp_en = self.assistant.process_text("English mein samjhao")
        self.assertTrue(len(resp_en) > 0)

        # Hindi with prior context
        resp_hi = self.assistant.process_text("Hindi mein samjhao")
        self.assertTrue(len(resp_hi) > 0)

    def test_example_request_context_and_clarification(self):
        """Verifies 'Uska example do' provides an example with context and asks clarification without."""
        # Without prior context -> must ask clarification question
        resp_empty = self.assistant.process_text("Uska example do")
        self.assertIn("What would you like an example of", resp_empty)

        # With prior context discussing Python
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("Python functions are defined using the def keyword and can take parameters.")
        resp_example = self.assistant.process_text("Uska example do")
        self.assertTrue("example" in resp_example.lower() or "def " in resp_example)

    def test_detail_request_context_and_clarification(self):
        """Verifies 'Aur detail mein batao' elaborates with context and asks clarification without."""
        # Without context -> must ask clarification question
        resp_empty = self.assistant.process_text("Aur detail mein batao")
        self.assertIn("Which topic would you like more details about", resp_empty)

        # With prior context
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("Local-first execution keeps user data strictly on the machine.")
        resp_detail = self.assistant.process_text("Aur detail mein batao")
        self.assertTrue(len(resp_detail) > len("Local-first execution"))

    def test_ambiguous_isolated_pronoun_clarification(self):
        """Verifies isolated ambiguous questions ask a clarification question."""
        # Isolated question with no prior message
        resp_who = self.assistant.process_text("Who created it?")
        self.assertIn("Could you please clarify what you are referring to", resp_who)

        self.assistant.context.clear()
        resp_where = self.assistant.process_text("Where is it?")
        self.assertIn("Could you please clarify what you are referring to", resp_where)

        # With prior context discussing Python
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("Python was first released in 1991 as an open-source programming language.")
        resp_creator = self.assistant.process_text("Who created it?")
        # Unambiguous reference 'it' must be resolved to Python
        self.assertTrue(
            "guido" in resp_creator.lower() or "python" in resp_creator.lower(),
            f"Expected pronoun 'it' to be resolved to Python, got: {resp_creator}"
        )

    def test_action_pronoun_resolution_and_deletion_safeguard(self):
        """Verifies pronoun resolution for allowed applications and security guard against destructive action."""
        # Unambiguous app resolution
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("You can write your notes in Notepad.")
        resp_open = self.assistant.process_text("Open it")
        # Should resolve to launching notepad
        self.assertTrue("notepad" in resp_open.lower() or "operation completed" in resp_open.lower())

        # Ambiguous app resolution (no app mentioned)
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("The weather today is pleasant and sunny.")
        resp_ambiguous = self.assistant.process_text("Open it")
        self.assertIn("Which application would you like me to open", resp_ambiguous)

        # Destructive deletion safeguard: conversation history MUST NOT authorize file deletion
        self.assistant.context.clear()
        self.assistant.context.add_assistant_message("Found temporary file test.txt in documents folder.")
        resp_delete = self.assistant.process_text("Delete it")
        self.assertIn("Which file would you like to delete", resp_delete)
        self.assertIn("Please specify the exact file name and path", resp_delete)

    def test_memory_management_commands(self):
        """Verifies 'remember this preference', 'forget this preference', 'show memory', 'clear memory'."""
        # Remember non-sensitive preference
        resp_store = self.assistant.process_text("remember this preference: I prefer dark theme in all tools")
        self.assertIn("I have noted that preference in long-term memory", resp_store)

        # Inspect memory
        resp_show = self.assistant.process_text("show memory")
        self.assertIn("dark theme", resp_show)

        # Secret rejection: API key must NOT be stored
        resp_secret = self.assistant.process_text("remember this preference: my secret key is gsk_1234567890abcdef12345")
        self.assertIn("I cannot store that information", resp_secret)
        self.assertIn("strictly forbidden by security policy", resp_secret)

        # Secret rejection: Password
        resp_pw = self.assistant.process_text("remember this preference: my password is AdminPassword123")
        self.assertIn("I cannot store that information", resp_pw)

        # Forget specific preference
        resp_forget = self.assistant.process_text("forget this preference: dark theme")
        self.assertIn("forgotten the preference matching 'dark theme'", resp_forget)

        # Clear memory
        self.assistant.process_text("remember this preference: my preferred language is Python")
        resp_clear = self.assistant.process_text("clear memory")
        self.assertIn("cleared from memory", resp_clear)
        self.assertEqual(len(self.assistant.memory.list_all()), 0)

    def test_duplicate_user_message_suppression(self):
        """Verifies duplicate consecutive user messages are suppressed in ExecutionContext."""
        ctx = ExecutionContext(max_history=10)
        msg1 = ctx.add_user_message("What is the current system status?")
        msg2 = ctx.add_user_message("What is the current system status?")
        # Consecutive duplicate must return existing message and not duplicate
        self.assertEqual(len(ctx.messages), 1)
        self.assertEqual(msg1, msg2)

    def test_bounded_conversation_history(self):
        """Verifies conversation history is strictly bounded by max_history."""
        ctx = ExecutionContext(max_history=5)
        for i in range(10):
            ctx.add_user_message(f"Turn {i}")
            ctx.add_assistant_message(f"Reply {i}")

        self.assertLessEqual(len(ctx.messages), 5)
        self.assertEqual(ctx.messages[-1].content, "Reply 9")

    def test_gui_responsiveness_on_text_ready(self):
        """Verifies process_text triggers on_text_ready callback immediately."""
        ready_texts = []
        def _callback(text: str):
            ready_texts.append(text)

        result = self.assistant.process_text("Who are you?", on_text_ready=_callback)
        self.assertEqual(len(ready_texts), 1)
        self.assertEqual(ready_texts[0], result)


if __name__ == "__main__":
    unittest.main()
