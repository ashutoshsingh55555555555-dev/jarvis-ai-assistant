"""Unit tests for JARVIS Permission Manager and Risk Levels."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from security.permission_manager import PermissionManager, RiskLevel


class TestPermissionManager(unittest.TestCase):

    def setUp(self):
        self.perm = PermissionManager()

    def test_risk_evaluation_safe(self):
        # Web search, reading files, system status should be SAFE
        self.assertEqual(self.perm.evaluate_risk("web_search", "search"), RiskLevel.SAFE)
        self.assertEqual(self.perm.evaluate_risk("filesystem", "read", "notes.txt"), RiskLevel.SAFE)
        self.assertEqual(self.perm.evaluate_risk("system_info", "get_status"), RiskLevel.SAFE)

    def test_risk_evaluation_low_risk(self):
        # Opening apps, writing files, browser navigation
        self.assertEqual(self.perm.evaluate_risk("application", "launch", "calc.exe"), RiskLevel.LOW_RISK)
        self.assertEqual(self.perm.evaluate_risk("filesystem", "write", "output.txt"), RiskLevel.LOW_RISK)
        self.assertEqual(self.perm.evaluate_risk("browser", "navigate", "https://google.com"), RiskLevel.LOW_RISK)

    def test_risk_evaluation_high_risk(self):
        # Deleting files, modifying permissions
        self.assertEqual(self.perm.evaluate_risk("filesystem", "delete", "test.txt"), RiskLevel.HIGH_RISK)
        self.assertEqual(self.perm.evaluate_risk("filesystem", "remove", "data.json"), RiskLevel.HIGH_RISK)

    def test_risk_evaluation_critical(self):
        # Financial, password, credentials, account deletion
        self.assertEqual(self.perm.evaluate_risk("browser", "submit_payment", "$100 checkout"), RiskLevel.CRITICAL)
        self.assertEqual(self.perm.evaluate_risk("system", "change_password"), RiskLevel.CRITICAL)
        self.assertEqual(self.perm.evaluate_risk("browser", "delete_account"), RiskLevel.CRITICAL)

    def test_auto_approval_for_safe_action(self):
        permitted, reason, risk = self.perm.check_permission("web_search", "search", "Python docs")
        self.assertTrue(permitted)
        self.assertEqual(risk, RiskLevel.SAFE)

    def test_confirmation_callback_accepted(self):
        # Mock confirmation callback that returns True
        mock_perm = PermissionManager(confirmation_callback=lambda desc, tgt, lvl: True)
        permitted, reason, risk = mock_perm.check_permission("filesystem", "delete", "test.txt")
        self.assertTrue(permitted)
        self.assertEqual(risk, RiskLevel.HIGH_RISK)
        self.assertIn("User granted", reason)

    def test_confirmation_callback_denied(self):
        # Mock confirmation callback that returns False
        mock_perm = PermissionManager(confirmation_callback=lambda desc, tgt, lvl: False)
        permitted, reason, risk = mock_perm.check_permission("filesystem", "delete", "test.txt")
        self.assertFalse(permitted)
        self.assertEqual(risk, RiskLevel.HIGH_RISK)
        self.assertIn("rejected", reason)


if __name__ == "__main__":
    unittest.main()
