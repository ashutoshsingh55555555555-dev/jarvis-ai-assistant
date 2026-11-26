"""Filesystem security sandbox and path validation guard for JARVIS."""

from __future__ import annotations
import os
from pathlib import Path
from typing import List, Tuple
from config.settings import get_settings


class PathGuard:
    """Enforces strict path sandboxing to protect the host operating system."""

    # Disallowed system and sensitive directories
    BLOCKED_WINDOWS_DIRS = [
        r"C:\Windows",
        r"C:\Program Files",
        r"C:\Program Files (x86)",
        r"C:\ProgramData",
        r"C:\Recovery",
        r"C:\System Volume Information",
        r"C:\$Recycle.Bin",
    ]

    # Sensitive filenames and folders
    BLOCKED_PATTERNS = [
        ".ssh",
        ".aws",
        ".azure",
        ".gnupg",
        "id_rsa",
        "id_ed25519",
        "credentials",
        ".env",
        "SAM",
        "SYSTEM",
        "NTUSER.DAT",
        "webcache",
        "Cookies",
        "Login Data"
    ]

    def __init__(self):
        self.settings = get_settings()

    def _get_canonical(self, raw_path: str | Path) -> Path:
        """Resolves canonical path, expanding user and handling symlinks."""
        path = Path(raw_path).expanduser()
        try:
            return path.resolve(strict=False)
        except Exception:
            return path.absolute()

    def is_blocked_system_path(self, canonical_path: Path) -> Tuple[bool, str]:
        """Checks if a canonical path resides within sensitive system folders."""
        str_path = str(canonical_path).lower()

        # Check system directory roots
        for blocked_dir in self.BLOCKED_WINDOWS_DIRS:
            blocked_canon = str(Path(blocked_dir).resolve()).lower()
            if str_path == blocked_canon or str_path.startswith(blocked_canon + os.sep):
                return True, f"Access to system directory is strictly prohibited: {blocked_dir}"

        # Check sensitive patterns in path parts
        for part in canonical_path.parts:
            part_lower = part.lower()
            for pattern in self.BLOCKED_PATTERNS:
                if pattern.lower() == part_lower or (pattern.lower() in part_lower and pattern.startswith(".")):
                    return True, f"Access to sensitive file or pattern is prohibited: {pattern}"

        return False, ""

    def is_within_allowed_dirs(self, canonical_path: Path) -> Tuple[bool, str]:
        """Verifies that the path is contained within one of the ALLOWED_DIRECTORIES."""
        allowed_dirs = self.settings.get_allowed_directories()
        
        # If no allowed directories are explicitly set, restrict strictly to project data directory
        if not allowed_dirs:
            safe_data = (self.settings.project_root / "data").resolve()
            allowed_dirs = [safe_data]

        str_path = str(canonical_path).lower()

        for allowed in allowed_dirs:
            allowed_str = str(allowed.resolve()).lower()
            if str_path == allowed_str or str_path.startswith(allowed_str + os.sep):
                return True, "Path is within allowed sandbox directory"

        allowed_list_str = ", ".join(str(d) for d in allowed_dirs)
        return False, f"Path '{canonical_path}' is outside permitted directories: [{allowed_list_str}]"

    def validate_path(self, raw_path: str | Path, write: bool = False) -> Path:
        """Validates that a path is safe for read/write access. Raises PermissionError if not."""
        canonical = self._get_canonical(raw_path)

        # 1. System directory check
        is_sys_blocked, reason = self.is_blocked_system_path(canonical)
        if is_sys_blocked:
            raise PermissionError(f"Security Sandbox Violation: {reason}")

        # 2. Allowed directories sandbox check
        is_allowed, reason = self.is_within_allowed_dirs(canonical)
        if not is_allowed:
            raise PermissionError(f"Security Sandbox Violation: {reason}")

        # 3. Path traversal check (verify no '..' remnants after canonicalization)
        if ".." in canonical.parts:
            raise PermissionError("Path traversal pattern detected.")

        return canonical

    def is_safe_path(self, raw_path: str | Path, write: bool = False) -> Tuple[bool, str]:
        """Non-raising safety check for pre-validation."""
        try:
            self.validate_path(raw_path, write=write)
            return True, "Path is safe"
        except PermissionError as e:
            return False, str(e)
        except Exception as e:
            return False, f"Invalid path specification: {e}"

    def can_permanent_delete(self) -> bool:
        """Returns whether permanent deletion is permitted in configuration."""
        return self.settings.allow_permanent_delete


_path_guard: PathGuard | None = None


def get_path_guard() -> PathGuard:
    global _path_guard
    if _path_guard is None:
        _path_guard = PathGuard()
    return _path_guard
