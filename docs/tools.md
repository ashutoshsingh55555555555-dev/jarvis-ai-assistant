# JARVIS Personal Desktop AI Assistant - Tool Ecosystem & Reference

## 1. Tool Architecture

All JARVIS tools inherit from `BaseTool` (`tools/base_tool.py`) and are registered in `ToolRegistry` (`tools/tool_registry.py`).
Every tool defines:
- `name`: Unique string identifier
- `description`: LLM-readable summary
- `input_schema`: JSON schema specification
- `requires_confirmation`: Boolean or dynamic evaluation
- `validate_args(args)`: Defense against shell injections
- `execute(**kwargs)`: Returns standardized `ToolResult`

---

## 2. Standard Tool Catalog

### 2.1 Filesystem Tool (`filesystem`)
- **Actions**: `read`, `write`, `list`, `copy`, `move`, `delete`, `exists`
- **Sandbox**: Enforced by `PathGuard`. Only paths within `ALLOWED_DIRECTORIES` are accessible.
- **Safety**: Deletion moves files safely to Windows Recycle Bin via `send2trash`. Deletion requires user confirmation.
- **Example Usage**:
  ```json
  {
    "action": "write",
    "path": "data/notes.txt",
    "content": "Project roadmap notes"
  }
  ```

### 2.2 Application Tool (`application`)
- **Actions**: `launch`, `is_running`, `list_approved`
- **Allowlist**: Executable names must match `ALLOWED_APPS` (e.g. `chrome.exe`, `calc.exe`, `notepad.exe`).
- **Safety**: Runs as detached Windows process groups with no console inheritance. Raw paths or scripts are rejected.
- **Example Usage**:
  ```json
  {
    "action": "launch",
    "app_name": "calc.exe"
  }
  ```

### 2.3 Web Search Tool (`web_search`)
- **Actions**: Queries DuckDuckGo Instant Answer and web indexes.
- **Safety**: Treats all returned snippets as `UNTRUSTED_EXTERNAL_DATA` to prevent indirect prompt injection attacks.
- **Example Usage**:
  ```json
  {
    "query": "Python 3.11 pattern matching tutorial",
    "num_results": 3
  }
  ```

### 2.4 Browser Tool (`browser`)
- **Actions**: `open`, `navigate`, `read_content`, `search`
- **Safety**: Financial, banking, checkout, and password modification URLs are strictly blocked from automated interaction. Page text is scrubbed of HTML tags and wrapped as untrusted data.
- **Example Usage**:
  ```json
  {
    "action": "read_content",
    "url": "https://docs.python.org/3/"
  }
  ```

### 2.5 System Info Tool (`system_info`)
- **Metrics**: `all`, `cpu`, `memory`, `disk`, `battery`, `os`
- **Safety**: Read-only telemetry powered by `psutil` and `platform`.
- **Example Usage**:
  ```json
  {
    "metric": "all"
  }
  ```

### 2.6 Computer Control Tool (`computer`)
- **Actions**: `move_mouse`, `click`, `type_text`, `get_cursor_position`
- **Safety**: Enforces coordinate bounds checking, 100ms minimum rate-limiting, 200-character burst limit on typing, and aborts immediately if Emergency Stop is active.
- **Example Usage**:
  ```json
  {
    "action": "move_mouse",
    "x": 500,
    "y": 400
  }
  ```

### 2.7 Screen Vision Tool (`vision`)
- **Actions**: Captures desktop screen via `ImageGrab` and analyzes layout, controls, and active windows using Groq vision models.
- **Safety**: Requires `VISION_ENABLED=true` in settings; suspended when Privacy Mode is enabled.

---

## 3. How to Add a New Tool

To extend JARVIS with a custom tool:

1. Create a new file in `tools/custom_tool.py`:
   ```python
   from tools.base_tool import BaseTool, ToolResult

   class CustomTool(BaseTool):
       name = "custom_tool"
       description = "Performs specialized calculations or integrations."
       input_schema = {
           "type": "object",
           "properties": {
               "value": {"type": "string", "description": "Input value"}
           },
           "required": ["value"]
       }
       requires_confirmation = False

       def execute(self, **kwargs) -> ToolResult:
           val = kwargs.get("value")
           return ToolResult(success=True, data=f"Processed: {val}")
   ```

2. Register the tool in `core/assistant.py`:
   ```python
   from tools.custom_tool import CustomTool
   self.tool_registry.register_tool(CustomTool())
   ```

3. Add corresponding unit tests in `tests/test_tools.py`.
