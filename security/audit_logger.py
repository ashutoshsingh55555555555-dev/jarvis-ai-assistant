"""Structured audit logging and security event tracking for JARVIS."""

from __future__ import annotations
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from config.settings import get_settings
from security.secret_manager import redact_text


class AuditLogger:
    """Manages secure, structured JSON audit logging for all actions and tool executions."""

    _instance: Optional[AuditLogger] = None

    def __init__(self):
        self.settings = get_settings()
        self.log_file = self.settings.resolve_path(self.settings.audit_log_path)
        self.app_log_file = self.settings.resolve_path(self.settings.app_log_path)
        self._ensure_log_dirs()
        self._setup_standard_logger()

    @classmethod
    def get_instance(cls) -> AuditLogger:
        if cls._instance is None:
            cls._instance = AuditLogger()
        return cls._instance

    def _ensure_log_dirs(self) -> None:
        """Ensures log parent directories exist."""
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.app_log_file.parent.mkdir(parents=True, exist_ok=True)

    def _setup_standard_logger(self) -> None:
        """Sets up application logger."""
        self.logger = logging.getLogger("jarvis")
        level_map = {
            "DEBUG": logging.DEBUG,
            "INFO": logging.INFO,
            "WARNING": logging.WARNING,
            "ERROR": logging.ERROR,
            "CRITICAL": logging.CRITICAL,
        }
        level = level_map.get(self.settings.log_level.upper(), logging.INFO)
        self.logger.setLevel(level)

        # Avoid duplicate handlers on reload
        if not self.logger.handlers:
            formatter = logging.Formatter(
                "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S"
            )

            # File handler
            fh = logging.FileHandler(str(self.app_log_file), encoding="utf-8")
            fh.setLevel(level)
            fh.setFormatter(formatter)
            self.logger.addHandler(fh)

            # Console handler
            ch = logging.StreamHandler()
            ch.setLevel(level)
            ch.setFormatter(formatter)
            self.logger.addHandler(ch)

    def log_event(
        self,
        event: str,
        user_request: Optional[str] = None,
        tool: Optional[str] = None,
        action: Optional[str] = None,
        target: Optional[str] = None,
        permission: Optional[str] = None,
        status: str = "SUCCESS",
        duration_ms: Optional[float] = None,
        error: Optional[str] = None,
        extra_data: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Records an immutable audit event entry to the audit log."""
        timestamp = datetime.now(timezone.utc).isoformat()
        
        # Redact any accidental secrets
        clean_request = redact_text(user_request) if user_request else None
        clean_target = redact_text(target) if target else None
        clean_error = redact_text(error) if error else None

        entry = {
            "timestamp": timestamp,
            "event": event,
            "user_request": clean_request,
            "tool": tool,
            "action": action,
            "target": clean_target,
            "permission": permission,
            "status": status,
            "duration_ms": duration_ms,
            "error": clean_error,
            "metadata": extra_data or {}
        }

        # Write to JSONL audit file
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            self.logger.error(f"Failed to write audit log entry: {e}")

        # Also emit standard log
        msg = f"EVENT: {event} | TOOL: {tool} | ACTION: {action} | STATUS: {status}"
        if clean_error:
            msg += f" | ERROR: {clean_error}"
        if status == "ERROR":
            self.logger.error(msg)
        elif status == "BLOCKED":
            self.logger.warning(msg)
        else:
            self.logger.info(msg)

        return entry

    def info(self, msg: str) -> None:
        self.logger.info(redact_text(msg))

    def warning(self, msg: str) -> None:
        self.logger.warning(redact_text(msg))

    def error(self, msg: str) -> None:
        self.logger.error(redact_text(msg))

    def debug(self, msg: str) -> None:
        self.logger.debug(redact_text(msg))


def get_audit_logger() -> AuditLogger:
    return AuditLogger.get_instance()
