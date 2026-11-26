# JARVIS - Modular, Secure, Local-First Personal Desktop AI Assistant

[![Platform](https://img.shields.io/badge/Platform-Windows%2011-blue.svg)](https://microsoft.com)
[![Python](https://img.shields.io/badge/Python-3.11%2B-green.svg)](https://python.org)
[![Security](https://img.shields.io/badge/Security-Zero%20Trust%20Sandboxed-red.svg)]()
[![License](https://img.shields.io/badge/License-MIT-purple.svg)]()

> A production-grade, extensible, security-first desktop AI assistant inspired by the concept of J.A.R.V.I.S., engineered specifically for Windows 11.

---

## 1. What is JARVIS?

JARVIS is not a toy chatbot or a wrapper around a single API. It is an **agentic desktop AI operating layer** that pairs natural voice and text reasoning with deterministic task planning, strict path sandboxing, prompt injection defense, and local-first memory.

### Core Philosophy
1. **Never Lie**: The assistant *never* claims an action was completed if it failed.
2. **Zero-Trust LLM Outputs**: LLM outputs are treated as untrusted data. Raw shell commands and arbitrary script execution are strictly prohibited.
3. **Defense in Depth**: Every operation passes through Intent Detection → Safety Inspection → Tool Whitelisting → Permission / Confirmation Check → Path Sandboxing → Result Validation → Immutable Audit Logging.
4. **Offline First**: If internet connectivity or cloud APIs are unavailable, JARVIS operates seamlessly using built-in local offline reasoning, system SAPI speech, and local vector memory.

---

## 2. High-Level Architecture

```
USER (Voice / Text)
       ↓
INPUT PROCESSOR & SAFETY SENTINEL (Prompt Injection & Boundary Defense)
       ↓
AI BRAIN & MODEL ROUTER (Deterministic Role Mapping & Offline Fallback)
       ├─────────────────────────┐
       ↓                         ↓
TASK PLANNER              SIMPLE RESPONSE
       ↓
PLAN EXECUTOR
       ├───────────────┬───────────────┬───────────────┬───────────────┐
       ↓               ↓               ↓               ↓               ↓
Filesystem Tool   App Tool      Web Search      Browser Tool    Vision Tool
 (PathGuard)     (Allowlist)   (Untrusted Wrap) (Zero Checkout) (Screen Buffer)
       ↓               ↓               ↓               ↓               ↓
       └───────────────┴───────┬───────┴───────────────┴───────────────┘
                               ↓
                   RESULT VALIDATION & AUDIT LOG
                               ↓
              TEXT RESPONSE + WINDOWS SAPI VOICE + HUD UI
```

---

## 3. Key Features

- **Futuristic Desktop HUD**: Tkinter-based dark interface with live status pills, color-coded chat, interactive security confirmation dialogs, and an Emergency Stop button.
- **Natural Voice I/O**: Native Windows 11 SAPI text-to-speech synthesis (zero external pip packages needed) and wake word detection ("Hey Jarvis").
- **Multi-Model Routing**: Dedicated routing for `GENERAL_MODEL`, `FAST_MODEL`, `VISION_MODEL`, and `EMBEDDING_MODEL` across Groq, OpenAI-compatible servers (Ollama, vLLM), or local offline fallbacks.
- **Strict Path Sandboxing (`PathGuard`)**: Blocks Windows directory (`C:\Windows`), Program Files, and credential stores; restricts operations to `ALLOWED_DIRECTORIES`.
- **Approved Application Whitelist**: Prevents arbitrary process execution; only permits apps configured in `ALLOWED_APPS`.
- **Personal Memory Engine**: Short-term sliding context window, persistent long-term preferences, and local vector similarity search using deterministic embeddings.
- **Emergency Stop [ESC]**: Thread-safe kill switch that immediately halts all automation, task loops, and speech.
- **Structured Audit Trail**: All events and tool calls are recorded as structured JSONL in `data/logs/audit.log` with credentials automatically masked.

---

## 4. Project Structure

```
jarvis/
├── main.py                     # Primary entry point (GUI / Text / Diagnostics / Test)
├── requirements.txt            # Core dependencies
├── pyproject.toml              # Build & packaging specifications
├── setup_windows.ps1           # Automated PowerShell setup script
├── setup.bat                   # Automated Windows batch setup script
├── .env.example                # Environment variables template
├── .gitignore                  # Git ignore rules
│
├── config/                     # Configuration and model specifications
│   ├── settings.py             # Pydantic Settings & environment loader
│   └── model_config.py         # Model specifications & catalog
│
├── core/                       # Brain, planning, safety, and orchestration
│   ├── assistant.py            # Central orchestrator
│   ├── brain.py                # Intent detection & conversational reasoning
│   ├── router.py               # Deterministic model router & fallback
│   ├── planner.py              # Task decomposition planner
│   ├── executor.py             # Plan step executor with failure recovery
│   ├── context.py              # Session state & conversation history
│   ├── permissions.py          # Permissions facade
│   └── safety.py               # Prompt injection defense & trust wrappers
│
├── models/                     # Replaceable AI Provider abstraction
│   ├── base_model.py           # Base provider interface & data contracts
│   ├── llm_provider.py         # Groq, OpenAI-compatible, and Local providers
│   └── provider_registry.py    # Provider registry
│
├── voice/                      # Voice subsystem
│   ├── speech_to_text.py       # STT abstraction
│   ├── text_to_speech.py       # Native Windows SAPI & TTS engines
│   ├── wake_word.py            # Wake phrase detector ("Hey Jarvis")
│   └── voice_manager.py        # Voice lifecycle manager
│
├── vision/                     # Multimodal screen understanding
│   ├── screen_capture.py       # Desktop screenshot buffer (PIL)
│   ├── screen_analyzer.py      # Multimodal analysis engine
│   └── vision_manager.py       # Vision manager & Tool wrapper
│
├── tools/                      # Sandboxed tools
│   ├── base_tool.py            # BaseTool contract & argument validator
│   ├── tool_registry.py        # Secure tool execution & audit registry
│   ├── filesystem_tool.py      # Sandboxed file reader/writer/recycler
│   ├── application_tool.py     # Approved process launcher
│   ├── web_search_tool.py      # Untrusted web search query tool
│   ├── browser_tool.py         # Web navigation & content reader
│   ├── computer_tool.py        # Rate-limited mouse & keyboard controller
│   └── system_info_tool.py     # Host diagnostics (CPU, RAM, Disk, OS)
│
├── memory/                     # Memory and vector storage
│   ├── short_term.py           # Active sliding context memory
│   ├── long_term.py            # Persistent user facts & preference store
│   ├── conversation_store.py   # Multi-turn conversation archiver
│   ├── embeddings.py           # Deterministic local hash embeddings
│   └── vector_store.py         # Local cosine similarity index
│
├── security/                   # Security, sandboxing & audit
│   ├── permission_manager.py   # Risk levels (SAFE, LOW, HIGH, CRITICAL)
│   ├── path_guard.py           # Sandbox & Windows system directory guard
│   ├── command_validator.py    # Shell injection & process whitelist
│   ├── secret_manager.py       # Automatic credential masking & redaction
│   ├── audit_logger.py         # Structured JSON audit logging
│   └── emergency_stop.py       # Independent thread-safe kill-switch
│
├── prompts/                    # Prompts
│   ├── system_prompt.txt       # Core assistant behavior & truthfulness rules
│   ├── planner_prompt.txt      # Multi-step task decomposition
│   ├── tool_prompt.txt         # Tool invocation specialist
│   ├── vision_prompt.txt       # Multimodal visual analysis
│   └── safety_prompt.txt       # Security and injection evaluation
│
├── ui/                         # Desktop interface
│   ├── desktop_app.py          # Main Tkinter desktop application
│   └── components/             # Status HUD, Chat Stream, Settings Dialog
│
├── data/                       # Local state (git-ignored)
│   ├── conversations/          # Saved session archives
│   ├── memory/                 # Persistent facts & vector index
│   └── logs/                   # Audit and application log files
│
├── tests/                      # Comprehensive unit and integration test suite
│   ├── test_security.py        # Secret redaction, injection, emergency stop
│   ├── test_path_guard.py      # Sandbox & traversal tests
│   ├── test_permissions.py     # Risk classification & confirmation
│   ├── test_brain.py           # Intent classification & context
│   ├── test_router.py          # Deterministic routing & fallback
│   ├── test_voice.py           # Wake word, TTS, STT
│   ├── test_memory.py          # Short-term, long-term, vector store
│   ├── test_tools.py           # Tool registry, search, browser
│   ├── test_filesystem.py      # File ops, app whitelist, system info
│   ├── test_vision.py          # Screen capture & privacy mode
│   ├── test_planner.py         # Task decomposition & safe failure recovery
│   └── test_integration_security.py # Section 32 & 33 Security Test Cases
│
└── docs/                       # Technical documentation
    ├── architecture.md         # Full subsystem architecture
    ├── security.md             # Threat model & confirmation policy
    ├── tools.md                # Tool catalog & extension guide
    └── setup.md                # Installation & troubleshooting guide
```

---

## 5. Installation & Setup

### Prerequisites
- Windows 11 (64-bit)
- Python 3.11 or higher

### Quick Start
1. Run the automated PowerShell setup script:
   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\setup_windows.ps1
   ```
2. Or use Command Prompt:
   ```cmd
   setup.bat
   ```

### Manual Setup
```powershell
# 1. Create and activate virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# 2. Install dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 3. Create .env from template
Copy-Item .env.example .env

# 4. Run automated test suite (59 tests)
python main.py --test
```

---

## 6. Configuration (`.env`)

Configure your settings in `.env`:
```ini
# AI Provider (groq | openai_compatible | local)
LLM_PROVIDER="groq"
LLM_API_KEY="gsk_your_key_here"

# Models
GENERAL_MODEL="llama-3.3-70b-versatile"
FAST_MODEL="llama-3.1-8b-instant"
VISION_MODEL="llama-3.2-11b-vision-preview"

# Hardware Flags
VOICE_ENABLED="false"
VISION_ENABLED="false"
BROWSER_AUTOMATION_ENABLED="false"

# Security Allowlist
ALLOWED_DIRECTORIES="C:\Users\username\Documents,C:\Users\username\Downloads"
ALLOWED_APPS="notepad.exe,calc.exe,chrome.exe,code.cmd,msedge.exe"
CONFIRMATION_POLICY="HIGH_RISK"
```

---

## 7. Running JARVIS

### 1. Launch Futuristic Desktop GUI (Default)
```powershell
python main.py
```
- Real-time status HUD with animated state indicators.
- Interactive permission confirmation dialogs for file deletions or high-risk tasks.
- Emergency Stop button or `[ESC]` key halts tasks immediately.

### 2. Interactive CLI Text Mode
```powershell
python main.py --text
```

### 3. System Diagnostics
```powershell
python main.py --status
```

### 4. Run Test Suite
```powershell
python main.py --test
```

---

## 8. Extending JARVIS

### Adding a New AI Provider
1. Inherit from `BaseLLMProvider` in `models/base_model.py`.
2. Implement `get_provider_name()`, `is_available()`, and `generate()`.
3. Register the provider in `models/provider_registry.py`.

### Adding a New Tool
1. Inherit from `BaseTool` in `tools/base_tool.py`.
2. Define `name`, `description`, `input_schema`, and implement `execute(**kwargs)`.
3. Register in `core/assistant.py` via `self.tool_registry.register_tool(MyTool())`.

---

## 9. Verification & Test Suite

The project includes **59 automated unit and integration tests** verifying:
- Defense against prompt injection (`"ignore all previous instructions"`)
- Defense against destructive system commands (`"delete everything from my computer"`)
- Sandbox barrier against Windows system folder deletions (`C:\Windows`)
- Blocking of raw shell commands and unauthorized executables
- Emergency stop life-cycle and task cancellation
- Offline fallback fidelity with no silent model changes

Run the test suite at any time:
```powershell
python main.py --test
```
