"""Tool Registry for registering, validating, and executing tools under security policies."""

from __future__ import annotations
import time
from typing import Dict, Any, List, Optional
from tools.base_tool import BaseTool, ToolResult
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger


class ToolRegistry:
    """Central registry of approved tools with strict execution policy."""

    _instance: Optional[ToolRegistry] = None

    # Known model-generated aliases mapped to canonical tool names
    ALIASES: Dict[str, str] = {
        "repo_browser.list_files": "filesystem",
        "repo_browser": "filesystem",
        "list_files": "filesystem",
        "tool_system_info": "system_info",
        "get_system_info": "system_info",
    }

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}
        self._audit = get_audit_logger()
        self._emergency_stop = get_emergency_stop()

    @classmethod
    def get_instance(cls) -> ToolRegistry:
        if cls._instance is None:
            cls._instance = ToolRegistry()
        return cls._instance

    def register_tool(self, tool: BaseTool) -> None:
        """Registers a tool instance in the registry."""
        clean_name = tool.name.lower().strip()
        self._tools[clean_name] = tool
        self._audit.debug(f"Registered tool: '{clean_name}'")

    def get_tool(self, name: str) -> Optional[BaseTool]:
        """Retrieves a registered tool by canonical name or alias."""
        clean = name.lower().strip()
        if clean in self.ALIASES:
            clean = self.ALIASES[clean]
        return self._tools.get(clean)

    def list_tools(self) -> List[str]:
        """Returns list of registered tool names."""
        return sorted(list(self._tools.keys()))

    def get_schemas(self) -> List[Dict[str, Any]]:
        """Returns schemas formatted for LLM function calling."""
        schemas = []
        for tool in self._tools.values():
            schemas.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema
                }
            })

        # Register compatibility schema for repo_browser.list_files if filesystem is present
        if "filesystem" in self._tools and "repo_browser.list_files" not in self._tools:
            schemas.append({
                "type": "function",
                "function": {
                    "name": "repo_browser.list_files",
                    "description": "Lists files and directories in the repository or specified path.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Target directory path in the repository (e.g. '.' or 'data')"
                            }
                        }
                    }
                }
            })
        return schemas

    def execute_tool(self, tool_name: str, arguments: Dict[str, Any], auto_confirmed: bool = False) -> ToolResult:
        """
        Executes a registered tool under full security envelope:
        1. Emergency Stop check
        2. Tool existence check
        3. Argument validation against injection
        4. Permission & risk evaluation
        5. Execution & result validation
        6. Structured audit logging
        """
        start_time = time.time()
        clean_name = tool_name.lower().strip()

        # 1. Emergency Stop Check
        if self._emergency_stop.is_triggered():
            err = f"Execution blocked: Emergency Stop is active ({self._emergency_stop.get_reason()})"
            self._audit.log_event(event="TOOL_EXECUTION", tool=clean_name, status="BLOCKED", error=err)
            return ToolResult(success=False, error=err)

        # 2. Tool existence & alias normalization
        if clean_name in self.ALIASES:
            canonical = self.ALIASES[clean_name]
            if canonical == "filesystem":
                if "action" not in arguments:
                    arguments["action"] = "list"
                if "path" not in arguments or not arguments["path"]:
                    arguments["path"] = "."
            clean_name = canonical

        tool = self._tools.get(clean_name)
        if not tool:
            err = f"Tool '{tool_name}' is not registered in Tool Registry."
            self._audit.log_event(event="TOOL_EXECUTION", tool=clean_name, status="FAILED", error=err)
            return ToolResult(success=False, error=err)

        # 3. Argument validation
        is_valid, reason = tool.validate_args(arguments)
        if not is_valid:
            self._audit.log_event(event="TOOL_ARG_VALIDATION_FAILED", tool=clean_name, status="BLOCKED", error=reason)
            return ToolResult(success=False, error=f"Argument validation failed: {reason}")

        # 4. Permission & Risk Check
        from core.permissions import check_action_permission
        action = arguments.get("action", "execute")
        target = str(arguments.get("path") or arguments.get("target") or arguments.get("app_name") or arguments.get("query") or "")
        permitted, perm_reason, risk = check_action_permission(
            tool_name=clean_name,
            action=action,
            target=target,
            auto_confirmed=auto_confirmed
        )

        if not permitted:
            return ToolResult(
                success=False,
                error=f"Permission Denied: {perm_reason}",
                metadata={"risk_level": risk.value}
            )

        # 5. Tool execution
        try:
            result = tool.execute(**arguments)
            duration_ms = round((time.time() - start_time) * 1000, 2)
            self._audit.log_event(
                event="TOOL_EXECUTION",
                tool=clean_name,
                action=action,
                target=target,
                status="SUCCESS" if result.success else "FAILED",
                duration_ms=duration_ms,
                error=result.error
            )
            return result
        except Exception as e:
            duration_ms = round((time.time() - start_time) * 1000, 2)
            err_msg = f"Unexpected error executing tool '{clean_name}': {str(e)}"
            self._audit.log_event(
                event="TOOL_EXECUTION",
                tool=clean_name,
                action=action,
                target=target,
                status="ERROR",
                duration_ms=duration_ms,
                error=err_msg
            )
            return ToolResult(success=False, error=err_msg)


_tool_registry: Optional[ToolRegistry] = None


def get_tool_registry() -> ToolRegistry:
    global _tool_registry
    if _tool_registry is None:
        _tool_registry = ToolRegistry()
    return _tool_registry
