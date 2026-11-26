@echo off
REM ==============================================================================
REM JARVIS Personal AI Assistant - Windows Batch Setup Script
REM ==============================================================================

echo ============================================================
echo        JARVIS Personal AI Assistant - Setup (Windows 11)
echo ============================================================

REM 1. Check Python
python --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python 3.11+ is required but not found in PATH.
    pause
    exit /b 1
)

echo [1/5] Python is available.

REM 2. Create Virtual Environment
if not exist "venv" (
    echo [2/5] Creating virtual environment in 'venv'...
    python -m venv venv
) else (
    echo [2/5] Virtual environment already exists.
)

call venv\Scripts\activate.bat

REM 3. Install Dependencies
echo [3/5] Installing dependencies...
python -m pip install --upgrade pip --quiet
python -m pip install -r requirements.txt --quiet

REM 4. Create .env if missing
if not exist ".env" (
    echo [4/5] Creating '.env' from '.env.example'...
    copy .env.example .env >nul
) else (
    echo [4/5] Existing '.env' found.
)

REM 5. Run Tests
echo [5/5] Running verification tests...
python main.py --test

if %ERRORLEVEL% EQU 0 (
    echo ============================================================
    echo   JARVIS Setup Complete!
    echo   Launch Desktop UI: python main.py
    echo   Launch Text Mode:  python main.py --text
    echo ============================================================
) else (
    echo [ERROR] Tests failed. Check data/logs/jarvis.log
)

pause
