"""Conversation persistence store for session archiving and retrieval."""

from __future__ import annotations
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class ConversationStore:
    """Persists and retrieves multi-turn conversation logs in data/conversations/."""

    def __init__(self, store_dir: Optional[str | Path] = None):
        self.settings = get_settings()
        self._audit = get_audit_logger()
        self.store_dir = self.settings.resolve_path(
            store_dir or self.settings.conversation_store_path
        )
        self.store_dir.mkdir(parents=True, exist_ok=True)

    def save_session(self, session_id: str, messages: List[Dict[str, Any]], metadata: Optional[Dict[str, Any]] = None) -> bool:
        """Saves a conversation session to disk with automatic title extraction."""
        target_file = self.store_dir / f"{session_id}.json"
        meta = metadata.copy() if metadata else {}

        # Auto-generate human-friendly title from first user message if not supplied
        if "title" not in meta:
            for m in messages:
                if m.get("role") == "user":
                    clean = m.get("content", "").replace("🎙️", "").strip()
                    if clean:
                        meta["title"] = clean[:38] + ("..." if len(clean) > 38 else "")
                        break
            if "title" not in meta:
                meta["title"] = f"Chat {datetime.now().strftime('%d %b %H:%M')}"

        data = {
            "session_id": session_id,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "metadata": meta,
            "messages": messages
        }
        try:
            with open(target_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            self._audit.error(f"Failed to save conversation session '{session_id}': {e}")
            return False

    def load_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Loads a session by ID."""
        target_file = self.store_dir / f"{session_id}.json"
        if not target_file.exists():
            return None
        try:
            with open(target_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            self._audit.error(f"Failed to read conversation session '{session_id}': {e}")
            return None

    def list_sessions(self) -> List[str]:
        """Lists all stored session IDs."""
        files = sorted(self.store_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        return [f.stem for f in files]

    def list_sessions_detailed(self) -> List[Dict[str, Any]]:
        """Lists stored sessions with titles, timestamps, and message counts."""
        detailed = []
        files = sorted(self.store_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in files:
            try:
                with open(f, "r", encoding="utf-8") as fp:
                    data = json.load(fp)
                    meta = data.get("metadata", {})
                    detailed.append({
                        "session_id": f.stem,
                        "title": meta.get("title", f.stem[:22]),
                        "saved_at": data.get("saved_at", ""),
                        "message_count": len(data.get("messages", []))
                    })
            except Exception:
                detailed.append({
                    "session_id": f.stem,
                    "title": f.stem[:22],
                    "saved_at": "",
                    "message_count": 0
                })
        return detailed

    def export_session_markdown(self, session_id: str) -> Optional[str]:
        """Formats a session into clean Markdown document for user export."""
        data = self.load_session(session_id)
        if not data:
            return None

        meta = data.get("metadata", {})
        title = meta.get("title", f"JARVIS Conversation - {session_id}")
        saved_at = data.get("saved_at", datetime.now().isoformat())

        md_lines = [
            f"# {title}",
            f"*Exported from JARVIS AI on {saved_at}*",
            "",
            "---",
            ""
        ]

        for m in data.get("messages", []):
            role = m.get("role", "user").upper()
            content = m.get("content", "")
            time_str = m.get("timestamp", "")
            if role == "USER":
                md_lines.append(f"### 👤 YOU [{time_str}]")
                md_lines.append(content)
            elif role == "ASSISTANT":
                md_lines.append(f"### ⚡ JARVIS [{time_str}]")
                md_lines.append(content)
            elif role == "SYSTEM":
                md_lines.append(f"> **System Alert:** {content}")
            md_lines.append("")

        return "\n".join(md_lines)

    def delete_session(self, session_id: str) -> bool:
        """Deletes a session file."""
        target_file = self.store_dir / f"{session_id}.json"
        if target_file.exists():
            try:
                target_file.unlink()
                return True
            except Exception as e:
                self._audit.error(f"Failed to delete session file: {e}")
        return False
