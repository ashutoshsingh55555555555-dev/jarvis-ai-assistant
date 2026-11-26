"""Command validation and shell injection defense engine for JARVIS."""

from __future__ import annotations
import re
from typing import Tuple, Dict, Any
from config.settings import get_settings


class CommandValidator:
    """Enforces strict defenses against shell injection, code execution, and unauthorized system commands."""

    # Disallowed dangerous process names / shell invocations
    DANGEROUS_SHELL_COMMANDS = [
        "powershell", "pwsh", "cmd", "cmd.exe", "bash", "sh", "zsh", "wscript", "cscript",
        "mshta", "certutil", "bitsadmin", "vssadmin", "reg", "regedit", "format",
        "rmdir /s", "del /f", "del /s", "drop database", "sudo", "eval", "exec"
    ]

    # Injection characters and control operators
    SHELL_INJECTION_TOKENS = [";", "&&", "||", "|", "`", "$(", "${", "\n", "\r"]

    def __init__(self):
        self.settings = get_settings()

    def validate_tool_call(self, tool_name: str, arguments: Dict[str, Any]) -> Tuple[bool, str]:
        """Validates tool arguments against injection attempts and unauthorized raw execution."""
        # 1. Block any direct raw shell execution attempts
        raw_shell_tools = ["shell", "powershell", "pwsh", "cmd", "cmd.exe", "bash", "sh", "terminal", "eval", "exec", "system"]
        if tool_name.lower() in raw_shell_tools:
            if not self.settings.enable_arbitrary_shell:
                return False, "Arbitrary shell command execution is strictly disabled in JARVIS security policy."

        # 2. Inspect all string arguments for shell injection markers
        for key, val in arguments.items():
            if isinstance(val, str):
                is_safe, reason = self.inspect_argument_string(key, val)
                if not is_safe:
                    return False, reason

        return True, "Tool call validated as safe"

    def inspect_argument_string(self, arg_name: str, val: str) -> Tuple[bool, str]:
        """Inspects an argument string for dangerous tokens and shell injections."""
        val_lower = val.lower().strip()

        # If it's an application name or path, ensure no command chaining
        if arg_name in ["app_name", "application", "executable", "path", "command"]:
            for token in self.SHELL_INJECTION_TOKENS:
                if token in val:
                    return False, f"Dangerous command injection token detected in argument '{arg_name}': {repr(token)}"

            for dangerous_cmd in self.DANGEROUS_SHELL_COMMANDS:
                # Check for word boundary execution
                pattern = rf"(^|\s|/|\\){re.escape(dangerous_cmd)}(\s|\.exe|$)"
                if re.search(pattern, val_lower):
                    return False, f"Disallowed executable or shell command detected: '{dangerous_cmd}'"

        return True, "Argument is clean"

    def is_app_allowed(self, app_name: str) -> Tuple[bool, str]:
        """Verifies if an application is in the configured ALLOWED_APPS list."""
        clean_app = app_name.lower().strip()
        # Strip path if provided and take base executable name
        base_name = clean_app.split("\\")[-1].split("/")[-1]

        allowed_apps = self.settings.get_allowed_apps()
        if base_name in allowed_apps or clean_app in allowed_apps:
            return True, f"Application '{base_name}' is in allowed applications list"

        return False, f"Application '{base_name}' is not in ALLOWED_APPS: {sorted(list(allowed_apps))}"


_command_validator: CommandValidator | None = None


def get_command_validator() -> CommandValidator:
    global _command_validator
    if _command_validator is None:
        _command_validator = CommandValidator()
    return _command_validator
