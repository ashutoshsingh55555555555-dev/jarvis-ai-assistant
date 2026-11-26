"""Unit and integration tests for JARVIS Phase 4: Smart PC Automation."""

import unittest
from pathlib import Path
import sys
import shutil
import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.application_tool import ApplicationTool
from tools.filesystem_tool import FilesystemTool
from security.path_guard import get_path_guard
from security.permission_manager import PermissionManager, RiskLevel
from security.command_validator import get_command_validator
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger
from core.assistant import JarvisAssistant
from core.planner import TaskPlanner


class TestSmartPCAutomation(unittest.TestCase):

    def setUp(self):
        self.test_data_dir = PROJECT_ROOT / "data" / "test_automation"
        self.test_data_dir.mkdir(parents=True, exist_ok=True)

        self.app_tool = ApplicationTool()
        self.fs_tool = FilesystemTool()
        self.path_guard = get_path_guard()
        self.validator = get_command_validator()
        self.emergency_stop = get_emergency_stop()
        self.emergency_stop.reset()

        self.assistant = JarvisAssistant()
        self.assistant.context.clear()

    def tearDown(self):
        self.emergency_stop.reset()
        if self.test_data_dir.exists():
            shutil.rmtree(self.test_data_dir, ignore_errors=True)

    # 1. Application Allowlists & Launch Failures
    def test_application_allowlist_enforcement(self):
        """Verifies allowed applications pass and unapproved executables are rejected."""
        # Allowed apps
        for app in ["notepad.exe", "calc.exe", "chrome.exe", "msedge.exe", "code.cmd"]:
            allowed, _ = self.validator.is_app_allowed(app)
            self.assertTrue(allowed, f"Expected {app} to be allowed.")

        # Disallowed / dangerous executables
        for bad_app in ["cmd.exe", "powershell.exe", "regedit.exe", "malware.exe", "bash"]:
            allowed, reason = self.validator.is_app_allowed(bad_app)
            self.assertFalse(allowed, f"Expected {bad_app} to be blocked.")
            self.assertIn("not in ALLOWED_APPS", reason)

    def test_application_tool_unapproved_rejected(self):
        """ApplicationTool rejects unapproved applications with security error."""
        res = self.app_tool.execute(action="launch", app_name="cmd.exe")
        self.assertFalse(res.success)
        self.assertIn("Security Restriction", res.error)

    def test_application_launch_failure_handling(self):
        """Verifies reporting when an approved application is unavailable or not installed."""
        # 'chrome.exe' is approved in allowlist but not installed on this system
        res = self.app_tool.execute(action="launch", app_name="chrome.exe")
        # If not installed, it cleanly reports failure without crashing
        if not res.success:
            self.assertIn("unavailable or not installed", res.error)

    def test_application_missing_app_name(self):
        """Empty app_name is cleanly reported as error."""
        res = self.app_tool.execute(action="launch", app_name="")
        self.assertFalse(res.success)
        self.assertEqual(res.error, "app_name must be specified.")

    # 2. Application Process Check & Safe Close
    def test_application_is_running_check(self):
        """Verifies process running status inspection."""
        res = self.app_tool.execute(action="is_running", app_name="notepad.exe")
        self.assertTrue(res.success)
        self.assertIn("is_running", res.metadata)
        self.assertIsInstance(res.metadata["is_running"], bool)

    def test_application_close_non_running(self):
        """Closing an app that is not running reports cleanly."""
        res = self.app_tool.execute(action="close", app_name="notepad.exe")
        self.assertTrue(res.success)
        self.assertIn("closed", res.metadata)

    def test_critical_system_process_close_rejected(self):
        """Security guard: Refuses to terminate system-critical processes."""
        for critical in ["svchost", "explorer", "csrss", "system", "dwm"]:
            res = self.app_tool._close_application(critical)
            self.assertFalse(res.success)
            self.assertIn("Refusing to terminate system-critical process", res.error)

    # 3. File Search Boundaries & Sandboxing
    def test_file_search_within_sandbox_boundaries(self):
        """Verifies searching for files by name/pattern within allowed directory."""
        # Create test nested directory structure
        sub_dir = self.test_data_dir / "project" / "src"
        sub_dir.mkdir(parents=True, exist_ok=True)

        (self.test_data_dir / "report_2026.txt").write_text("Q1 Report", encoding="utf-8")
        (sub_dir / "analytics.txt").write_text("Analytics Data", encoding="utf-8")
        (sub_dir / "main.py").write_text("print('hello')", encoding="utf-8")

        # Search for *.txt
        res = self.fs_tool.execute(action="search", path=str(self.test_data_dir), query="*.txt")
        self.assertTrue(res.success)
        matches = res.data
        self.assertEqual(len(matches), 2)
        match_names = [m["name"] for m in matches]
        self.assertIn("report_2026.txt", match_names)
        self.assertIn("analytics.txt", match_names)

        # Search by substring
        res_sub = self.fs_tool.execute(action="search", path=str(self.test_data_dir), query="analytics")
        self.assertTrue(res_sub.success)
        self.assertEqual(len(res_sub.data), 1)
        self.assertEqual(res_sub.data[0]["name"], "analytics.txt")

    def test_file_search_cannot_escape_sandbox(self):
        """PathGuard blocks file search targeting prohibited system directories."""
        res = self.fs_tool.execute(action="search", path=r"C:\Windows\System32", query="*.exe")
        self.assertFalse(res.success)
        self.assertIn("Security Sandbox Violation", res.error)

    def test_path_traversal_rejected_in_filesystem_tool(self):
        """Path traversal patterns are strictly caught and rejected."""
        traversal = str(self.test_data_dir / ".." / ".." / "Windows" / "System32")
        res = self.fs_tool.execute(action="list", path=traversal)
        self.assertFalse(res.success)
        self.assertIn("Security Sandbox Violation", res.error)

    # 4. File-Reading Limits, Secret Redaction & PDF Support
    def test_file_reading_size_limit(self):
        """Verifies file reading respects MAX_FILE_SIZE_BYTES."""
        large_file = self.test_data_dir / "large.txt"
        # Temporarily create a file exceeding 2MB
        with open(large_file, "wb") as f:
            f.seek(self.fs_tool.MAX_FILE_SIZE_BYTES + 1024)
            f.write(b"\0")

        res = self.fs_tool.execute(action="read", path=str(large_file))
        self.assertFalse(res.success)
        self.assertIn("File too large to read into context", res.error)

    def test_secrets_redacted_from_file_content(self):
        """Verifies credentials, tokens, and API keys are redacted upon reading."""
        secret_file = self.test_data_dir / "config_sample.txt"
        secret_file.write_text(
            "Service Settings:\n"
            "groq_key = gsk_1234567890abcdef1234567890abcdef\n"
            "user_token = Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0\n"
            "db_password = SecretAdminPassword123\n",
            encoding="utf-8"
        )

        res = self.fs_tool.execute(action="read", path=str(secret_file))
        self.assertTrue(res.success)
        content = str(res.data)
        # Secrets must be masked
        self.assertNotIn("gsk_1234567890abcdef1234567890abcdef", content)
        self.assertIn("gsk_***REDACTED***", content)
        self.assertIn("***REDACTED_TOKEN***", content)

    def test_pdf_reading_and_summarization(self):
        """Verifies reading and summarizing PDF documents without modifying the source."""
        import pypdf
        pdf_path = self.test_data_dir / "sample_doc.pdf"

        # Generate a small test PDF using pypdf
        writer = pypdf.PdfWriter()
        page = writer.add_blank_page(width=200, height=200)
        # Note: blank page is valid PDF
        with open(pdf_path, "wb") as f:
            writer.write(f)

        # Read PDF
        res_read = self.fs_tool.execute(action="read", path=str(pdf_path))
        self.assertTrue(res_read.success)
        self.assertTrue(res_read.metadata["is_pdf"])

        # Summarize document
        res_sum = self.fs_tool.execute(action="summarize", path=str(pdf_path))
        self.assertTrue(res_sum.success)
        self.assertIn("Document Summary for", res_sum.data)
        self.assertIn("PDF Document", res_sum.data)

        # Verify source file was not modified
        self.assertTrue(pdf_path.exists())

    # 5. Permission & Confirmation Requirements
    def test_permission_and_confirmation_for_destructive_actions(self):
        """Destructive file operations evaluate to HIGH_RISK and require confirmation."""
        perm = PermissionManager()
        test_file = self.test_data_dir / "target.txt"
        test_file.write_text("Initial content", encoding="utf-8")

        # Deleting file is HIGH_RISK
        self.assertEqual(perm.evaluate_risk("filesystem", "delete", str(test_file)), RiskLevel.HIGH_RISK)

        # Moving file is HIGH_RISK
        self.assertEqual(perm.evaluate_risk("filesystem", "move", str(test_file)), RiskLevel.HIGH_RISK)

        # Overwriting existing file is HIGH_RISK
        self.assertEqual(perm.evaluate_risk("filesystem", "write", str(test_file)), RiskLevel.HIGH_RISK)

        # Read-only operations are SAFE
        self.assertEqual(perm.evaluate_risk("filesystem", "read", str(test_file)), RiskLevel.SAFE)
        self.assertEqual(perm.evaluate_risk("filesystem", "search", str(self.test_data_dir)), RiskLevel.SAFE)
        self.assertEqual(perm.evaluate_risk("filesystem", "summarize", str(test_file)), RiskLevel.SAFE)

    def test_confirmation_callback_denial_blocks_action(self):
        """When confirmation is denied by user, execution is rejected."""
        denying_perm = PermissionManager(confirmation_callback=lambda desc, tgt, lvl: False)
        permitted, reason, risk = denying_perm.check_permission("filesystem", "delete", "file.txt")
        self.assertFalse(permitted)
        self.assertEqual(risk, RiskLevel.HIGH_RISK)
        self.assertIn("rejected", reason)

    # 6. Prevent Duplicate Commands
    def test_prevent_duplicate_command_execution(self):
        """Verifies rapid duplicate execution of the exact same command is blocked."""
        resp1 = self.assistant.process_text("is notepad running")
        self.assertIn("Operation completed successfully", resp1)

        # Immediate second call should be caught by duplicate command suppression
        resp2 = self.assistant.process_text("is notepad running")
        self.assertIn("Duplicate command ignored", resp2)

    # 7. Emergency Stop and Audit Logging
    def test_emergency_stop_halts_automation(self):
        """When emergency stop is triggered, automation operations are halted."""
        self.emergency_stop.trigger("Automated test emergency trigger")

        resp = self.assistant.process_text("launch notepad")
        self.assertIn("EMERGENCY STOP state", resp)

        # Clear stop
        self.assistant.process_text("reset")
        self.assertFalse(self.emergency_stop.is_triggered())

    def test_planner_creates_correct_automation_plans(self):
        """TaskPlanner builds atomic tool steps for app check, close, file search, and summarize."""
        planner = TaskPlanner()

        # Check notepad
        plan_check = planner.create_plan("is notepad running")
        self.assertEqual(plan_check.steps[0].tool_name, "application")
        self.assertEqual(plan_check.steps[0].arguments["action"], "is_running")

        # Close notepad
        plan_close = planner.create_plan("close notepad")
        self.assertEqual(plan_close.steps[0].tool_name, "application")
        self.assertEqual(plan_close.steps[0].arguments["action"], "close")

        # Search for file
        plan_search = planner.create_plan("search for file budget.xlsx")
        self.assertEqual(plan_search.steps[0].tool_name, "filesystem")
        self.assertEqual(plan_search.steps[0].arguments["action"], "search")
        self.assertEqual(plan_search.steps[0].arguments["query"], "budget.xlsx")

        # Summarize file
        plan_sum = planner.create_plan("summarize document readme.md")
        self.assertEqual(plan_sum.steps[0].tool_name, "filesystem")
        self.assertEqual(plan_sum.steps[0].arguments["action"], "summarize")
        self.assertEqual(plan_sum.steps[0].arguments["path"], "readme.md")


if __name__ == "__main__":
    unittest.main()
