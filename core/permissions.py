"""Core permission orchestration and policy verification facade."""

from __future__ import annotations
from typing import Tuple, Optional
from security.permission_manager import get_permission_manager, RiskLevel
from security.audit_logger import get_audit_logger


def check_action_permission(
    tool_name: str,
    action: str,
    target: Optional[str] = None,
    auto_confirmed: bool = False
) -> Tuple[bool, str, RiskLevel]:
    """
    Checks if an action is permitted under the active policy.
    Returns: (is_permitted, reason, risk_level)
    """
    perm_mgr = get_permission_manager()
    return perm_mgr.check_permission(
        tool_name=tool_name,
        action=action,
        target=target,
        auto_confirmed=auto_confirmed
    )
