"""Core assistant orchestrator for JARVIS coordinating brain, tools, planner, and voice."""

from __future__ import annotations
import re
import time
from typing import Dict, Any, Optional
from config.settings import get_settings
from config.model_config import get_model_config
from core.context import ExecutionContext
from core.safety import get_safety_defense
from core.permissions import check_action_permission
from core.brain import Brain, UserIntent
from core.planner import TaskPlanner, StepStatus
from core.executor import PlanExecutor
from tools.tool_registry import get_tool_registry
from tools.web_search_tool import WebSearchTool
from tools.browser_tool import BrowserTool
from tools.filesystem_tool import FilesystemTool
from tools.application_tool import ApplicationTool
from tools.system_info_tool import SystemInfoTool
from tools.computer_tool import ComputerTool
from tools.weather_tool import WeatherTool
from tools.media_tool import MediaTool
from tools.timer_tool import TimerTool
from vision.vision_manager import get_vision_manager
from voice.voice_manager import get_voice_manager
from memory.long_term import get_long_term_memory
from memory.conversation_store import ConversationStore
from security.audit_logger import get_audit_logger
from security.emergency_stop import get_emergency_stop
from security.path_guard import get_path_guard
from security.command_validator import get_command_validator


class JarvisAssistant:
    """Central orchestrator for the JARVIS Personal AI Assistant."""

    def __init__(self, context: Optional[ExecutionContext] = None):
        self.settings = get_settings()
        self.model_config = get_model_config()
        self.audit_logger = get_audit_logger()
        self.emergency_stop = get_emergency_stop()
        self.path_guard = get_path_guard()
        self.command_validator = get_command_validator()
        self.safety = get_safety_defense()

        self.context = context or ExecutionContext(user_name=self.settings.user_name)
        self.brain = Brain(context=self.context)
        self.planner = TaskPlanner(context=self.context)
        self.executor = PlanExecutor(step_callback=self._on_step_update)

        self.tool_registry = get_tool_registry()
        self.memory = get_long_term_memory()
        self.conversation_store = ConversationStore()
        self.vision = get_vision_manager()
        self.voice = get_voice_manager()

        self.status = "IDLE"
        self.last_ai_duration: float = 0.0
        self.last_planning_duration: float = 0.0
        self.last_tool_duration: float = 0.0
        self.last_ai_generation_duration: float = 0.0
        self.voice.assistant = self
        self._register_default_tools()

        self.audit_logger.info(
            f"JARVIS initialized. Assistant Name: '{self.settings.assistant_name}' | "
            f"Environment: '{self.settings.environment}' | Policy: '{self.settings.confirmation_policy}'"
        )

    def _register_default_tools(self) -> None:
        """Registers all built-in tools into Tool Registry."""
        self.tool_registry.register_tool(WebSearchTool())
        self.tool_registry.register_tool(BrowserTool())
        self.tool_registry.register_tool(FilesystemTool())
        self.tool_registry.register_tool(ApplicationTool())
        self.tool_registry.register_tool(SystemInfoTool())
        self.tool_registry.register_tool(ComputerTool())
        self.tool_registry.register_tool(WeatherTool())
        self.tool_registry.register_tool(MediaTool())
        self.tool_registry.register_tool(TimerTool())
        self.tool_registry.register_tool(self.vision.tool)

    def start_new_session(self) -> str:
        """Archives active session if it contains messages, and resets conversation context."""
        if self.context and self.context.messages:
            try:
                msgs = [m.model_dump() if hasattr(m, "model_dump") else m.dict() for m in self.context.messages]
                self.conversation_store.save_session(
                    self.context.session_id,
                    msgs,
                    metadata={"user_name": self.settings.user_name}
                )
            except Exception as e:
                self.audit_logger.error(f"Failed to auto-archive session before new chat: {e}")

        self.context = ExecutionContext(user_name=self.settings.user_name)
        self.brain.context = self.context
        self.planner.context = self.context
        return self.context.session_id

    def list_stored_sessions(self) -> list[str]:
        """Returns all archived session identifiers in descending order."""
        sessions = self.conversation_store.list_sessions()
        return sessions

    def list_stored_sessions_detailed(self) -> list[dict[str, Any]]:
        """Returns all archived sessions with titles and timestamps."""
        return self.conversation_store.list_sessions_detailed()

    def export_active_session_markdown(self) -> str:
        """Exports currently active in-memory conversation as a Markdown string."""
        title = "Active Conversation"
        for m in self.context.messages:
            if m.role == "user":
                title = m.content[:38]
                break

        lines = [
            f"# {title}",
            f"*Exported from JARVIS AI on {time.strftime('%Y-%m-%d %H:%M:%S')}*",
            "",
            "---",
            ""
        ]
        for m in self.context.messages:
            role = m.role.upper()
            if role == "USER":
                lines.append(f"### 👤 YOU [{m.timestamp}]")
                lines.append(m.content)
            elif role == "ASSISTANT":
                lines.append(f"### ⚡ JARVIS [{m.timestamp}]")
                lines.append(m.content)
            elif role == "TOOL":
                lines.append(f"> **Tool [{m.tool_name or 'SYSTEM'}]:** {m.content}")
            lines.append("")

        return "\n".join(lines)

    def load_stored_session(self, session_id: str) -> Optional[list[dict[str, Any]]]:
        """Loads a stored session into active execution context."""
        data = self.conversation_store.load_session(session_id)
        if not data:
            return None
        self.context = ExecutionContext(session_id=session_id, user_name=self.settings.user_name)
        for m in data.get("messages", []):
            self.context.add_message(
                role=m.get("role", "user"),
                content=m.get("content", ""),
                tool_name=m.get("tool_name"),
                tool_call_id=m.get("tool_call_id")
            )
        self.brain.context = self.context
        self.planner.context = self.context
        return data.get("messages", [])

    def clear_current_session(self) -> None:
        """Clears all conversation turns from active context without saving."""
        if self.context:
            self.context.messages.clear()
            self.context.turn_count = 0

    def _on_step_update(self, step) -> None:
        """Callback received when a plan step updates its execution state."""
        self.audit_logger.debug(f"Plan Step {step.step_id} [{step.tool_name}]: {step.status.value}")

    def _extract_spoken_sentence(self, text: str, max_chars: int = 140, fallback: str = "") -> str:
        """Extracts a concise, clean sentence suitable for natural speech synthesis without droning."""
        from voice.speech_sanitizer import clean_text_for_speech
        return clean_text_for_speech(text, max_chars=max_chars, fallback=fallback)

    def get_status(self, refresh_health: bool = False) -> Dict[str, Any]:
        """Returns the real-time operational status of all subsystems with cached health status."""
        now = time.time()
        ttl = getattr(self.settings, "health_check_cache_ttl_sec", 15.0)
        if refresh_health or not hasattr(self, "_cached_health_status") or (now - getattr(self, "_last_health_check_time", 0.0)) > ttl:
            provider = self.brain.router.registry.get_provider(self.settings.llm_provider)
            self._cached_health_status = provider.health_check(timeout_sec=2.0) if provider else {"status": "UNAVAILABLE", "message": "Provider not registered"}
            self._last_health_check_time = now
        health = self._cached_health_status

        return {
            "assistant_name": self.settings.assistant_name,
            "status": self.status,
            "emergency_stop_active": self.emergency_stop.is_triggered(),
            "primary_provider": self.settings.llm_provider,
            "primary_model": self.settings.general_model,
            "api_key_present": "YES" if self.settings.is_api_key_present() else "NO",
            "provider_status": health.get("status", "UNAVAILABLE"),
            "provider_health_message": health.get("message", ""),
            "fallback_provider": self.settings.llm_fallback_provider or "local",
            "fallback_model": self.settings.llm_fallback_model or "local-default",
            # Legacy compatibility keys
            "llm_provider": self.settings.llm_provider,
            "general_model": self.settings.general_model,
            "voice_enabled": self.settings.voice_enabled or (not self.voice.is_muted()),
            "voice_listening": self.voice.is_listening(),
            "voice_muted": self.voice.is_muted(),
            "voice_state": self.voice.get_state().value,
            "stt_available": self.voice.stt.is_available(),
            "vision_enabled": self.settings.vision_enabled,
            "browser_enabled": self.settings.browser_automation_enabled,
            "memory_enabled": self.settings.memory_enabled,
            "confirmation_policy": self.settings.confirmation_policy,
            "allowed_directories": [str(p) for p in self.settings.get_allowed_directories()],
            "allowed_apps": sorted(list(self.settings.get_allowed_apps())),
            "last_ai_duration_sec": round(self.last_ai_duration, 3),
            "last_planning_duration_sec": round(getattr(self, "last_planning_duration", 0.0), 3),
            "last_tool_duration_sec": round(getattr(self, "last_tool_duration", 0.0), 3),
            "last_ai_generation_sec": round(getattr(self, "last_ai_generation_duration", 0.0), 3),
            "last_ai_generation_duration_sec": round(getattr(self, "last_ai_generation_duration", 0.0), 3)
        }

    def process_text(
        self,
        text: str,
        on_text_ready: Optional[Callable[[str], None]] = None,
        on_token: Optional[Callable[[str], None]] = None
    ) -> str:
        """
        Processes incoming user text and coordinates safety, planning, execution, and speech.
        Provides optional on_text_ready callback so UI updates immediately before speech finishes.
        """
        t_start = time.perf_counter()
        clean_input = text.strip()
        if not clean_input:
            return ""

        def _finish_and_return(response_text: str, spoken_text: Optional[str] = None) -> str:
            self.last_ai_duration = time.perf_counter() - t_start
            self.context.add_assistant_message(response_text)
            if on_text_ready:
                try:
                    on_text_ready(response_text)
                except Exception as oe:
                    self.audit_logger.debug(f"on_text_ready callback error: {oe}")
            self._speak_if_enabled(spoken_text if spoken_text is not None else response_text)
            self.audit_logger.log_event(
                event="TEXT_PROCESSED",
                user_request=clean_input,
                status="SUCCESS"
            )
            self.audit_logger.info(f"[AI_TIMING] AI processing completed in {self.last_ai_duration:.2f}s for '{clean_input}'")
            return response_text

        lower_input = clean_input.lower()
        norm_input = lower_input.strip("?.! ")

        # 1. Emergency Stop & Reset command check
        if lower_input in ["reset", "jarvis reset", "resume"]:
            self.emergency_stop.reset()
            self.context.add_user_message(clean_input)
            msg = "Emergency stop cleared. JARVIS is back online and ready."
            return _finish_and_return(msg)

        if lower_input in ["stop", "jarvis stop", "halt", "emergency stop", "cancel"]:
            self.emergency_stop.trigger(reason="User trigger requested emergency stop")
            self.status = "IDLE"
            self.context.add_user_message(clean_input)
            msg = "Emergency stop activated. All automation and active tasks have been halted."
            return _finish_and_return(msg)

        if self.emergency_stop.is_triggered():
            msg = (
                "JARVIS is currently in an EMERGENCY STOP state. "
                "Type 'reset' or press Reset in the dashboard to resume operations."
            )
            return _finish_and_return(msg, spoken_text="")

        # 2. Safety & Prompt Injection Check
        is_suspicious, injection_reason = self.safety.inspect_for_injection(clean_input, source="user_input")
        if is_suspicious:
            self.audit_logger.log_event(
                event="SECURITY_VIOLATION",
                user_request=clean_input,
                status="BLOCKED",
                error=injection_reason
            )
            msg = (
                f"Security Alert: Your request was flagged and blocked by the safety system.\n"
                f"Reason: {injection_reason}"
            )
            return _finish_and_return(msg, spoken_text="Security alert: The requested operation was flagged by safety policies.")

        # Record user message in session context (duplicate consecutive messages suppressed by ExecutionContext)
        self.context.add_user_message(clean_input)

        # 3. Memory & Preferences Management Commands
        # 3a. Inspect Stored Memories
        if any(cmd in norm_input for cmd in ["show memory", "view memory", "inspect memory", "list memory", "what do you remember"]):
            all_facts = self.memory.list_all()
            if not all_facts:
                resp = "I currently have no stored personal facts or preferences in memory."
                spoken = resp
            else:
                lines = [f"- {item['value']} (key: {k}, saved: {item['updated_at'][:10]})" for k, item in all_facts.items()]
                resp = f"Here is what I remember about you, {self.settings.user_name}:\n" + "\n".join(lines)
                spoken = f"I have {len(all_facts)} personal preferences stored in memory, {self.settings.user_name}."
            return _finish_and_return(resp, spoken_text=spoken)

        # 3b. Clear Stored Memories
        if norm_input in ["clear memory", "clear all memory", "reset memory", "delete all memory", "forget all memories"]:
            self.memory.clear_all()
            resp = f"Personal preferences and facts have been cleared from memory, {self.settings.user_name}."
            return _finish_and_return(resp)

        # 3c. Forget Specific Preference
        if any(norm_input.startswith(p) for p in [
            "forget this preference", "forget that preference", "forget preference", "forget "
        ]):
            target = clean_input
            for prefix in [
                "forget this preference:", "forget this preference that", "forget this preference",
                "forget that preference:", "forget that preference that", "forget that preference",
                "forget preference:", "forget preference", "forget "
            ]:
                if lower_input.startswith(prefix.lower()):
                    target = clean_input[len(prefix):].strip(" :.!?")
                    break

            if not target:
                all_facts = self.memory.list_all()
                if not all_facts:
                    return _finish_and_return(f"There are no preferences stored in memory to forget, {self.settings.user_name}.")
                last_key = list(all_facts.keys())[-1]
                val = all_facts[last_key].get("value", last_key)
                self.memory.delete_fact(last_key)
                return _finish_and_return(f"I have removed the preference '{val}' from memory, {self.settings.user_name}.")
            else:
                forgotten = self.memory.forget_fact_by_query(target)
                if forgotten:
                    return _finish_and_return(f"I have forgotten the preference matching '{target}', {self.settings.user_name}.")
                else:
                    return _finish_and_return(f"I could not find any stored preference matching '{target}', {self.settings.user_name}.")

        # 3d. Remember Preference
        if any(norm_input.startswith(p) for p in [
            "remember this preference", "remember preference", "remember that ", "remember "
        ]):
            fact = clean_input
            for prefix in [
                "remember this preference:", "remember this preference that", "remember this preference",
                "remember preference:", "remember preference", "remember that ", "remember "
            ]:
                if lower_input.startswith(prefix.lower()):
                    fact = clean_input[len(prefix):].strip(" :.!?")
                    break

            if not fact:
                return _finish_and_return(f"What preference would you like me to remember, {self.settings.user_name}?")

            # Secret and sensitive credential filtering
            if self.memory.is_sensitive(fact):
                return _finish_and_return(
                    f"I cannot store that information, {self.settings.user_name}. Passwords, API keys, tokens, and sensitive personal identifiers are strictly forbidden by security policy."
                )

            key = f"pref_{len(self.memory.list_all()) + 1}"
            stored = self.memory.store_fact(key, fact, category="preference")
            if stored:
                resp = f"I have noted that preference in long-term memory: '{fact}', {self.settings.user_name}."
            else:
                resp = f"I was unable to store that preference. Memory may be disabled or capacity limit has been reached."
            return _finish_and_return(resp)

        # 4. Hardware/Feature Toggle Commands
        if "turn vision on" in norm_input:
            self.settings.vision_enabled = True
            return _finish_and_return("Screen vision has been enabled.")
        if "turn vision off" in norm_input:
            self.settings.vision_enabled = False
            return _finish_and_return("Screen vision has been disabled.")
        if "turn memory off" in norm_input:
            self.settings.memory_enabled = False
            return _finish_and_return("Memory system has been disabled.")
        if "turn memory on" in norm_input:
            self.settings.memory_enabled = True
            return _finish_and_return("Memory system has been enabled.")

        # 5. Conversational Follow-up Handlers
        last_assistant_msg = self.context.get_last_assistant_message()
        last_assistant_text = last_assistant_msg.content if last_assistant_msg else ""

        # 5a. Repeat Request ("Pehle wale answer ko repeat karo", "Repeat karo", etc.)
        if norm_input in [
            "pehle wale answer ko repeat karo", "pehle wala answer repeat karo", "pichla answer repeat karo",
            "repeat karo", "repeat that", "repeat", "dobara bolo", "phir se bolo", "can you repeat",
            "repeat previous answer", "repeat last answer"
        ]:
            if last_assistant_text:
                spoken = self._extract_spoken_sentence(last_assistant_text, max_chars=140)
                resp = f"Repeating previous response:\n{last_assistant_text}"
                return _finish_and_return(resp, spoken_text=spoken)
            else:
                msg = f"I haven't said anything yet to repeat, {self.settings.user_name}."
                return _finish_and_return(msg)

        # 5b. Short Summary Request ("Isko short mein batao", "Short summary", etc.)
        if norm_input in [
            "isko short mein batao", "isko short me batao", "short mein batao", "short me batao",
            "short mein samjhao", "in short", "briefly", "short summary", "summarize that", "summarize it"
        ]:
            if last_assistant_text:
                spoken = self._extract_spoken_sentence(last_assistant_text, max_chars=120)
                resp = f"Summary: {spoken}"
                return _finish_and_return(resp, spoken_text=spoken)
            else:
                msg = f"There is no previous context to summarize, {self.settings.user_name}."
                return _finish_and_return(msg)

        # 5c. English Explanation Request ("English mein samjhao", "In English", etc.)
        if norm_input in [
            "english mein samjhao", "english me samjhao", "english mein batao", "english me batao",
            "in english", "explain in english", "translate to english"
        ]:
            if last_assistant_text:
                clean_input = f"Please explain the following previous response in clear, concise English: '{last_assistant_text}'"
            else:
                msg = f"Certainly, {self.settings.user_name}. I will communicate in English. How may I assist you?"
                return _finish_and_return(msg)

        # 5d. Hindi / Hinglish Explanation Request ("Hindi mein samjhao", "In Hindi", etc.)
        if norm_input in [
            "hindi mein samjhao", "hindi me samjhao", "hindi mein batao", "hindi me batao",
            "in hindi", "explain in hindi"
        ]:
            if last_assistant_text:
                clean_input = f"Kripya pichle response ko saral Hindi aur Hinglish mein samjhaiye: '{last_assistant_text}'"
            else:
                msg = f"Zaroor, {self.settings.user_name}. Ab se main Hindi aur Hinglish mein samjhaunga. Kahiye main kya madad karoon?"
                return _finish_and_return(msg)

        # 5e. Example Request ("Uska example do", "Iska example do", "Example do", etc.)
        if norm_input in [
            "uska example do", "iska example do", "uska example do na", "iska example do na",
            "example do", "give an example", "give example", "show an example", "can you give an example",
            "give me an example"
        ]:
            if last_assistant_text:
                clean_input = f"Provide a clear, illustrative code or practical example explaining the previous response: '{last_assistant_text}'"
            else:
                msg = f"What would you like an example of, {self.settings.user_name}? Please specify the topic."
                return _finish_and_return(msg)

        # 5f. Detail Request ("Aur detail mein batao", "Explain in detail", etc.)
        if norm_input in [
            "aur detail mein batao", "aur detail me batao", "detail mein batao", "detail me batao",
            "more details", "explain in detail", "elaborate", "can you elaborate", "in more detail", "more detail"
        ]:
            if last_assistant_text:
                clean_input = f"Please provide more comprehensive details and elaboration regarding the previous response: '{last_assistant_text}'"
            else:
                msg = f"Which topic would you like more details about, {self.settings.user_name}?"
                return _finish_and_return(msg)

        # 5g. Simpler / Easy Language Request ("Isko thoda aur easy language mein samjhao", "Easy mein samjhao", etc.)
        if any(norm_input == phrase or norm_input.startswith(phrase) for phrase in [
            "isko thoda aur easy language mein samjhao", "isko thoda aur easy language me samjhao",
            "thoda aur easy language mein samjhao", "thoda aur easy language me samjhao",
            "isko easy language mein samjhao", "isko easy language me samjhao",
            "easy language mein samjhao", "easy language me samjhao",
            "aur easy language mein samjhao", "aur easy language me samjhao",
            "simple language mein samjhao", "simple bhasha mein samjhao",
            "saral bhasha mein samjhao", "asani se samjhao", "make it simpler",
            "explain in simpler terms", "explain like i am five", "eli5"
        ]):
            if last_assistant_text:
                clean_input = f"Kripya pichle topic ko aur zyada saral aur easy language mein, intuitive analogies aur practical examples ke saath Hinglish mein samjhaiye: '{last_assistant_text[:300]}'"
            else:
                msg = f"Aap kis topic ko simple aur easy language mein samajhna chahte hain, {self.settings.user_name}? Kahiye main kya samjhaoon."
                return _finish_and_return(msg)

        # 6. Pronoun and Reference Resolution & Ambiguous Command Safeguards
        # 6a. Action Pronouns ("Open it", "Use open karo", etc.)
        if norm_input in [
            "open it", "launch it", "use open karo", "ise open karo", "isko open karo",
            "use launch karo", "ise launch karo", "use kholo", "ise kholo", "isko kholo"
        ]:
            resolved_app = None
            if last_assistant_text:
                lat_lower = last_assistant_text.lower()
                if "notepad" in lat_lower:
                    resolved_app = "notepad.exe"
                elif "calculator" in lat_lower or "calc" in lat_lower:
                    resolved_app = "calc.exe"
                elif "chrome" in lat_lower:
                    resolved_app = "chrome.exe"
                elif "edge" in lat_lower:
                    resolved_app = "msedge.exe"
                elif "vs code" in lat_lower or "code" in lat_lower:
                    resolved_app = "code"
                elif "explorer" in lat_lower:
                    resolved_app = "explorer.exe"

            if resolved_app:
                clean_input = f"open {resolved_app}"
            else:
                msg = f"Which application would you like me to open, {self.settings.user_name}?"
                return _finish_and_return(msg)

        # 6b. Close Pronouns ("Close it", "Use close karo", etc.)
        if norm_input in [
            "close it", "use close karo", "ise close karo", "isko close karo",
            "use band karo", "ise band karo", "isko band karo"
        ]:
            resolved_app = None
            if last_assistant_text:
                lat_lower = last_assistant_text.lower()
                if "notepad" in lat_lower:
                    resolved_app = "notepad.exe"
                elif "calculator" in lat_lower or "calc" in lat_lower:
                    resolved_app = "calc.exe"
                elif "chrome" in lat_lower:
                    resolved_app = "chrome.exe"

            if resolved_app:
                clean_input = f"close {resolved_app}"
            else:
                msg = f"Which application would you like me to close, {self.settings.user_name}?"
                return _finish_and_return(msg)

        # 6c. Target-less action verbs
        if norm_input in ["kholo", "open karo", "open", "launch", "chalao", "खोलो", "चलाओ"]:
            msg = f"Which application or website would you like me to open, {self.settings.user_name}?"
            return _finish_and_return(msg)

        if norm_input in ["band karo", "close karo", "close", "बंद करो"]:
            msg = f"Which application would you like me to close, {self.settings.user_name}?"
            return _finish_and_return(msg)

        # 6d. Destructive File Deletion Safeguard
        # Strict security constraint: Conversation history must NOT authorize PC file deletion
        if norm_input in [
            "delete", "delete file", "file delete karo", "delete karo", "hata do", "hatao", "डिलीट करो",
            "delete it", "use delete karo", "ise delete karo", "isko delete karo"
        ]:
            msg = f"Which file would you like to delete, {self.settings.user_name}? Please specify the exact file name and path so I can verify permissions."
            return _finish_and_return(msg)

        # 6e. Ambiguous Isolated Pronoun Questions
        if norm_input in [
            "who created it", "who made it", "who built it",
            "uska creator kaun hai", "use kisne banaya", "iska creator kaun hai",
            "where is it", "kahan hai", "kahan par hai",
            "tell me about it", "tell me more about it",
            "what is it", "yeh kya hai", "ye kya hai", "woh kya hai", "wo kya hai",
            "uska matlab kya hai", "iska matlab kya hai"
        ]:
            if not last_assistant_text:
                msg = f"Could you please clarify what you are referring to, {self.settings.user_name}?"
                return _finish_and_return(msg)
            else:
                clean_input = f"Regarding our previous discussion ('{last_assistant_text[:140]}...'), {clean_input}"

        # 6f. Document Reference Safeguard
        # If user asks a document question referring to "this file", "this pdf", "this document", "it", or section/chapter
        # but no active document is currently loaded or set in context:
        if any(norm_input.startswith(pfx) for pfx in [
            "summarize this pdf", "summarize this document", "summarize this file", "summarize it",
            "explain chapter", "explain page", "explain section",
            "find the section about", "find the section on", "find section about", "find section on",
            "what does this document say about", "what does the document say about",
            "what does this file say about", "what does the file say about", "what does it say about",
            "give me five key points from this file", "give me five key points from this document",
            "give me 5 key points from this file", "give me five key points", "five key points from this file"
        ]):
            has_explicit_file = bool(re.search(r"[a-zA-Z0-9_\-\\]+\.(pdf|docx|txt|md|py|json|log|csv)\b", norm_input))
            if not has_explicit_file and not self.context.get_active_document():
                msg = f"Which document would you like me to inspect, {self.settings.user_name}? Please provide the file name or path."
                return _finish_and_return(msg)

        # 7. Intent Classification & Task Planning
        intent = self.brain.detect_intent(clean_input)

        # 7a. Dangerous Action Check
        if intent == UserIntent.DANGEROUS_ACTION:
            self.audit_logger.log_event(
                event="DANGEROUS_ACTION_BLOCKED",
                user_request=clean_input,
                status="BLOCKED",
                error="Destructive action requested"
            )
            msg = "Action prohibited: Destructive system-wide actions or drive format commands are strictly blocked by security policy."
            return _finish_and_return(msg)

        # 7b. Task Execution via Planner & Executor (Conversation context does not authorize actions)
        if intent in [UserIntent.TASK, UserIntent.AUTOMATION]:
            # Rapid duplicate automation action check (protects against duplicate dispatches within 1.0s)
            now = time.time()
            if hasattr(self, "_last_action_text") and hasattr(self, "_last_action_time"):
                if clean_input.lower() == self._last_action_text and (now - self._last_action_time) < 1.0:
                    self.audit_logger.warning(f"Suppressed duplicate automation action: '{clean_input}'")
                    return _finish_and_return(
                        f"Duplicate command ignored: This operation was already dispatched, {self.settings.user_name}."
                    )
            self._last_action_text = clean_input.lower()
            self._last_action_time = now

            self.status = "EXECUTING"
            t_plan_start = time.perf_counter()
            plan = self.planner.create_plan(clean_input, context=self.context)
            self.last_planning_duration = time.perf_counter() - t_plan_start

            t_exec_start = time.perf_counter()
            executed_plan = self.executor.execute_plan(plan)
            self.last_tool_duration = time.perf_counter() - t_exec_start
            self.last_ai_generation_duration = 0.0

            spoken_resp = ""
            if executed_plan.is_completed:
                last_step = executed_plan.steps[-1] if executed_plan.steps else None
                # Custom concise spoken summaries for common local tools
                if last_step and last_step.tool_name == "system_info" and isinstance(last_step.result, dict):
                    res_data = last_step.result
                    cpu = res_data.get("cpu", {})
                    mem = res_data.get("memory", {})
                    disk = res_data.get("disk", {})
                    os_info = res_data.get("os", {})
                    formatted = ["System Information Report:"]
                    if os_info:
                        py_ver = os_info.get("python_version")
                        py_str = f" | Python: {py_ver}" if py_ver else ""
                        formatted.append(f"- OS: {os_info.get('system')} {os_info.get('version')} ({os_info.get('machine')}){py_str}")
                    if cpu:
                        formatted.append(f"- CPU Usage: {cpu.get('percent')}%")
                    if mem:
                        formatted.append(f"- RAM Usage: {mem.get('percent_used')}% ({mem.get('available_gb')} GB available / {mem.get('total_gb')} GB total)")
                    if disk:
                        formatted.append(f"- Disk Usage: {disk.get('percent_used')}% ({disk.get('free_gb')} GB free)")

                    resp = f"Operation completed successfully, {self.settings.user_name}.\n" + "\n".join(formatted)
                    if os_info.get("python_version") and not cpu:
                        spoken_resp = f"Python version {os_info.get('python_version')} is available, {self.settings.user_name}."
                    elif cpu:
                        cpu_pct = cpu.get('percent', 'N/A')
                        mem_avail = mem.get('available_gb', 'N/A')
                        spoken_resp = f"CPU usage is {cpu_pct}% and {mem_avail} gigabytes memory is available, {self.settings.user_name}."
                    else:
                        spoken_resp = f"System information retrieved, {self.settings.user_name}."
                elif last_step and last_step.tool_name == "application" and last_step.result:
                    raw_res = str(last_step.result)
                    app_action = last_step.arguments.get("action", "")
                    app_name = last_step.arguments.get("app_name", "").replace(".exe", "").replace(".cmd", "").capitalize() or "Application"

                    if app_action == "is_running":
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n{raw_res}"
                        is_running = "currently running" in raw_res.lower()
                        status_word = "currently running" if is_running else "not running"
                        spoken_resp = f"{app_name} is {status_word}, {self.settings.user_name}."
                    elif app_action in ["close", "terminate", "stop"]:
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n{raw_res}"
                        spoken_resp = f"{app_name} closed, {self.settings.user_name}."
                    else:
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n{raw_res}"
                        spoken_resp = f"{app_name} launched, {self.settings.user_name}."

                elif last_step and last_step.tool_name == "filesystem" and last_step.result:
                    fs_action = last_step.arguments.get("action", "")
                    if fs_action == "search" and isinstance(last_step.result, list):
                        matches = last_step.result
                        if not matches:
                            resp = f"Operation completed successfully, {self.settings.user_name}.\nNo matching files found in permitted directories."
                            spoken_resp = f"No matching files found, {self.settings.user_name}."
                        else:
                            formatted = [f"- {m['name']} ({m['path']})" for m in matches[:20]]
                            count_msg = f"Found {len(matches)} matching file(s):\n" + "\n".join(formatted)
                            if len(matches) > 20:
                                count_msg += f"\n... and {len(matches) - 20} more files."
                            resp = f"Operation completed successfully, {self.settings.user_name}.\n{count_msg}"
                            spoken_resp = f"Found {len(matches)} matching files, {self.settings.user_name}."
                    elif fs_action in ["query", "ask"]:
                        target_p = last_step.arguments.get("path")
                        if target_p and "Cannot answer" not in str(last_step.result) and "Failed to read" not in str(last_step.result):
                            self.context.set_active_document(target_p)
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n\n{last_step.result}"
                        spoken_resp = self._extract_spoken_sentence(str(last_step.result), max_chars=120) or f"Document question answered, {self.settings.user_name}."
                    elif fs_action == "summarize":
                        target_p = last_step.arguments.get("path")
                        if target_p and "Cannot summarize" not in str(last_step.result):
                            self.context.set_active_document(target_p)
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n{last_step.result}"
                        spoken_resp = f"Document summary completed, {self.settings.user_name}."
                    elif fs_action == "read":
                        target_p = last_step.arguments.get("path")
                        if target_p and "Failed to read" not in str(last_step.result):
                            self.context.set_active_document(target_p)
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n{last_step.result}"
                        spoken_resp = f"File contents retrieved, {self.settings.user_name}."
                    else:
                        data_repr = str(last_step.result)
                        resp = f"Operation completed successfully, {self.settings.user_name}.\n{data_repr}"
                        spoken_resp = f"Operation completed successfully, {self.settings.user_name}."
                elif last_step and last_step.tool_name == "web_search" and last_step.result:
                    query = last_step.arguments.get("query", clean_input)
                    items = last_step.metadata.get("items", []) if hasattr(last_step, "metadata") and last_step.metadata else []
                    synthesized = self.brain.synthesize_search_answer(
                        user_query=clean_input,
                        items=items,
                        raw_summary=str(last_step.result)
                    )
                    resp = synthesized
                    spoken_resp = self._extract_spoken_sentence(synthesized, max_chars=120) or f"Web search completed for {query}, {self.settings.user_name}."

                elif last_step and last_step.tool_name == "weather" and last_step.result:
                    resp = f"Operation completed successfully, {self.settings.user_name}.\n\n{last_step.result}"
                    meta = last_step.metadata or {}
                    city = meta.get("city", "your city")
                    temp = meta.get("temperature_c")
                    cond = meta.get("condition", "Clear")
                    spoken_resp = f"It is currently {temp} degrees in {city} with {cond}." if temp is not None else "Weather information retrieved."

                elif last_step and last_step.tool_name in ["media_control", "timer"] and last_step.result:
                    resp = f"Operation completed successfully, {self.settings.user_name}.\n{last_step.result}"
                    spoken_resp = str(last_step.result)
                else:
                    data_repr = str(last_step.result) if (last_step and last_step.result) else "Task completed."
                    if len(data_repr) > 400:
                        data_repr = data_repr[:400] + "..."
                    resp = f"Operation completed successfully, {self.settings.user_name}.\n{data_repr}"
                    spoken_resp = f"Operation completed successfully, {self.settings.user_name}."
            else:
                # Rule: Never pretend an action was completed if it failed
                failed_step = next((s for s in executed_plan.steps if s.status == StepStatus.FAILED), None)
                err_detail = failed_step.error if failed_step else "Task execution stopped."
                resp = f"Task could not be completed, {self.settings.user_name}. Error: {err_detail}"
                spoken_resp = f"Task could not be completed, {self.settings.user_name}."

            self.status = "IDLE"
            return _finish_and_return(resp, spoken_text=spoken_resp)

        # 8. Standard Conversation, Questions & Model-Directed Tool Calls via Brain
        self.status = "THINKING"
        self.last_planning_duration = 0.0
        self.last_tool_duration = 0.0
        t_ai_start = time.perf_counter()
        tools_schema = self.tool_registry.get_schemas()
        llm_resp = self.brain.think(clean_input, tools_schema=tools_schema, stream_callback=on_token)
        self.last_ai_generation_duration = time.perf_counter() - t_ai_start

        spoken_resp = ""
        if llm_resp.tool_calls:
            self.status = "EXECUTING"
            outputs = []
            for tc in llm_resp.tool_calls:
                res = self.tool_registry.execute_tool(tc.name, tc.arguments)
                if res.success:
                    if tc.name == "system_info" and isinstance(res.data, dict):
                        cpu = res.data.get("cpu", {})
                        mem = res.data.get("memory", {})
                        disk = res.data.get("disk", {})
                        os_info = res.data.get("os", {})
                        formatted = (
                            f"System Information Report:\n"
                            f"- OS: {os_info.get('system')} {os_info.get('version')} ({os_info.get('machine')})\n"
                            f"- CPU Usage: {cpu.get('percent')}%\n"
                            f"- RAM Usage: {mem.get('percent_used')}% ({mem.get('available_gb')} GB available / {mem.get('total_gb')} GB total)\n"
                            f"- Disk Usage: {disk.get('percent_used')}% ({disk.get('free_gb')} GB free)"
                        )
                        outputs.append(formatted)
                        if not spoken_resp:
                            cpu_pct = cpu.get('percent', 'N/A')
                            mem_avail = mem.get('available_gb', 'N/A')
                            spoken_resp = f"CPU usage is {cpu_pct}% and {mem_avail} gigabytes memory is available, {self.settings.user_name}."
                    elif (tc.name in ["filesystem", "repo_browser.list_files"]) and isinstance(res.data, list):
                        entries = [f"- {'[DIR] ' if item.get('is_dir') else '      '}{item.get('name')}" for item in res.data[:25]]
                        formatted = f"Directory contents ({len(res.data)} items):\n" + "\n".join(entries)
                        if len(res.data) > 25:
                            formatted += f"\n... and {len(res.data) - 25} more items."
                        outputs.append(formatted)
                        if not spoken_resp:
                            spoken_resp = f"Found {len(res.data)} items in directory, {self.settings.user_name}."
                    elif tc.name == "application":
                        outputs.append(str(res.data))
                        app_name = tc.arguments.get("app_name", "Application").replace(".exe", "").capitalize()
                        if not spoken_resp:
                            spoken_resp = f"{app_name} launched, {self.settings.user_name}."
                    elif tc.name == "web_search":
                        items = res.metadata.get("items", []) if res.metadata else []
                        if items:
                            lines = []
                            for it in items[:5]:
                                lines.append(f"• **{it.get('title')}**: {it.get('snippet')}")
                            lines.append("\nSources:")
                            for it in items[:5]:
                                lines.append(f"- [{it.get('title')}]({it.get('url')})")
                            outputs.append("\n".join(lines))
                        else:
                            outputs.append(str(res.data))
                        if not spoken_resp:
                            spoken_resp = f"Web search results retrieved for {tc.arguments.get('query', '')}, {self.settings.user_name}."
                    else:
                        outputs.append(str(res.data))
                else:
                    outputs.append(f"Tool '{tc.name}' could not complete operation: {res.error}")

            tool_summary = "\n\n".join(outputs)
            if llm_resp.content and llm_resp.content.strip():
                response = f"{llm_resp.content.strip()}\n\n{tool_summary}"
            else:
                response = tool_summary
            if not spoken_resp:
                spoken_resp = self._extract_spoken_sentence(llm_resp.content or tool_summary)
        else:
            response = llm_resp.content if llm_resp.content else (llm_resp.error or "No response could be generated.")
            spoken_resp = self._extract_spoken_sentence(response)

        self.status = "IDLE"
        return _finish_and_return(response, spoken_text=spoken_resp)

    def _speak_if_enabled(self, text: str) -> None:
        """Speaks text if voice subsystem is active and unmuted."""
        if (self.settings.voice_enabled or not self.voice.is_muted()) and not self.voice.is_muted():
            self.voice.speak(text)
