"""Session execution context and conversation memory state for JARVIS."""

from __future__ import annotations
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str  # "system", "user", "assistant", "tool"
    content: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    tool_call_id: Optional[str] = None
    tool_name: Optional[str] = None


class ExecutionContext:
    """Maintains active session state, current plan status, and message history."""

    def __init__(self, session_id: Optional[str] = None, user_name: str = "Sir", max_history: Optional[int] = None):
        self.session_id: str = session_id or str(uuid.uuid4())
        self.user_name: str = user_name
        self.active_task: Optional[str] = None
        self.turn_count: int = 0
        self.metadata: Dict[str, Any] = {}
        self.messages: List[ChatMessage] = []
        self.active_document_path: Optional[str] = None
        self.active_document_name: Optional[str] = None

        # Bounded conversation history limit
        if max_history is not None:
            self.max_history = max_history
        else:
            try:
                from config.settings import get_settings
                self.max_history = get_settings().max_conversation_history
            except Exception:
                self.max_history = 30

    def add_message(self, role: str, content: str, tool_name: Optional[str] = None, tool_call_id: Optional[str] = None) -> ChatMessage:
        # Prevent duplicate consecutive user messages in conversation history
        clean_content = content.strip()
        if role == "user" and self.messages and self.messages[-1].role == "user":
            if self.messages[-1].content.strip().lower() == clean_content.lower():
                return self.messages[-1]

        msg = ChatMessage(
            role=role,
            content=content,
            tool_name=tool_name,
            tool_call_id=tool_call_id
        )
        self.messages.append(msg)
        if role == "user":
            self.turn_count += 1

        # Maintain bounded capacity to prevent unbounded memory growth
        if len(self.messages) > self.max_history:
            self.messages = self.messages[-self.max_history:]

        return msg

    def add_user_message(self, content: str) -> ChatMessage:
        return self.add_message(role="user", content=content)

    def add_assistant_message(self, content: str) -> ChatMessage:
        return self.add_message(role="assistant", content=content)

    def add_tool_message(self, tool_name: str, content: str, tool_call_id: Optional[str] = None) -> ChatMessage:
        return self.add_message(role="tool", content=content, tool_name=tool_name, tool_call_id=tool_call_id)

    def get_last_assistant_message(self) -> Optional[ChatMessage]:
        """Returns the most recent assistant response in the active session."""
        for m in reversed(self.messages):
            if m.role == "assistant":
                return m
        return None

    def get_last_user_message(self) -> Optional[ChatMessage]:
        """Returns the most recent user prompt in the active session."""
        for m in reversed(self.messages):
            if m.role == "user":
                return m
        return None

    def get_history(self, limit: Optional[int] = None) -> List[Dict[str, str]]:
        """Returns message history suitable for LLM formatting."""
        selected = self.messages if limit is None else self.messages[-limit:]
        return [{"role": m.role, "content": m.content} for m in selected]

    def set_active_document(self, path: str, name: Optional[str] = None) -> None:
        """Sets the currently active/selected document for follow-up questions."""
        self.active_document_path = str(path)
        self.active_document_name = name or Path(path).name

    def get_active_document(self) -> Optional[str]:
        """Returns the path of the currently active document, if any."""
        return self.active_document_path

    def clear(self) -> None:
        """Clears all conversation messages and active state."""
        self.messages.clear()
        self.active_task = None
        self.turn_count = 0
        self.active_document_path = None
        self.active_document_name = None
