"""Secure sandboxed filesystem tool for JARVIS."""

from __future__ import annotations
import os
import shutil
import time
import fnmatch
from pathlib import Path
from typing import Dict, Any, List, Optional
import send2trash

try:
    import pypdf
except ImportError:
    pypdf = None

from tools.base_tool import BaseTool, ToolResult
from security.path_guard import get_path_guard
from security.audit_logger import get_audit_logger
from security.secret_manager import SecretManager


class FilesystemTool(BaseTool):
    """Provides sandboxed, secure filesystem operations within ALLOWED_DIRECTORIES."""

    name = "filesystem"
    description = "Performs safe sandboxed file operations: read (text/PDF/DOCX), summarize, query, search, list, write, copy, move, and delete."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["read", "summarize", "query", "search", "list", "write", "copy", "move", "delete", "exists"],
                "description": "The filesystem action to execute"
            },
            "path": {
                "type": "string",
                "description": "Target file or directory path"
            },
            "query": {
                "type": "string",
                "description": "Question/topic when action is 'query', or filename/glob pattern when action is 'search'"
            },
            "content": {
                "type": "string",
                "description": "Content to write when action is 'write'"
            },
            "destination": {
                "type": "string",
                "description": "Destination path for copy or move actions"
            }
        },
        "required": ["action", "path"]
    }
    requires_confirmation = False  # Deletion, move, and overwrite are evaluated dynamically by PermissionManager

    # Maximum file size permitted to read into memory/context (2 MB)
    MAX_FILE_SIZE_BYTES: int = 2_000_000

    def __init__(self):
        super().__init__()
        self.path_guard = get_path_guard()
        self._audit = get_audit_logger()

    def execute(self, **kwargs) -> ToolResult:
        action = (kwargs.get("action") or kwargs.get("operation") or kwargs.get("command") or "").lower().strip()
        raw_path = kwargs.get("path", "").strip()
        content = kwargs.get("content", "")
        dest_raw = kwargs.get("destination", "").strip()
        query = kwargs.get("query", "").strip() or kwargs.get("name", "").strip()

        if not raw_path:
            return ToolResult(success=False, error="Target path must be specified.")

        # Default action if omitted by LLM
        if not action:
            action = "write" if content else "list"

        # 1. Validate target path through PathGuard
        try:
            target_path = self.path_guard.validate_path(raw_path, write=(action in ["write", "delete", "move"]))
        except PermissionError as pe:
            return ToolResult(success=False, error=str(pe))
        except Exception as e:
            return ToolResult(success=False, error=f"Invalid path: {e}")

        # 2. Validate destination if copy or move
        dest_path: Optional[Path] = None
        if action in ["copy", "move"]:
            if not dest_raw:
                return ToolResult(success=False, error=f"Destination must be specified for action '{action}'.")
            try:
                dest_path = self.path_guard.validate_path(dest_raw, write=True)
            except PermissionError as pe:
                return ToolResult(success=False, error=f"Destination Sandbox Violation: {pe}")

        # 3. Perform action
        try:
            if action == "exists":
                exists = target_path.exists()
                is_dir = target_path.is_dir() if exists else False
                return ToolResult(success=True, data={"exists": exists, "is_directory": is_dir, "path": str(target_path)})

            elif action == "search":
                return self._search_files(target_path, query)

            elif action == "read":
                return self._read_file(target_path)

            elif action in ["query", "ask"]:
                return self._query_file(target_path, query)

            elif action == "summarize":
                return self._summarize_file(target_path)

            elif action == "write":
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_text(content, encoding="utf-8")
                return ToolResult(success=True, data=f"Successfully wrote {len(content)} characters to {target_path}")

            elif action == "list":
                if not target_path.exists():
                    return ToolResult(success=False, error=f"Directory does not exist: {target_path}")
                if not target_path.is_dir():
                    return ToolResult(success=False, error=f"Path is not a directory: {target_path}")

                entries = []
                for entry in target_path.iterdir():
                    entries.append({
                        "name": entry.name,
                        "is_dir": entry.is_dir(),
                        "size": entry.stat().st_size if entry.is_file() else None
                    })
                return ToolResult(success=True, data=entries, metadata={"count": len(entries), "path": str(target_path)})

            elif action == "copy":
                if not target_path.exists():
                    return ToolResult(success=False, error=f"Source not found: {target_path}")
                if target_path.is_dir():
                    shutil.copytree(target_path, dest_path)
                else:
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target_path, dest_path)
                return ToolResult(success=True, data=f"Copied {target_path} to {dest_path}")

            elif action == "move":
                if not target_path.exists():
                    return ToolResult(success=False, error=f"Source not found: {target_path}")
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target_path), str(dest_path))
                return ToolResult(success=True, data=f"Moved {target_path} to {dest_path}")

            elif action == "delete":
                if not target_path.exists():
                    return ToolResult(success=False, error=f"Path does not exist: {target_path}")

                # Recycle bin vs permanent delete
                if self.path_guard.can_permanent_delete():
                    if target_path.is_dir():
                        shutil.rmtree(target_path)
                    else:
                        target_path.unlink()
                    msg = f"Permanently deleted: {target_path}"
                else:
                    # Safe recycle bin deletion
                    send2trash.send2trash(str(target_path))
                    msg = f"Moved to Recycle Bin safely: {target_path}"

                return ToolResult(success=True, data=msg)

            else:
                return ToolResult(success=False, error=f"Unsupported filesystem action: '{action}'")

        except Exception as e:
            return ToolResult(success=False, error=f"Filesystem operation error: {e}")

    def _read_file(self, target_path: Path) -> ToolResult:
        """Reads text, PDF, or DOCX files safely, enforcing size limits and redacting secrets."""
        if not target_path.exists():
            return ToolResult(success=False, error=f"File not found: {target_path}")
        if target_path.is_dir():
            return ToolResult(success=False, error=f"Path is a directory, not a file: {target_path}")

        file_size = target_path.stat().st_size
        if file_size > self.MAX_FILE_SIZE_BYTES:
            return ToolResult(
                success=False,
                error=f"File too large to read into context ({file_size} bytes, limit is {self.MAX_FILE_SIZE_BYTES} bytes)."
            )

        from core.document_intelligence import get_document_intelligence
        di = get_document_intelligence()
        doc = di.extract_document(target_path)
        if doc.error_message:
            return ToolResult(success=False, error=doc.error_message)

        is_pdf = target_path.suffix.lower() == ".pdf"
        is_docx = target_path.suffix.lower() == ".docx"

        if not doc.sections:
            clean_content = "Empty document or text could not be extracted."
        elif is_pdf:
            pages = [f"--- Page {s.page_num} ---\n{s.text}" for s in doc.sections]
            clean_content = "\n\n".join(pages)
        elif is_docx:
            clean_content = "\n\n".join([f"[{s.heading}]\n{s.text}" for s in doc.sections])
        else:
            clean_content = "\n\n".join([s.text for s in doc.sections])

        clean_content = SecretManager.get_instance().redact(clean_content)
        return ToolResult(
            success=True,
            data=clean_content,
            metadata={
                "size": file_size,
                "path": str(target_path),
                "is_pdf": is_pdf,
                "is_docx": is_docx,
                "total_pages": doc.total_pages
            }
        )

    def _summarize_file(self, target_path: Path) -> ToolResult:
        """Summarizes text, PDF, or DOCX document contents without modifying the source file."""
        if not target_path.exists():
            return ToolResult(success=False, error=f"File not found: {target_path}")
        if target_path.is_dir():
            return ToolResult(success=False, error=f"Path is a directory, not a file: {target_path}")

        from core.document_intelligence import get_document_intelligence
        di = get_document_intelligence()
        doc = di.extract_document(target_path)
        if doc.error_message:
            return ToolResult(success=False, error=doc.error_message)

        is_pdf = target_path.suffix.lower() == ".pdf"
        summary = di.summarize_document(doc)
        return ToolResult(
            success=True,
            data=summary,
            metadata={
                "path": str(target_path),
                "size": doc.file_size,
                "total_pages": doc.total_pages,
                "is_pdf": is_pdf,
                "file_type": doc.file_type
            }
        )

    def _query_file(self, target_path: Path, query: str) -> ToolResult:
        """Answers questions grounded strictly in document contents with page citations."""
        if not target_path.exists():
            return ToolResult(success=False, error=f"File not found: {target_path}")
        if target_path.is_dir():
            return ToolResult(success=False, error=f"Path is a directory, not a file: {target_path}")

        from core.document_intelligence import get_document_intelligence
        di = get_document_intelligence()
        doc = di.extract_document(target_path)
        if doc.error_message:
            return ToolResult(success=False, error=doc.error_message)

        answer = di.answer_query(doc, query)
        is_pdf = target_path.suffix.lower() == ".pdf"
        return ToolResult(
            success=True,
            data=answer,
            metadata={
                "path": str(target_path),
                "query": query,
                "total_pages": doc.total_pages,
                "file_type": doc.file_type,
                "is_pdf": is_pdf
            }
        )

    def _search_files(self, search_root: Path, query: str) -> ToolResult:
        """Searches recursively for files by name or pattern inside user-approved sandbox boundaries."""
        if not search_root.exists():
            return ToolResult(success=False, error=f"Search root does not exist: {search_root}")
        if not search_root.is_dir():
            search_root = search_root.parent

        if not query:
            query = "*"

        start_time = time.time()
        timeout_sec = 5.0
        max_results = 50
        matches: List[Dict[str, Any]] = []

        is_glob = any(ch in query for ch in ["*", "?", "["])
        q_lower = query.lower().strip()

        for root, dirs, files in os.walk(str(search_root)):
            # Enforce execution timeout
            if time.time() - start_time > timeout_sec:
                break

            # Prevent traversing into hidden, build, or sandbox-blocked folders
            dirs[:] = [
                d for d in dirs
                if not d.startswith(".")
                and d not in ["node_modules", "__pycache__", "venv", ".git", "AppData"]
                and self.path_guard.is_safe_path(os.path.join(root, d), write=False)[0]
            ]

            for f in files:
                if len(matches) >= max_results:
                    break

                f_lower = f.lower()
                matched = fnmatch.fnmatch(f_lower, q_lower) if is_glob else (q_lower in f_lower)
                if matched:
                    full_path = Path(root) / f
                    # Validate sandbox safety
                    is_safe, _ = self.path_guard.is_safe_path(full_path, write=False)
                    if is_safe:
                        try:
                            sz = full_path.stat().st_size
                        except Exception:
                            sz = 0
                        matches.append({
                            "name": f,
                            "path": str(full_path),
                            "size": sz
                        })

        return ToolResult(
            success=True,
            data=matches,
            metadata={"count": len(matches), "query": query, "root": str(search_root)}
        )
