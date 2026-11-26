"""Desktop application launcher and process manager tool for JARVIS."""

from __future__ import annotations
import os
import subprocess
import shutil
from pathlib import Path
from typing import Dict, Any, List, Optional, Set
import psutil
from tools.base_tool import BaseTool, ToolResult
from security.command_validator import get_command_validator
from config.settings import get_settings


class ApplicationTool(BaseTool):
    """Safely launches, inspects, and closes approved desktop applications on Windows 11."""

    name = "application"
    description = "Manages approved desktop applications (e.g. notepad, calc, chrome, edge, code): launch, check status, or close."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["launch", "is_running", "close", "list_approved"],
                "description": "The application action to perform"
            },
            "app_name": {
                "type": "string",
                "description": "Name or executable of the approved application (e.g. 'notepad.exe', 'calc.exe', 'chrome.exe', 'msedge.exe', 'code.cmd')"
            }
        },
        "required": ["action"]
    }

    # Hardened blocklist: Critical system and environment processes that can NEVER be terminated
    CRITICAL_SYSTEM_PROCESSES: Set[str] = {
        "svchost", "csrss", "explorer", "lsass", "smss", "winlogon", "services",
        "system", "idle", "taskmgr", "dwm", "conhost", "cmd", "powershell", "pwsh",
        "python", "runtimebroker", "spoolsv", "fontdrvhost"
    }

    # Common Windows installation directories for pre-approved standard desktop applications
    KNOWN_WINDOWS_APP_PATHS: Dict[str, List[str]] = {
        "msedge.exe": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "chrome.exe": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "code.cmd": [
            str(Path.home() / r"AppData\Local\Programs\Microsoft VS Code\bin\code.cmd"),
            r"C:\Program Files\Microsoft VS Code\bin\code.cmd",
        ],
        "code.exe": [
            str(Path.home() / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"),
            r"C:\Program Files\Microsoft VS Code\Code.exe",
        ],
        "notepad.exe": [
            r"C:\Windows\System32\notepad.exe",
            r"C:\Windows\notepad.exe",
        ],
        "calc.exe": [
            r"C:\Windows\System32\calc.exe",
        ]
    }

    def __init__(self):
        super().__init__()
        self.settings = get_settings()
        self.validator = get_command_validator()

    def execute(self, **kwargs) -> ToolResult:
        action = kwargs.get("action", "").lower().strip()
        app_name = kwargs.get("app_name", "").strip()

        if action == "list_approved":
            approved = sorted(list(self.settings.get_allowed_apps()))
            return ToolResult(success=True, data=approved, metadata={"count": len(approved)})

        if not app_name:
            return ToolResult(success=False, error="app_name must be specified.")

        # Check against allowlist
        is_allowed, reason = self.validator.is_app_allowed(app_name)
        if not is_allowed:
            return ToolResult(success=False, error=f"Security Restriction: {reason}")

        if action == "is_running":
            running = self._is_process_running(app_name)
            status_text = "currently running" if running else "not running"
            return ToolResult(
                success=True,
                data={"app_name": app_name, "is_running": running, "status": status_text, "message": f"Application '{app_name}' is {status_text}."},
                metadata={"app_name": app_name, "is_running": running}
            )

        elif action == "launch":
            return self._launch_application(app_name)

        elif action in ["close", "terminate", "stop"]:
            return self._close_application(app_name)

        else:
            return ToolResult(success=False, error=f"Unsupported application action: '{action}'")

    def _resolve_executable(self, app_name: str) -> Optional[str]:
        """Resolves full executable path using PATH and standard Windows application folders."""
        # 1. Direct which lookup on PATH
        resolved = shutil.which(app_name)
        if resolved and os.path.exists(resolved):
            return resolved

        # 2. Check canonical name in known paths
        clean_name = app_name.lower().strip()
        base_name = clean_name.split("\\")[-1].split("/")[-1]
        if not base_name.endswith(".exe") and not base_name.endswith(".cmd"):
            base_name_exe = f"{base_name}.exe"
        else:
            base_name_exe = base_name

        candidates = self.KNOWN_WINDOWS_APP_PATHS.get(base_name_exe, []) + self.KNOWN_WINDOWS_APP_PATHS.get(base_name, [])
        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate

        # 3. Direct path existence
        if os.path.exists(app_name):
            return app_name

        return None

    def _is_process_running(self, app_name: str) -> bool:
        """Checks if process matching app_name is currently active."""
        base_name = app_name.lower().replace(".exe", "").replace(".cmd", "")
        # Handle Windows 10/11 calculator process names
        names_to_check = [base_name]
        if base_name in ["calc", "calculator"]:
            names_to_check.extend(["calc", "calculator", "calculatorapp"])
        elif base_name in ["code", "vscode"]:
            names_to_check.extend(["code", "code.exe"])
        elif base_name in ["edge", "msedge"]:
            names_to_check.extend(["msedge"])

        for proc in psutil.process_iter(["name"]):
            try:
                pname = proc.info["name"].lower() if proc.info["name"] else ""
                if any(cand in pname for cand in names_to_check):
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return False

    def _launch_application(self, app_name: str) -> ToolResult:
        """Launches approved application in detached Windows process."""
        resolved_exe = self._resolve_executable(app_name)
        if not resolved_exe:
            return ToolResult(
                success=False,
                error=f"Application '{app_name}' is unavailable or not installed on this system."
            )

        try:
            # On Windows, launch as detached process so it doesn't block assistant
            DETACHED_PROCESS = 0x00000008
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

            proc = subprocess.Popen(
                [resolved_exe],
                creationflags=flags,
                close_fds=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            return ToolResult(
                success=True,
                data=f"Application '{app_name}' launched successfully (PID: {proc.pid}).",
                metadata={"pid": proc.pid, "app": app_name, "executable": resolved_exe}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"Failed to launch application '{app_name}': {e}")

    def _close_application(self, app_name: str) -> ToolResult:
        """Closes running instances of an approved application safely without touching system processes."""
        base_name = app_name.lower().replace(".exe", "").replace(".cmd", "").strip()

        # Strict safety guard: Never terminate critical system processes
        if base_name in self.CRITICAL_SYSTEM_PROCESSES:
            return ToolResult(
                success=False,
                error=f"Security Restriction: Refusing to terminate system-critical process '{base_name}'."
            )

        names_to_match = [base_name]
        if base_name in ["calc", "calculator"]:
            names_to_match.extend(["calc.exe", "calculatorapp.exe", "calculator.exe"])
        elif base_name in ["edge", "msedge"]:
            names_to_match.extend(["msedge.exe"])
        elif base_name in ["code", "vscode"]:
            names_to_match.extend(["code.exe"])
        elif base_name in ["notepad"]:
            names_to_match.extend(["notepad.exe"])
        elif base_name in ["chrome"]:
            names_to_match.extend(["chrome.exe"])

        closed_count = 0
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = proc.info["name"].lower() if proc.info["name"] else ""
                # Avoid terminating self or python processes
                if pname.startswith("python"):
                    continue

                if any(cand == pname or cand in pname for cand in names_to_match):
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except psutil.TimeoutExpired:
                        proc.kill()
                    closed_count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            except Exception:
                pass

        if closed_count > 0:
            return ToolResult(
                success=True,
                data=f"Application '{app_name}' closed successfully ({closed_count} process instance(s) terminated).",
                metadata={"app_name": app_name, "closed": True, "count": closed_count}
            )
        else:
            return ToolResult(
                success=True,
                data=f"Application '{app_name}' was not running.",
                metadata={"app_name": app_name, "closed": False, "count": 0}
            )
