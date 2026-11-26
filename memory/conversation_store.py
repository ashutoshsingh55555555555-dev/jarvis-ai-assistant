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
        """Saves a conversation session to disk."""
        target_file = self.store_dir / f"{session_id}.json"
        data = {
            "session_id": session_id,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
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
        return [f.stem for f in self.store_dir.glob("*.json")]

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
