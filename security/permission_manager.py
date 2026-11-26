"""Permission manager and risk-level confirmation engine for JARVIS."""

from __future__ import annotations
from enum import Enum
from typing import Callable, Optional, Tuple, Dict, Any
from pathlib import Path
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class RiskLevel(str, Enum):
    SAFE = "SAFE"
    LOW_RISK = "LOW_RISK"
    HIGH_RISK = "HIGH_RISK"
    CRITICAL = "CRITICAL"

    @property
    def level_order(self) -> int:
        order = {
            RiskLevel.SAFE: 0,
            RiskLevel.LOW_RISK: 1,
            RiskLevel.HIGH_RISK: 2,
            RiskLevel.CRITICAL: 3,
        }
        return order[self]


ConfirmationCallback = Callable[[str, str, RiskLevel], bool]


class PermissionManager:
    """Evaluates operations against confirmation policies and prompts user when required."""

    def __init__(self, confirmation_callback: Optional[ConfirmationCallback] = None):
        self.settings = get_settings()
        self.audit_logger = get_audit_logger()
        self._confirmation_callback = confirmation_callback or self._default_cli_confirmation

    def set_confirmation_callback(self, callback: ConfirmationCallback) -> None:
        """Sets the interactive confirmation callback (CLI, GUI dialog, or Voice prompt)."""
        self._confirmation_callback = callback

    def evaluate_risk(self, tool_name: str, action: str, target: Optional[str] = None) -> RiskLevel:
        """Determines the risk classification for a requested tool operation."""
        tool = tool_name.lower().strip()
        act = action.lower().strip()
        tgt = (target or "").lower().strip()

        # 1. CRITICAL: Financial, Passwords, System configuration, Account deletion
        critical_keywords = [
            "password", "credit", "card", "bank", "pay", "checkout", "token",
            "secret", "auth", "account_delete", "delete_account", "registry", "format", "reboot", "shutdown"
        ]
        if any(kw in act or kw in tgt for kw in critical_keywords) or ("delete" in act and "account" in act):
            return RiskLevel.CRITICAL

        # 2. HIGH_RISK: Deleting files, modifying existing files, moving files, modifying permissions
        if tool == "filesystem":
            if act in ["delete", "remove", "unlink"]:
                return RiskLevel.HIGH_RISK
            if act in ["move", "copy", "overwrite"]:
                return RiskLevel.HIGH_RISK
            if act == "write" and target:
                try:
                    p = Path(target)
                    if p.exists() and p.is_file():
                        # Modifying or overwriting an existing file requires confirmation
                        return RiskLevel.HIGH_RISK
                except Exception:
                    pass

        if act in ["send_email", "post_message", "commit_transaction", "delete_all"]:
            return RiskLevel.HIGH_RISK

        # 3. LOW_RISK: Opening approved apps, closing approved apps, navigating browser, creating safe new files
        if tool in ["application", "browser", "computer"]:
            return RiskLevel.LOW_RISK
        if tool == "filesystem" and act in ["create", "write"]:
            return RiskLevel.LOW_RISK

        # 4. SAFE: Read-only operations, search, summarize, list, vision inspection, status checks
        if tool in ["web_search", "vision", "system_info", "memory"]:
            return RiskLevel.SAFE
        if tool == "filesystem" and act in ["read", "list", "search", "summarize", "query", "ask", "exists", "stat"]:
            return RiskLevel.SAFE

        return RiskLevel.LOW_RISK

    def check_permission(
        self,
        tool_name: str,
        action: str,
        target: Optional[str] = None,
        auto_confirmed: bool = False
    ) -> Tuple[bool, str, RiskLevel]:
        """
        Validates permission to execute an action.
        Returns: (is_permitted, reason, risk_level)
        """
        risk_level = self.evaluate_risk(tool_name, action, target)
        policy_threshold = RiskLevel(self.settings.confirmation_policy)

        # Privacy Mode: external internet web searches and cloud vision are blocked
        if self.settings.privacy_mode and tool_name.lower() in ["web_search", "vision"]:
            return False, "Privacy Mode is enabled: external internet operations are blocked.", risk_level

        # SAFE is always executed automatically
        if risk_level == RiskLevel.SAFE:
            return True, "Operation is safe and pre-approved", risk_level

        # If operation risk is strictly below policy threshold, execute without prompt
        if risk_level.level_order < policy_threshold.level_order:
            return True, f"Operation risk ({risk_level.value}) is below confirmation policy ({policy_threshold.value})", risk_level

        # If caller flagged already confirmed
        if auto_confirmed:
            return True, "Confirmed by user in prior step", risk_level

        # Action requires user confirmation
        prompt_desc = f"Action: [{tool_name}.{action}] on target: '{target or 'system'}'"
        user_approved = self._confirmation_callback(prompt_desc, target or "", risk_level)

        if user_approved:
            self.audit_logger.log_event(
                event="USER_CONFIRMATION",
                tool=tool_name,
                action=action,
                target=target,
                permission="GRANTED",
                status="APPROVED"
            )
            return True, "User granted confirmation", risk_level
        else:
            self.audit_logger.log_event(
                event="USER_CONFIRMATION",
                tool=tool_name,
                action=action,
                target=target,
                permission="DENIED",
                status="BLOCKED"
            )
            return False, "User rejected confirmation or operation timed out", risk_level

    def _default_cli_confirmation(self, description: str, target: str, risk_level: RiskLevel) -> bool:
        """Default text confirmation fallback for CLI environments."""
        print(f"\n==================================================")
        print(f" SECURITY CONFIRMATION REQUIRED [{risk_level.value}]")
        print(f" ACTION: {description}")
        print(f" TARGET: {target}")
        print(f"==================================================")
        try:
            resp = input("Authorize this action? [y/N]: ").strip().lower()
            return resp in ["y", "yes"]
        except (EOFError, KeyboardInterrupt):
            return False


_permission_manager: Optional[PermissionManager] = None


def get_permission_manager() -> PermissionManager:
    global _permission_manager
    if _permission_manager is None:
        _permission_manager = PermissionManager()
    return _permission_manager
