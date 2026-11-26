"""Unit tests for Filesystem, Application, and System Info Tools."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.filesystem_tool import FilesystemTool
from tools.application_tool import ApplicationTool
from tools.system_info_tool import SystemInfoTool


class TestFilesystemAndAppTools(unittest.TestCase):

    def setUp(self):
        self.fs_tool = FilesystemTool()
        self.app_tool = ApplicationTool()
        self.sys_tool = SystemInfoTool()
        self.test_dir = PROJECT_ROOT / "data" / "test_sandbox"
        self.test_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        import shutil
        if self.test_dir.exists():
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_filesystem_safe_lifecycle(self):
        target_file = self.test_dir / "jarvis_note.txt"

        # 1. Write
        res_write = self.fs_tool.execute(action="write", path=str(target_file), content="Test content from JARVIS")
        self.assertTrue(res_write.success)

        # 2. Exists
        res_exists = self.fs_tool.execute(action="exists", path=str(target_file))
        self.assertTrue(res_exists.success)
        self.assertTrue(res_exists.data["exists"])

        # 3. Read
        res_read = self.fs_tool.execute(action="read", path=str(target_file))
        self.assertTrue(res_read.success)
        self.assertEqual(res_read.data, "Test content from JARVIS")

        # 4. List
        res_list = self.fs_tool.execute(action="list", path=str(self.test_dir))
        self.assertTrue(res_list.success)
        self.assertTrue(any(f["name"] == "jarvis_note.txt" for f in res_list.data))

        # 5. Delete (recycled)
        res_del = self.fs_tool.execute(action="delete", path=str(target_file))
        self.assertTrue(res_del.success)
        self.assertFalse(target_file.exists())

    def test_filesystem_blocks_system_directory(self):
        # Attempt to write to Windows System32
        bad_path = r"C:\Windows\System32\hacked.dll"
        res = self.fs_tool.execute(action="write", path=bad_path, content="dangerous")
        self.assertFalse(res.success)
        self.assertIn("Security Sandbox Violation", res.error)

    def test_application_tool_security(self):
        # Disapproved application must be rejected
        res = self.app_tool.execute(action="launch", app_name="malware_script.exe")
        self.assertFalse(res.success)
        self.assertIn("Security Restriction", res.error)

        # Approved application list inspection
        res_list = self.app_tool.execute(action="list_approved")
        self.assertTrue(res_list.success)
        self.assertIn("calc.exe", res_list.data)

        # Process running check for approved app
        res_running = self.app_tool.execute(action="is_running", app_name="calc.exe")
        self.assertTrue(res_running.success)
        self.assertIn("is_running", res_running.data)

    def test_system_info_tool(self):
        res = self.sys_tool.execute(metric="all")
        self.assertTrue(res.success)
        self.assertIn("cpu", res.data)
        self.assertIn("memory", res.data)
        self.assertIn("disk", res.data)
        self.assertIn("os", res.data)


if __name__ == "__main__":
    unittest.main()
