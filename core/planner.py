"""Task Planner breaking complex instructions into sequential executable tool steps."""

from __future__ import annotations
import uuid
import json
import re
from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from config.settings import get_settings
from core.router import get_model_router
from config.model_config import ModelRole
from security.audit_logger import get_audit_logger


class StepStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class PlanStep(BaseModel):
    step_id: int
    description: str
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    status: StepStatus = StepStatus.PENDING
    result: Optional[Any] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


class ExecutionPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    task_description: str
    steps: List[PlanStep] = Field(default_factory=list)
    current_step_index: int = 0
    is_completed: bool = False
    has_failed: bool = False


class TaskPlanner:
    """Deconstructs user instructions into a verified sequence of atomic tool operations."""

    def __init__(self, context: Optional[Any] = None):
        self.settings = get_settings()
        self.router = get_model_router()
        self._audit = get_audit_logger()
        self.context = context

    def create_plan(self, task_instruction: str, context: Optional[Any] = None) -> ExecutionPlan:
        """Generates an execution plan for a user task."""
        plan = ExecutionPlan(task_description=task_instruction)
        lower = task_instruction.lower().strip()
        active_ctx = context or self.context

        # Deterministic fast-path decomposition for common commands (English, Hindi, and Hinglish)
        if any(tok in lower for tok in [
            "open vs code", "open vscode", "launch vscode", "launch vs code",
            "vs code kholo", "vscode kholo", "code kholo", "open code", "वीएस कोड खोलो"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Launch Visual Studio Code",
                tool_name="application",
                arguments={"action": "launch", "app_name": "code.cmd"}
            ))
            return plan

        elif any(tok in lower for tok in ["open youtube", "launch youtube", "youtube kholo", "youtube open karo", "यूट्यूब खोलो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Open YouTube in web browser",
                tool_name="browser",
                arguments={"action": "open", "url": "https://www.youtube.com"}
            ))
            return plan

        elif any(tok in lower for tok in ["open browser", "launch browser", "browser kholo", "browser open karo", "ब्राउज़र खोलो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Open web browser",
                tool_name="browser",
                arguments={"action": "open", "url": "https://www.google.com"}
            ))
            return plan

        elif any(tok in lower for tok in ["open chrome", "launch chrome", "chrome kholo", "chrome open karo", "chrome chalao", "क्रोम खोलो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Open Google Chrome browser",
                tool_name="application",
                arguments={"action": "launch", "app_name": "chrome.exe"}
            ))
            return plan

        elif any(tok in lower for tok in ["open calc", "launch calculator", "calc kholo", "calculator kholo", "calculator open karo", "कैलकुलेटर खोलो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Launch Windows Calculator",
                tool_name="application",
                arguments={"action": "launch", "app_name": "calc.exe"}
            ))
            return plan

        elif any(tok in lower for tok in ["open notepad", "notepad kholo", "notepad open karo", "notepad chalao", "नोटपैड खोलो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Launch Windows Notepad",
                tool_name="application",
                arguments={"action": "launch", "app_name": "notepad.exe"}
            ))
            return plan

        elif any(tok in lower for tok in ["open edge", "launch edge", "msedge kholo", "edge kholo", "एज खोलो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Launch Microsoft Edge",
                tool_name="application",
                arguments={"action": "launch", "app_name": "msedge.exe"}
            ))
            return plan

        # Application Running Status Checks
        elif any(tok in lower for tok in [
            "is notepad running", "is notepad open", "notepad chal raha hai kya", "notepad open hai kya", "check notepad"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Check if Notepad is running",
                tool_name="application",
                arguments={"action": "is_running", "app_name": "notepad.exe"}
            ))
            return plan

        elif any(tok in lower for tok in [
            "is calculator running", "is calc running", "is calculator open", "is calc open",
            "calculator chal raha hai kya", "calc chal raha hai kya"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Check if Calculator is running",
                tool_name="application",
                arguments={"action": "is_running", "app_name": "calc.exe"}
            ))
            return plan

        elif any(tok in lower for tok in [
            "is chrome running", "is chrome open", "chrome chal raha hai kya", "chrome open hai kya"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Check if Chrome is running",
                tool_name="application",
                arguments={"action": "is_running", "app_name": "chrome.exe"}
            ))
            return plan

        elif any(tok in lower for tok in [
            "is edge running", "is msedge running", "is edge open", "edge chal raha hai kya", "msedge chal raha hai kya"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Check if Microsoft Edge is running",
                tool_name="application",
                arguments={"action": "is_running", "app_name": "msedge.exe"}
            ))
            return plan

        elif any(tok in lower for tok in [
            "is vs code running", "is vscode running", "is code running", "code chal raha hai kya", "vscode chal raha hai kya"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Check if VS Code is running",
                tool_name="application",
                arguments={"action": "is_running", "app_name": "code.cmd"}
            ))
            return plan

        # Application Close Handlers
        elif any(tok in lower for tok in ["close notepad", "notepad band karo", "notepad close karo", "quit notepad", "नोटपैड बंद करो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Close Notepad application",
                tool_name="application",
                arguments={"action": "close", "app_name": "notepad.exe"}
            ))
            return plan

        elif any(tok in lower for tok in ["close calculator", "close calc", "calculator band karo", "calc band karo", "कैलकुलेटर बंद करो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Close Calculator application",
                tool_name="application",
                arguments={"action": "close", "app_name": "calc.exe"}
            ))
            return plan

        elif any(tok in lower for tok in ["close chrome", "chrome band karo", "chrome close karo", "क्रोम बंद करो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Close Google Chrome browser",
                tool_name="application",
                arguments={"action": "close", "app_name": "chrome.exe"}
            ))
            return plan

        elif any(tok in lower for tok in ["close edge", "close msedge", "edge band karo", "msedge band karo", "एज बंद करो"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Close Microsoft Edge browser",
                tool_name="application",
                arguments={"action": "close", "app_name": "msedge.exe"}
            ))
            return plan

        elif any(tok in lower for tok in [
            "close vs code", "close vscode", "close code", "vscode band karo", "code band karo", "वीएस कोड बंद करो"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Close Visual Studio Code",
                tool_name="application",
                arguments={"action": "close", "app_name": "code.cmd"}
            ))
            return plan

        # File Search
        elif any(lower.startswith(pfx) for pfxfx, pfx in [
            (None, "search for file"), (None, "search file"), (None, "find file"),
            (None, "file dhoondo"), (None, "search files for")
        ] if lower.startswith(pfx)):
            for pfx in ["search for file", "search file", "find file", "file dhoondo", "search files for"]:
                if lower.startswith(pfx):
                    query = task_instruction[len(pfx):].strip(" :.!?\"'")
                    break
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Search for files matching '{query}'",
                tool_name="filesystem",
                arguments={"action": "search", "path": ".", "query": query}
            ))
            return plan

        # Document Intelligence: Five Key Points
        elif any(pfx in lower for pfx in [
            "give me five key points", "give me 5 key points", "five key points from", "5 key points from", "key points from",
            "five key points in", "5 key points in", "five key points of", "5 key points of"
        ]):
            target_file = ""
            for pfx in ["five key points from", "5 key points from", "key points from", "five key points in", "five key points of"]:
                if pfx in lower:
                    target_file = task_instruction[lower.index(pfx) + len(pfx):].strip(" :.!?\"'")
                    break
            if (not target_file or target_file.lower() in ["this file", "this pdf", "this document", "it"]) and active_ctx:
                target_file = active_ctx.get_active_document() or target_file
            target_file = target_file or "document"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Extract five key points from '{target_file}'",
                tool_name="filesystem",
                arguments={"action": "query", "path": target_file, "query": "five key points"}
            ))
            return plan

        # Document Intelligence: Chapter / Section Explanation
        elif any(lower.startswith(pfx) for pfx in [
            "explain chapter", "explain page", "explain section"
        ]):
            target_file = ""
            m = re.search(r"\b(?:in|of|from)\s+([a-zA-Z0-9_\-./\\]+\.[a-zA-Z0-9]+)\b", task_instruction, re.I)
            query_text = task_instruction
            if m:
                target_file = m.group(1).strip(" '\"")
                query_text = task_instruction[:m.start()].strip(" :.!?\"'")
            if not target_file and active_ctx:
                target_file = active_ctx.get_active_document() or ""
            target_file = target_file or "document"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Explain section in '{target_file}'",
                tool_name="filesystem",
                arguments={"action": "query", "path": target_file, "query": query_text}
            ))
            return plan

        # Document Intelligence: Section Search within Document
        elif any(lower.startswith(pfx) for pfx in [
            "find the section about", "find the section on", "find section about", "find section on"
        ]):
            topic = task_instruction
            for pfx in ["find the section about", "find the section on", "find section about", "find section on"]:
                if lower.startswith(pfx):
                    topic = task_instruction[len(pfx):].strip(" :.!?\"'")
                    break
            target_file = ""
            m = re.search(r"\b(?:in|of|from)\s+([a-zA-Z0-9_\-./\\]+\.[a-zA-Z0-9]+)\b", topic, re.I)
            if m:
                target_file = m.group(1).strip(" '\"")
                topic = topic[:m.start()].strip(" :.!?\"'")
            if not target_file and active_ctx:
                target_file = active_ctx.get_active_document() or ""
            target_file = target_file or "document"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Find section on '{topic}' in document",
                tool_name="filesystem",
                arguments={"action": "query", "path": target_file, "query": topic}
            ))
            return plan

        # Document Intelligence: Content Question Answering
        elif any(lower.startswith(pfx) for pfx in [
            "what does this document say about", "what does the document say about",
            "what does this file say about", "what does the file say about", "what does it say about"
        ]) or re.match(r"^what does\s+([a-zA-Z0-9_\-./\\]+\.[a-zA-Z0-9]+)\s+say about\s+(.*)", lower):
            m = re.match(r"^what does\s+([a-zA-Z0-9_\-./\\]+\.[a-zA-Z0-9]+)\s+say about\s+(.*)", task_instruction, re.I)
            if m:
                target_file = m.group(1).strip(" '\"")
                topic = m.group(2).strip(" :.!?\"'")
            else:
                topic = task_instruction
                for pfx in [
                    "what does this document say about", "what does the document say about",
                    "what does this file say about", "what does the file say about", "what does it say about"
                ]:
                    if lower.startswith(pfx):
                        topic = task_instruction[len(pfx):].strip(" :.!?\"'")
                        break
                target_file = active_ctx.get_active_document() if active_ctx else ""
            target_file = target_file or "document"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Query document regarding '{topic}'",
                tool_name="filesystem",
                arguments={"action": "query", "path": target_file, "query": topic}
            ))
            return plan

        # Document Summarization
        elif any(lower.startswith(pfx) for pfx in [
            "summarize file", "summarize document", "summarize pdf", "summarize this pdf",
            "summarize this document", "summarize this file", "summarize"
        ]):
            target_file = ""
            for pfx in [
                "summarize this pdf", "summarize this document", "summarize this file",
                "summarize file", "summarize document", "summarize pdf", "summarize"
            ]:
                if lower.startswith(pfx):
                    target_file = task_instruction[len(pfx):].strip(" :.!?\"'")
                    break
            if (not target_file or target_file.lower() in ["this file", "this pdf", "this document", "it"]) and active_ctx:
                target_file = active_ctx.get_active_document() or target_file
            target_file = target_file or "document"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Summarize document '{target_file}'",
                tool_name="filesystem",
                arguments={"action": "summarize", "path": target_file}
            ))
            return plan

        # Read Document / PDF
        elif any(lower.startswith(pfx) for pfx in [
            "read file", "read pdf", "read document", "open and read"
        ]):
            target_file = ""
            for pfx in ["read file", "read pdf", "read document", "open and read"]:
                if lower.startswith(pfx):
                    target_file = task_instruction[len(pfx):].strip(" :.!?\"'")
                    break
            if (not target_file or target_file.lower() in ["this file", "this pdf", "this document", "it"]) and active_ctx:
                target_file = active_ctx.get_active_document() or target_file
            target_file = target_file or "document"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Read document '{target_file}'",
                tool_name="filesystem",
                arguments={"action": "read", "path": target_file}
            ))
            return plan

        elif any(lower.startswith(pfx) for pfx in [
            "search web for", "search the web for", "search internet for", "search online for",
            "web search for", "web search", "google search for", "google for",
            "internet par search karo", "web par search karo", "google par search karo",
            "internet par dhoondo", "web par dhoondo", "search for"
        ]):
            query = task_instruction
            for pfx in [
                "search web for", "search the web for", "search internet for", "search online for",
                "web search for", "web search", "google search for", "google for",
                "internet par search karo", "web par search karo", "google par search karo",
                "internet par dhoondo", "web par dhoondo", "search for"
            ]:
                if lower.startswith(pfx):
                    query = task_instruction[len(pfx):].strip(" :.!?\"'")
                    break
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Search web for '{query}'",
                tool_name="web_search",
                arguments={"query": query}
            ))
            return plan

        elif any(tok in lower for tok in [
            "python version check karo", "check python version", "python version",
            "python status", "python ka version kya hai", "python check karo"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Check Python version and OS telemetry",
                tool_name="system_info",
                arguments={"metric": "os"}
            ))
            return plan

        elif any(tok in lower for tok in [
            "system memory", "check available system memory", "report cpu usage", "check memory",
            "cpu usage", "ram usage", "system info", "system status", "sysinfo",
            "disk space", "memory usage", "computer status", "ram kitna hai",
            "memory kitna hai", "cpu kaisa hai", "system ki jankari", "system telemetry",
            "system diagnostic", "सिस्टम स्टेटस बताओ", "रैम कितना है", "सीपीयू कितना है"
        ]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Retrieve local system diagnostic telemetry",
                tool_name="system_info",
                arguments={"metric": "all"}
            ))
            return plan

        elif "what is on my screen" in lower or "what is currently on my screen" in lower:
            plan.steps.append(PlanStep(
                step_id=1,
                description="Inspect desktop screen vision",
                tool_name="vision",
                arguments={"query": "Describe what is currently visible on the user's screen."}
            ))
            return plan

        # Live Weather Queries (Hinglish & English)
        elif any(tok in lower for tok in ["weather", "mausam", "मौसम", "temperature", "forecast", "barish", "rain in"]):
            city = ""
            for pfx in ["weather in", "weather of", "weather for", "temperature in", "temperature of", "temperature for", "mausam in"]:
                if pfx in lower:
                    city = task_instruction[lower.index(pfx) + len(pfx):].strip(" :.!?\"'")
                    break
            if not city:
                for sfx in ["ka mausam", "me mausam", "mein mausam", "weather"]:
                    if sfx in lower:
                        city = task_instruction[:lower.index(sfx)].strip(" :.!?\"'")
                        city = re.sub(r"^(aaj|bhai|today|tell me|check)\s+", "", city, flags=re.I).strip()
                        break
            if not city:
                city = "Delhi"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Fetch live weather for '{city}'",
                tool_name="weather",
                arguments={"city": city}
            ))
            return plan

        # Media & Master Volume Controls
        elif any(tok in lower for tok in ["volume up", "volume badhao", "awaz badhao", "sound badhao", "increase volume"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Increase master audio volume",
                tool_name="media_control",
                arguments={"action": "volume_up", "steps": 5}
            ))
            return plan

        elif any(tok in lower for tok in ["volume down", "volume kam karo", "awaz kam karo", "sound kam karo", "decrease volume"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Decrease master audio volume",
                tool_name="media_control",
                arguments={"action": "volume_down", "steps": 5}
            ))
            return plan

        elif any(tok in lower for tok in ["mute laptop", "mute audio", "mute sound", "mute speaker", "mute karo", "unmute karo", "toggle mute"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Toggle master audio mute",
                tool_name="media_control",
                arguments={"action": "mute"}
            ))
            return plan

        elif any(tok in lower for tok in ["pause music", "play music", "pause song", "play song", "gaana roko", "gaana chalao", "pause media"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Toggle media playback",
                tool_name="media_control",
                arguments={"action": "play_pause"}
            ))
            return plan

        elif any(tok in lower for tok in ["next track", "next song", "agla gaana", "skip track"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Skip to next media track",
                tool_name="media_control",
                arguments={"action": "next_track"}
            ))
            return plan

        # Countdown Timers & Alarms
        elif any(tok in lower for tok in ["set timer", "timer lagao", "timer set karo", "minute ka timer", "second ka timer"]):
            dur = 300
            m_min = re.search(r"(\d+)\s*(?:min|minute|minutes|m)\b", lower)
            m_sec = re.search(r"(\d+)\s*(?:sec|second|seconds|s)\b", lower)
            if m_min:
                dur = int(m_min.group(1)) * 60
            elif m_sec:
                dur = int(m_sec.group(1))
            label = "Timer"
            if "for" in lower:
                label = task_instruction[lower.rindex("for") + 3:].strip(" :.!?\"'") or "Timer"
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Set countdown timer for {dur}s",
                tool_name="timer",
                arguments={"action": "set", "duration_seconds": dur, "label": label}
            ))
            return plan

        elif any(tok in lower for tok in ["cancel timer", "timer cancel karo", "stop timer"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="Cancel active countdown timer",
                tool_name="timer",
                arguments={"action": "cancel"}
            ))
            return plan

        elif any(tok in lower for tok in ["list timers", "active timers", "timer check karo"]):
            plan.steps.append(PlanStep(
                step_id=1,
                description="List running countdown timers",
                tool_name="timer",
                arguments={"action": "list"}
            ))
            return plan

        # Complex multi-step task decomposition
        prompt = (
            f"You are the Task Planner for JARVIS. Break down the following user request into a minimal list of sequential steps.\n"
            f"Allowed tools: ['application', 'browser', 'filesystem', 'web_search', 'vision', 'computer', 'system_info', 'weather', 'media_control', 'timer']\n"
            f"User request: '{task_instruction}'\n\n"
            f"Return JSON strictly in this format:\n"
            f"[\n"
            f"  {{\"step_id\": 1, \"description\": \"...\", \"tool_name\": \"...\", \"arguments\": {{...}}}}\n"
            f"]"
        )

        resp = self.router.execute_call(
            role=ModelRole.FAST,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2
        )

        parsed_steps = self._parse_json_steps(resp.content)
        if parsed_steps:
            plan.steps = parsed_steps
        else:
            # Fallback single step
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Process request '{task_instruction}'",
                tool_name="system_info",
                arguments={"metric": "all"}
            ))

        self._audit.info(f"Generated plan with {len(plan.steps)} steps for task: '{task_instruction}'")
        return plan

    def _parse_json_steps(self, content: str) -> List[PlanStep]:
        """Safely extracts JSON step list from LLM output."""
        try:
            start = content.find("[")
            end = content.rfind("]")
            if start != -1 and end != -1:
                raw_json = content[start:end+1]
                data = json.loads(raw_json)
                steps = []
                for item in data:
                    steps.append(PlanStep(
                        step_id=item.get("step_id", len(steps)+1),
                        description=item.get("description", ""),
                        tool_name=item.get("tool_name", ""),
                        arguments=item.get("arguments", {})
                    ))
                return steps
        except Exception:
            pass
        return []
