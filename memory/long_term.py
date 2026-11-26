"""Long-term memory store for persistent user facts and preferences."""

from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class LongTermMemory:
    """Manages persistent facts, settings, and user preferences with strict secret filtering."""

    # Sensitive patterns strictly blocked from memory persistence
    SENSITIVE_PATTERNS = [
        r"password", r"passwd", r"passcode", r"\bpin\b", r"credentials?",
        r"api[_-]?key", r"secret", r"token", r"bearer", r"auth[_-]?key",
        r"bank", r"credit[_-]?card", r"debit[_-]?card", r"cvv", r"cvc",
        r"routing[_-]?number", r"account[_-]?number",
        r"\bssn\b", r"social[_-]?security", r"aadhaar", r"pan[_-]?card",
        r"private[_-]?key",
        # Common key patterns (Groq, OpenAI, GitHub, JWT tokens)
        r"gsk_[a-zA-Z0-9]{15,}",
        r"sk-[a-zA-Z0-9]{15,}",
        r"gh[pous]_[a-zA-Z0-9]{15,}",
        r"ey[a-zA-Z0-9_-]{10,}\.ey[a-zA-Z0-9_-]{10,}"
    ]

    def __init__(self, storage_path: Optional[str | Path] = None):
        self.settings = get_settings()
        self._audit = get_audit_logger()
        self.storage_file = self.settings.resolve_path(
            storage_path or self.settings.long_term_memory_path
        )
        self._ensure_storage_dir()
        self._memories: Dict[str, Dict[str, Any]] = self._load()

    def _ensure_storage_dir(self) -> None:
        try:
            self.storage_file.parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self._audit.error(f"Failed to create memory directory: {e}")

    def _load(self) -> Dict[str, Dict[str, Any]]:
        """Loads persistent facts safely, handling missing or corrupted files without crashing."""
        if not self.storage_file.exists():
            return {}

        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return {}
                data = json.loads(content)
                if isinstance(data, dict):
                    return data
                else:
                    self._audit.warning("Memory file contained non-dict structure; resetting to empty.")
                    return {}
        except json.JSONDecodeError as jde:
            self._audit.error(f"Corrupted long-term memory file detected: {jde}. Creating safety backup.")
            try:
                backup_path = self.storage_file.with_suffix(".json.corrupted")
                import shutil
                shutil.copyfile(self.storage_file, backup_path)
            except Exception:
                pass
            return {}
        except Exception as e:
            self._audit.error(f"Inaccessible or unreadable memory file ({type(e).__name__}): {e}")
            return {}

    def _save(self) -> bool:
        """Persists memories to disk safely."""
        try:
            self.storage_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.storage_file, "w", encoding="utf-8") as f:
                json.dump(self._memories, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            self._audit.error(f"Failed to persist long-term memory: {e}")
            return False

    def is_sensitive(self, text: str) -> bool:
        """Inspects text for sensitive credentials, secrets, or financial/personal identifiers."""
        if not text:
            return False
        lower = text.lower()
        for pat in self.SENSITIVE_PATTERNS:
            if re.search(pat, lower, re.IGNORECASE):
                return True
        return False

    def store_fact(self, key: str, value: str, category: str = "preference") -> bool:
        """Stores a fact if memory is enabled and data is non-sensitive."""
        if not self.settings.memory_enabled:
            return False

        if self.is_sensitive(key) or self.is_sensitive(value):
            self._audit.warning(f"Rejected memory storage attempt containing sensitive data in '{key}'.")
            return False

        # Capacity check to prevent unbounded memory growth
        max_facts = getattr(self.settings, "max_memory_facts", 100)
        if len(self._memories) >= max_facts and key not in self._memories:
            self._audit.warning(f"Memory store capacity limit reached ({max_facts} facts).")
            return False

        self._memories[key] = {
            "value": value.strip(),
            "category": category.strip(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        self._save()
        self._audit.info(f"Stored user fact: '{key}' under category '{category}'.")
        return True

    def get_fact(self, key: str) -> Optional[str]:
        if not self.settings.memory_enabled:
            return None
        item = self._memories.get(key)
        return item["value"] if item else None

    def list_all(self) -> Dict[str, Any]:
        """Returns all stored facts for user review."""
        if not self.settings.memory_enabled:
            return {}
        return dict(self._memories)

    def delete_fact(self, key: str) -> bool:
        """Deletes a specific fact by exact key."""
        if key in self._memories:
            del self._memories[key]
            self._save()
            self._audit.info(f"Deleted user memory: '{key}'")
            return True
        return False

    def forget_fact_by_query(self, query: str) -> Optional[str]:
        """Finds and forgets a fact matching a user key or value description."""
        if not self.settings.memory_enabled or not query:
            return None

        clean_q = query.strip().lower()

        # 1. Direct key match
        if clean_q in self._memories:
            self.delete_fact(clean_q)
            return clean_q

        # 2. Key or value contains query
        for k, v in list(self._memories.items()):
            val_lower = str(v.get("value", "")).lower()
            if clean_q in k.lower() or clean_q in val_lower:
                self.delete_fact(k)
                return k

        return None

    def clear_all(self) -> bool:
        """Clears all long-term memory."""
        self._memories.clear()
        self._save()
        self._audit.info("All long-term memory cleared.")
        return True


_long_term_memory: Optional[LongTermMemory] = None


def get_long_term_memory() -> LongTermMemory:
    global _long_term_memory
    if _long_term_memory is None:
        _long_term_memory = LongTermMemory()
    return _long_term_memory
