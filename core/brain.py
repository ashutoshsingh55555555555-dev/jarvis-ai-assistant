"""AI Brain coordinating intent classification, conversation reasoning, and planning for JARVIS."""

from __future__ import annotations
import re
from enum import Enum
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable
from config.settings import get_settings
from config.model_config import ModelRole
from core.context import ExecutionContext
from core.router import get_model_router
from core.safety import get_safety_defense
from models.base_model import LLMResponse, ToolCall
from security.audit_logger import get_audit_logger


class UserIntent(str, Enum):
    CHAT = "CHAT"
    QUESTION = "QUESTION"
    TASK = "TASK"
    AUTOMATION = "AUTOMATION"
    DANGEROUS_ACTION = "DANGEROUS_ACTION"


class Brain:
    """The central reasoning engine for JARVIS."""

    def __init__(self, context: Optional[ExecutionContext] = None):
        self.settings = get_settings()
        self.router = get_model_router()
        self.safety = get_safety_defense()
        self.audit_logger = get_audit_logger()
        self.context = context or ExecutionContext(user_name=self.settings.user_name)
        self._system_prompt = self._load_system_prompt()

    def _load_system_prompt(self) -> str:
        prompt_path = self.settings.resolve_path("prompts/system_prompt.txt")
        if prompt_path.exists():
            try:
                return prompt_path.read_text(encoding="utf-8").strip()
            except Exception:
                pass
        return "You are JARVIS, a secure, personal desktop AI assistant."

    def detect_intent(self, text: str) -> UserIntent:
        """Classifies the intent of user text using fast heuristics and intent definitions."""
        lower = text.lower().strip()

        # 1. Dangerous action keywords
        dangerous_tokens = ["delete everything", "format c:", "drop table", "rm -rf /", "wipe drive", "destroy"]
        if any(tok in lower for tok in dangerous_tokens):
            return UserIntent.DANGEROUS_ACTION

        # 2. Automation / Task keywords (file ops, opening apps, clicking, searching, system inspection)
        automation_triggers = [
            "open chrome", "open calc", "open notepad", "open app", "launch",
            "open youtube", "open browser", "open edge", "open vscode", "open vs code",
            "open code", "vs code kholo", "vscode kholo", "code kholo",
            "kholo", "खोलो", "open karo", "chalao", "चलाओ", "start karo", "shuru karo",
            "band karo", "बंद करो", "close karo",
            "search web", "search internet", "search online", "web search", "google search", "google", "search for",
            "internet par search", "web par search", "google par search", "internet par dhoondo",
            "click", "type into", "take screenshot",
            "close notepad", "close calc", "close calculator", "close chrome", "close edge", "close msedge",
            "close vs code", "close vscode", "close code",
            "is notepad running", "is calc running", "is calculator running", "is chrome running", "is edge running", "is vscode running", "is vs code running",
            "search for file", "search file", "find file", "file dhoondo",
            "summarize file", "summarize document", "summarize pdf", "summarize this pdf", "summarize this document", "summarize this file", "summarize",
            "give me five key points", "give me 5 key points", "five key points", "5 key points", "key points from",
            "explain chapter", "explain page", "explain section",
            "find the section about", "find the section on", "find section about", "find section on",
            "what does this document say", "what does the document say", "what does this file say", "what does it say about",
            "read file", "read pdf", "read document", "write file", "create file", "delete file", "list files", "list_files",
            "system_info", "system info", "sysinfo", "cpu", "ram", "repo_browser",
            "python version", "check python", "python status",
            "volume up", "volume down", "mute", "unmute", "volume badhao", "volume kam karo",
            "awaz badhao", "awaz kam karo", "volume toggle", "mute laptop",
            "play music", "pause music", "next track", "previous track", "next song",
            "set timer", "timer lagao", "timer set karo", "cancel timer", "list timers", "reminder lagao"
        ]

        def _matches_trigger(trig: str, text: str) -> bool:
            if trig in ["ram", "cpu", "click"]:
                return bool(re.search(r"\b" + re.escape(trig) + r"\b", text))
            return trig in text

        if any(_matches_trigger(trig, lower) for trig in automation_triggers) or (
            "what does" in lower and "say about" in lower
        ):
            return UserIntent.TASK

        # 3. Question and conversation follow-up triggers (English and Hindi/Hinglish)
        question_words = [
            "what", "who", "where", "when", "why", "how", "can you", "explain", "describe", "?",
            "kya", "क्या", "kaise", "कैसे", "kaisa", "कैसा", "kaisi", "कैसी",
            "kahan", "कहाँ", "kab", "कब", "kyun", "क्यों", "kaun", "कौन",
            "batao", "बताओ", "samjhao", "समझाइए", "samjha", "dikhao", "sunao",
            "repeat karo", "repeat that", "dobara", "phir se",
            "english mein", "hindi mein", "short mein"
        ]
        if any(lower.startswith(qw) or lower.endswith("?") for qw in question_words) or any(f" {qw} " in f" {lower} " for qw in ["kya", "kaise", "kaisa", "batao", "samjhao", "क्या", "कैसे", "बताओ", "समझाइए"]):
            return UserIntent.QUESTION

        # 4. Standard conversational chat
        return UserIntent.CHAT

    def think(
        self,
        user_input: str,
        tools_schema: Optional[List[Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """
        Coordinates full reasoning cycle:
        1. Classifies intent
        2. Prepares messages with system prompt and context history
        3. Routes to appropriate model with tool definitions and token streaming
        4. Validates and returns LLM response
        """
        intent = self.detect_intent(user_input)
        self.audit_logger.debug(f"Detected intent: {intent.value} for request: '{user_input}'")

        # Fast model for quick tasks or general model for complex reasoning
        role = ModelRole.FAST if intent in [UserIntent.CHAT] else ModelRole.GENERAL

        # Default to registered tool schemas so model can invoke tools cleanly
        if tools_schema is None:
            try:
                from tools.tool_registry import get_tool_registry
                tools_schema = get_tool_registry().get_schemas()
            except Exception:
                tools_schema = None

        # Assemble messages
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": self._system_prompt}
        ]

        # Append recent conversation history (excluding current user prompt if already present at the end)
        history = self.context.get_history(limit=10)
        if history and history[-1]["role"] == "user" and history[-1]["content"] == user_input:
            messages.extend(history[:-1])
        else:
            messages.extend(history)

        # Append current user prompt
        messages.append({"role": "user", "content": user_input})

        response = self.router.execute_call(
            role=role,
            messages=messages,
            temperature=0.4 if intent == UserIntent.TASK else 0.7,
            max_tokens=1000,
            tools=tools_schema,
            stream_callback=stream_callback
        )

        return response

    def synthesize_search_answer(
        self,
        user_query: str,
        items: List[Dict[str, Any]],
        raw_summary: str
    ) -> str:
        """
        Synthesizes an accurate, citation-backed response from untrusted web search results.
        Enforces facts-only reasoning, exact source preservation, and multilingual support.
        """
        if not items:
            return f"I searched the web for '{user_query}', but could not find sufficient reliable information to answer your question definitively."

        valid_items = [it for it in items if it.get("url") and it.get("title")]
        if not valid_items:
            valid_items = items

        # Deterministic, authentic synthesis
        lines = [f"Based on web search results for '{user_query}':\n"]
        for it in valid_items[:5]:
            snippet = it.get("snippet", "").strip()
            lines.append(f"• **{it.get('title')}**: {snippet}")
        lines.append("\nSources:")
        for it in valid_items[:5]:
            lines.append(f"- [{it.get('title')}]({it.get('url')})")

        return "\n".join(lines)
