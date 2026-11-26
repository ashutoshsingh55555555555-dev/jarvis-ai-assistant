"""Short-term memory manager for active session context and windowing."""

from __future__ import annotations
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone


class MemoryTurn(BaseModel):
    role: str
    content: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ShortTermMemory:
    """Maintains active working memory window with capacity constraints."""

    def __init__(self, max_turns: int = 20):
        self.max_turns = max_turns
        self.turns: List[MemoryTurn] = []

    def add_turn(self, role: str, content: str, metadata: Optional[Dict[str, Any]] = None) -> MemoryTurn:
        turn = MemoryTurn(role=role, content=content, metadata=metadata or {})
        self.turns.append(turn)
        if len(self.turns) > self.max_turns:
            self.turns.pop(0)
        return turn

    def get_messages(self, limit: Optional[int] = None) -> List[Dict[str, str]]:
        """Returns message list formatted for LLM consumption."""
        selected = self.turns if limit is None else self.turns[-limit:]
        return [{"role": t.role, "content": t.content} for t in selected]

    def clear(self) -> None:
        self.turns.clear()

    def count(self) -> int:
        return len(self.turns)
