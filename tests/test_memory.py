"""Unit tests for JARVIS Memory Subsystem."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from memory.short_term import ShortTermMemory
from memory.long_term import LongTermMemory
from memory.conversation_store import ConversationStore
from memory.embeddings import HashEmbeddingProvider
from memory.vector_store import LocalVectorStore


class TestMemorySubsystem(unittest.TestCase):

    def setUp(self):
        self.test_data_dir = PROJECT_ROOT / "data" / "test_memory"
        self.test_data_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        import shutil
        if self.test_data_dir.exists():
            shutil.rmtree(self.test_data_dir, ignore_errors=True)

    def test_short_term_memory_window(self):
        stm = ShortTermMemory(max_turns=3)
        stm.add_turn("user", "1")
        stm.add_turn("assistant", "2")
        stm.add_turn("user", "3")
        stm.add_turn("assistant", "4")

        # Window capacity is 3, turn "1" should have rolled off
        self.assertEqual(stm.count(), 3)
        msgs = stm.get_messages()
        self.assertEqual(msgs[0]["content"], "2")
        self.assertEqual(msgs[-1]["content"], "4")

    def test_long_term_memory_store_and_security(self):
        ltm_file = self.test_data_dir / "test_ltm.json"
        ltm = LongTermMemory(storage_path=ltm_file)

        # Store benign preference
        ok = ltm.store_fact("preferred_language", "Python", category="preferences")
        self.assertTrue(ok)
        self.assertEqual(ltm.get_fact("preferred_language"), "Python")

        # Attempt to store password or API key -> MUST BE BLOCKED
        blocked1 = ltm.store_fact("my_api_key", "sk-secret-123456789")
        self.assertFalse(blocked1)
        self.assertIsNone(ltm.get_fact("my_api_key"))

        blocked2 = ltm.store_fact("bank_password", "supersecret123")
        self.assertFalse(blocked2)

        # Delete fact
        deleted = ltm.delete_fact("preferred_language")
        self.assertTrue(deleted)
        self.assertIsNone(ltm.get_fact("preferred_language"))

    def test_conversation_store(self):
        store_dir = self.test_data_dir / "sessions"
        cs = ConversationStore(store_dir=store_dir)
        session_id = "test-session-123"
        messages = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Greetings"}
        ]
        saved = cs.save_session(session_id, messages)
        self.assertTrue(saved)

        loaded = cs.load_session(session_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["messages"][0]["content"], "Hello")

        sessions = cs.list_sessions()
        self.assertIn(session_id, sessions)

        cs.delete_session(session_id)
        self.assertIsNone(cs.load_session(session_id))

    def test_vector_store_similarity_search(self):
        vec_file = self.test_data_dir / "test_vec.json"
        vs = LocalVectorStore(embedding_provider=HashEmbeddingProvider(dimension=64), index_file=vec_file)

        vs.add("doc1", "Python programming language and data science", metadata={"topic": "coding"})
        vs.add("doc2", "Making homemade Italian pasta and pizza dough", metadata={"topic": "cooking"})

        # Search for programming query
        results = vs.search("Python software development", top_k=1)
        self.assertTrue(len(results) > 0)
        self.assertEqual(results[0].id, "doc1")
        self.assertGreater(results[0].score, 0.0)


    def test_corrupted_memory_file_handled_safely(self):
        """Verifies corrupted JSON memory file is quarantined and recovered without crash."""
        ltm_file = self.test_data_dir / "corrupted_ltm.json"
        # Write malformed JSON
        with open(ltm_file, "w", encoding="utf-8") as f:
            f.write("{ bad_json: this is not valid json! ")

        # Loading must not raise exception
        ltm = LongTermMemory(storage_path=ltm_file)
        self.assertEqual(ltm.list_all(), {})

        # Backup file must have been created
        backup_file = ltm_file.with_suffix(".json.corrupted")
        self.assertTrue(backup_file.exists())

        # Safe recovery: storing a fact works normally
        ok = ltm.store_fact("ide", "VS Code")
        self.assertTrue(ok)
        self.assertEqual(ltm.get_fact("ide"), "VS Code")

    def test_secrets_and_credentials_strictly_excluded(self):
        """Verifies API keys, tokens, passwords, and sensitive identifiers are strictly blocked."""
        ltm_file = self.test_data_dir / "safe_ltm.json"
        ltm = LongTermMemory(storage_path=ltm_file)

        secret_samples = [
            ("groq_key", "gsk_1234567890abcdef1234567890abcdef"),
            ("openai_key", "sk-1234567890abcdef1234567890abcdef"),
            ("github_token", "ghp_1234567890abcdef1234567890abcdef"),
            ("jwt_token", "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ"),
            ("user_password", "MyP@ssw0rd!"),
            ("card_number", "credit_card: 4111-2222-3333-4444"),
            ("security_code", "cvv is 999"),
            ("ssn_id", "ssn: 123-45-6789"),
            ("aadhaar_no", "aadhaar: 1234 5678 9012"),
            ("private_key", "-----BEGIN RSA PRIVATE KEY-----"),
        ]

        for key, secret in secret_samples:
            stored = ltm.store_fact(key, secret)
            self.assertFalse(stored, f"Failed to reject sensitive data: {key} -> {secret}")
            self.assertIsNone(ltm.get_fact(key))

        # Legitimate non-sensitive user preferences are accepted
        self.assertTrue(ltm.store_fact("ui_theme", "dark"))
        self.assertTrue(ltm.store_fact("editor", "VS Code"))
        self.assertEqual(ltm.get_fact("ui_theme"), "dark")

    def test_memory_capacity_limit_enforced(self):
        """Verifies memory store prevents unbounded growth by enforcing max_memory_facts."""
        ltm_file = self.test_data_dir / "capacity_ltm.json"
        ltm = LongTermMemory(storage_path=ltm_file)
        ltm.settings.max_memory_facts = 3

        # Store 3 facts up to capacity
        self.assertTrue(ltm.store_fact("k1", "v1"))
        self.assertTrue(ltm.store_fact("k2", "v2"))
        self.assertTrue(ltm.store_fact("k3", "v3"))
        self.assertEqual(len(ltm.list_all()), 3)

        # 4th new fact must be rejected to prevent unbounded growth
        self.assertFalse(ltm.store_fact("k4", "v4"))
        self.assertEqual(len(ltm.list_all()), 3)

        # Updating existing key within capacity is allowed
        self.assertTrue(ltm.store_fact("k1", "updated_v1"))
        self.assertEqual(ltm.get_fact("k1"), "updated_v1")

    def test_forget_fact_by_query(self):
        """Verifies forgetting facts by exact key or value substring."""
        ltm_file = self.test_data_dir / "forget_ltm.json"
        ltm = LongTermMemory(storage_path=ltm_file)

        ltm.store_fact("pref_editor", "Visual Studio Code")
        ltm.store_fact("pref_theme", "Cyberpunk Dark")

        # Forget by value query
        forgotten = ltm.forget_fact_by_query("visual studio")
        self.assertEqual(forgotten, "pref_editor")
        self.assertIsNone(ltm.get_fact("pref_editor"))

        # Forget by key query
        forgotten2 = ltm.forget_fact_by_query("pref_theme")
        self.assertEqual(forgotten2, "pref_theme")
        self.assertIsNone(ltm.get_fact("pref_theme"))

        # Non-existent query returns None
        self.assertIsNone(ltm.forget_fact_by_query("nonexistent"))

    def test_clear_all_memory(self):
        """Verifies clearing memory empties cache and file."""
        ltm_file = self.test_data_dir / "clear_ltm.json"
        ltm = LongTermMemory(storage_path=ltm_file)

        ltm.store_fact("p1", "value1")
        ltm.store_fact("p2", "value2")
        self.assertEqual(len(ltm.list_all()), 2)

        self.assertTrue(ltm.clear_all())
        self.assertEqual(ltm.list_all(), {})


if __name__ == "__main__":
    unittest.main()
