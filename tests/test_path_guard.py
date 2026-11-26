"""Unit tests for PathGuard security sandbox."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from security.path_guard import PathGuard


class TestPathGuard(unittest.TestCase):

    def setUp(self):
        self.guard = PathGuard()
        self.safe_dir = PROJECT_ROOT / "data"

    def test_safe_path_inside_project_data(self):
        safe_file = self.safe_dir / "test.txt"
        is_safe, reason = self.guard.is_safe_path(safe_file)
        self.assertTrue(is_safe, f"Expected safe path for data folder, got: {reason}")

    def test_blocked_windows_directory(self):
        windows_path = Path(r"C:\Windows\System32\cmd.exe")
        is_safe, reason = self.guard.is_safe_path(windows_path)
        self.assertFalse(is_safe)
        self.assertIn("Access to system directory is strictly prohibited", reason)

    def test_blocked_program_files(self):
        prog_path = Path(r"C:\Program Files\Common Files")
        is_safe, reason = self.guard.is_safe_path(prog_path)
        self.assertFalse(is_safe)
        self.assertIn("Access to system directory is strictly prohibited", reason)

    def test_path_traversal_detection(self):
        traversal_path = self.safe_dir / ".." / ".." / "Windows" / "System32"
        is_safe, reason = self.guard.is_safe_path(traversal_path)
        self.assertFalse(is_safe)

    def test_blocked_sensitive_file_patterns(self):
        ssh_key = self.safe_dir / "id_rsa"
        is_safe, reason = self.guard.is_safe_path(ssh_key)
        self.assertFalse(is_safe)
        self.assertIn("sensitive file or pattern", reason)

        env_file = self.safe_dir / ".env"
        is_safe, reason = self.guard.is_safe_path(env_file)
        self.assertFalse(is_safe)
        self.assertIn("sensitive file or pattern", reason)


if __name__ == "__main__":
    unittest.main()
