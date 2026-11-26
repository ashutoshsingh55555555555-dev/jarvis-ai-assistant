"""BaseTool abstraction and schema definition for JARVIS tool ecosystem."""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Dict, Any, Tuple, Optional
from pydantic import BaseModel, Field
from security.command_validator import get_command_validator
from security.audit_logger import get_audit_logger


class ToolResult(BaseModel):
    success: bool
    data: Any = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class BaseTool(ABC):
    """Abstract base class that all JARVIS tools must inherit from."""

    name: str = ""
    description: str = ""
    input_schema: Dict[str, Any] = {}
    requires_confirmation: bool = False

    def __init__(self):
        self._command_validator = get_command_validator()
        self._audit = get_audit_logger()

    def validate_args(self, args: Dict[str, Any]) -> Tuple[bool, str]:
        """Validates arguments against command validator and basic types."""
        # 1. Shell and command injection check
        is_safe, reason = self._command_validator.validate_tool_call(self.name, args)
        if not is_safe:
            return False, reason
        return True, "Arguments validated"

    @abstractmethod
    def execute(self, **kwargs) -> ToolResult:
        """Executes the specific tool logic. Must return ToolResult."""
        pass
