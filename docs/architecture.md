# JARVIS Personal Desktop AI Assistant - Architecture Specification

## 1. Architectural Overview

JARVIS is built as a **local-first, modular, secure Personal Desktop AI Assistant** designed specifically for Windows 11. It operates with strict zero-trust boundaries: LLM outputs and external web content are treated as untrusted data that must pass through rigorous permission and validation layers before executing any action.

### High-Level Flow Diagram

```mermaid
flowchart TD
    User([User: Voice / Text]) --> InputProcessor[Input Processor & Intent Detector]
    InputProcessor --> SafetyCheck{Safety & Injection Check}
    SafetyCheck -- Blocked --> Flagged[Security Violation Alert & Audit Log]
    SafetyCheck -- Approved --> AIBrain[AI Brain & Model Router]

    AIBrain --> IntentType{Intent Type}
    IntentType -- CHAT / QUESTION --> DirectResponse[Conversational Reasoning]
    IntentType -- TASK / AUTOMATION --> Planner[Task Planner]

    Planner --> Steps[Plan Steps Generation]
    Steps --> PlanExecutor[Plan Executor]

    PlanExecutor --> EmergencyStopCheck{Emergency Stop Active?}
    EmergencyStopCheck -- Yes --> HaltPlan[Halt Plan Immediately]
    EmergencyStopCheck -- No --> ToolRegistry[Tool Registry]

    ToolRegistry --> SecurityGate{Permission & Path Sandbox}
    SecurityGate -- Denied / Unconfirmed --> StopStep[Halt Execution Safe Recovery]
    SecurityGate -- Approved --> Tools[(Tools: Filesystem, Apps, Search, Browser, Computer, Vision)]

    Tools --> UntrustedWrap[Untrusted Content Boundary Wrapping]
    UntrustedWrap --> MemoryAudit[Memory Storage & Structured Audit Log]
    DirectResponse --> MemoryAudit

    MemoryAudit --> FinalResponse[Final Response Formatter]
    FinalResponse --> UIOutput[Desktop HUD UI & Audio TTS]
```

---

## 2. Core Subsystems

### 2.1 AI Brain & Intent Detector (`core/brain.py`)
- Distinguishes user intent into 5 discrete categories:
  - `CHAT`: Informal conversation without tool usage.
  - `QUESTION`: Factual or knowledge queries answered via general reasoning.
  - `TASK`: Local automation requiring multi-step execution.
  - `AUTOMATION`: Direct single-action hardware or software commands.
  - `DANGEROUS_ACTION`: Destructive requests blocked categorically.
- Context injection: Preserves rolling multi-turn conversation history with token-budgeting.
- System prompt adherence: Strict truthfulness, zero hallucination of tool results, configuration fidelity.

### 2.2 Model Router (`core/router.py`)
- Supports decoupled roles:
  - `GENERAL_MODEL`: In-depth reasoning and synthesis.
  - `FAST_MODEL`: Low-latency intent classification and fast routing.
  - `VISION_MODEL`: Multimodal screen understanding.
  - `EMBEDDING_MODEL`: Local vector similarity.
- Deterministic routing: Models are never silently swapped.
- Explicit fallback: If the primary cloud provider is unreachable or unconfigured, the event is recorded in the audit log, a user notice is prepended to the reply, and the assistant uses the explicitly configured offline fallback (`local:local-default`).

### 2.3 Task Planner & Executor (`core/planner.py`, `core/executor.py`)
- Deconstructs high-level instructions into ordered `PlanStep` sequences.
- Step-by-step verification:
  1. Validate tool exists and matches schema.
  2. Validate arguments against shell injection.
  3. Check permission and confirmation policies.
  4. Execute tool under timeout and rate limits.
  5. Validate result.
- **Fail-Safe Rule**: If any critical step fails, remaining steps are marked `SKIPPED`. Execution never continues blindly after a failure.

### 2.4 Security Subsystem (`security/`)
- **Least Privilege**: Arbitrary shell/code execution is disabled by default.
- **PathGuard (`security/path_guard.py`)**: Canonical path resolution, preventing path traversal (`..`), symlink escapes, and blocking Windows system directories (`C:\Windows`, `C:\Program Files`, AppData root).
- **CommandValidator (`security/command_validator.py`)**: Enforces allowlists on application executables (`ALLOWED_APPS`), scans for command chaining tokens (`;`, `&&`, `|`), and blocks shell binaries (`powershell.exe`, `cmd.exe`).
- **PermissionManager (`security/permission_manager.py`)**: Four risk tiers: `SAFE`, `LOW_RISK`, `HIGH_RISK`, `CRITICAL`.
- **EmergencyStop (`security/emergency_stop.py`)**: Thread-safe singleton triggered via ESC key, GUI button, or voice phrase ("Jarvis stop"). Halts active tasks independently of the LLM.
- **AuditLogger (`security/audit_logger.py`)**: Immutable JSONL log recording every tool invocation, action, target, duration, status, and error, with automatic secret masking.

### 2.5 Memory Subsystem (`memory/`)
- **Short-Term Memory (`memory/short_term.py`)**: Active conversation window with turn budgeting.
- **Long-Term Memory (`memory/long_term.py`)**: Persistent facts stored in `data/memory/long_term.json`. Sensitive data patterns (passwords, tokens, banking numbers) are strictly blocked from being saved.
- **Vector Store (`memory/vector_store.py`)**: Local cosine similarity database using deterministic hash projection or sentence transformers.

### 2.6 Voice Subsystem (`voice/`)
- Native Windows 11 SAPI speech synthesis via `voice/text_to_speech.py` with zero external pip package dependencies required.
- Speech-to-Text abstraction in `voice/speech_to_text.py`.
- Wake word detector (`voice/wake_word.py`) supporting "Hey Jarvis" or custom wake phrases.
- Privacy first: Continuous cloud audio streaming is strictly disallowed.

### 2.7 Screen Vision (`vision/`)
- Native screen capture using Pillow (`PIL.ImageGrab`) on Windows 11.
- Multimodal analysis via Groq vision models.
- Gated behind `VISION_ENABLED=false` by default.
- Privacy Mode completely suspends cloud screen uploads.

### 2.8 Desktop UI (`ui/`)
- Original dark-themed HUD (`#050811`, `#00f0ff`, `#38bdf8`) developed in native Tkinter/ttk.
- Live status pills (Model, Security Policy, Mic, Vision, Memory).
- Color-coded chat view with interactive confirmation prompts.
- Prominent Emergency Stop button bound globally to `[ESC]`.
