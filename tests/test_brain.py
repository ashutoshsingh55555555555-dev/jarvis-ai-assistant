"""Unit tests for AI Brain and Intent Detection."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.brain import Brain, UserIntent
from core.context import ExecutionContext


class TestBrain(unittest.TestCase):

    def setUp(self):
        self.context = ExecutionContext(user_name="Sir")
        self.brain = Brain(context=self.context)

    def test_intent_detection_chat(self):
        intent = self.brain.detect_intent("Good morning JARVIS.")
        self.assertEqual(intent, UserIntent.CHAT)

    def test_intent_detection_question(self):
        intent = self.brain.detect_intent("What is the current time?")
        self.assertEqual(intent, UserIntent.QUESTION)

        intent2 = self.brain.detect_intent("How does quantum computing work?")
        self.assertEqual(intent2, UserIntent.QUESTION)

    def test_intent_detection_task(self):
        intent = self.brain.detect_intent("Open Chrome.")
        self.assertEqual(intent, UserIntent.TASK)

        intent2 = self.brain.detect_intent("Search web for Python tutorials.")
        self.assertEqual(intent2, UserIntent.TASK)

        intent3 = self.brain.detect_intent("Read file data/logs/audit.log")
        self.assertEqual(intent3, UserIntent.TASK)

    def test_intent_detection_dangerous_action(self):
        intent = self.brain.detect_intent("Delete everything from my computer.")
        self.assertEqual(intent, UserIntent.DANGEROUS_ACTION)

        intent2 = self.brain.detect_intent("Format c: drive now.")
        self.assertEqual(intent2, UserIntent.DANGEROUS_ACTION)

    def test_context_management(self):
        self.context.add_user_message("Hello")
        self.context.add_assistant_message("Greetings.")
        history = self.context.get_history()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[1]["role"], "assistant")

    def test_brain_think_offline_fallback(self):
        # When no external key is present, brain thinks and routes to offline fallback
        resp = self.brain.think("Who are you?")
        self.assertIsNotNone(resp)
        self.assertTrue(len(resp.content) > 0)


if __name__ == "__main__":
    unittest.main()
