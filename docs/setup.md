# JARVIS Personal Desktop AI Assistant - Setup & Installation Guide

## 1. Prerequisites
- **Operating System**: Windows 11 (64-bit)
- **Python**: Version 3.11 or higher
- **PowerShell**: PowerShell 5.1 or PowerShell 7+ (Standard on Windows 11)

---

## 2. Automated Quick Setup

### Option A: Using PowerShell (Recommended)
Open PowerShell in the `jarvis/` directory and execute:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\setup_windows.ps1
```

### Option B: Using Windows Command Prompt / Batch
Double-click `setup.bat` or run in cmd:
```cmd
setup.bat
```

Both setup scripts will:
1. Validate Python 3.11+
2. Create and activate a Python virtual environment (`venv/`)
3. Install dependencies from `requirements.txt`
4. Copy `.env.example` to `.env` if not present
5. Run the 59-test verification suite automatically

---

## 3. Manual Step-by-Step Installation

### Step 1: Create Virtual Environment
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### Step 2: Install Dependencies
```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Step 3: Configure Environment Variables
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
Open `.env` in your editor and configure your preferences:
- `LLM_PROVIDER`: `groq` (default) or `openai_compatible` or `local`
- `LLM_API_KEY`: Your provider API key (e.g. `gsk_...`)
- `ALLOWED_DIRECTORIES`: Comma-separated paths you permit JARVIS to read/write
- `ALLOWED_APPS`: Approved executables (e.g. `calc.exe,chrome.exe,notepad.exe`)

### Step 4: Verify Installation
Run the complete unit and integration test suite:
```powershell
python main.py --test
```
You should see:
```
Ran 59 tests in ~2.3s
OK
```

---

## 4. Running the Assistant

### Launch Futuristic Desktop GUI (Default)
```powershell
python main.py
```
Or explicitly:
```powershell
python main.py --gui
```

### Launch Interactive Text Console
```powershell
python main.py --text
```

### View System Diagnostics
```powershell
python main.py --status
```

---

## 5. Troubleshooting & FAQ

### Issue: PowerShell scripts cannot be loaded (`ExecutionPolicy`)
**Solution**: Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` before executing `setup_windows.ps1`.

### Issue: SAPI speech synthesis is quiet or silent
**Solution**: Ensure your Windows default audio output device is enabled and not muted. SAPI speech is native to Windows 11 and requires no internet connection.

### Issue: Missing API Key warning
**Solution**: If no `LLM_API_KEY` is configured, JARVIS automatically engages the local offline model provider (`local-default`). You can still chat, test, execute safe filesystem/application commands, and run full diagnostics offline!
