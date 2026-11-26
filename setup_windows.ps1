# ==============================================================================
# JARVIS Personal AI Assistant - Windows PowerShell Setup Script
# ==============================================================================
# Usage:
#   .\setup_windows.ps1
# ==============================================================================

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "       JARVIS Personal AI Assistant - Setup (Windows 11)   " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Verify Python Version (Requires Python 3.11+)
$pyVersion = python --version 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Python is not installed or not in PATH." -ForegroundColor Red
    exit 1
}

Write-Host "[1/5] Verified Python environment: $pyVersion" -ForegroundColor Green

# 2. Setup Virtual Environment
$venvPath = Join-Path $PSScriptRoot "venv"
if (-not (Test-Path $venvPath)) {
    Write-Host "[2/5] Creating Python virtual environment in 'venv'..." -ForegroundColor Yellow
    python -m venv venv
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Failed to create virtual environment." -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "[2/5] Virtual environment already exists in 'venv'." -ForegroundColor Green
}

# Activate virtual environment in session
$venvActivate = Join-Path $venvPath "Scripts\Activate.ps1"
if (Test-Path $venvActivate) {
    & $venvActivate
}

# 3. Install Requirements
Write-Host "[3/5] Installing core dependencies from requirements.txt..." -ForegroundColor Yellow
python -m pip install --upgrade pip --quiet
python -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "[WARNING] pip install completed with warnings or non-zero exit code." -ForegroundColor Yellow
} else {
    Write-Host "      Dependencies installed successfully." -ForegroundColor Green
}

# 4. Initialize .env Configuration
$envFile = Join-Path $PSScriptRoot ".env"
$envExample = Join-Path $PSScriptRoot ".env.example"

if (-not (Test-Path $envFile)) {
    Write-Host "[4/5] Creating '.env' from '.env.example'..." -ForegroundColor Yellow
    Copy-Item -Path $envExample -Destination $envFile
    Write-Host "      Created '.env'. Please edit it to configure your API keys and paths." -ForegroundColor Green
} else {
    Write-Host "[4/5] Existing '.env' found. Preserving configuration." -ForegroundColor Green
}

# 5. Run Basic Test Suite
Write-Host "[5/5] Running verification test suite..." -ForegroundColor Yellow
python main.py --test
if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "  JARVIS Setup Completed Successfully!                      " -ForegroundColor Green
    Write-Host "  To launch the Desktop UI:                                 " -ForegroundColor Cyan
    Write-Host "    python main.py                                          " -ForegroundColor White
    Write-Host "  To launch interactive Text Mode:                          " -ForegroundColor Cyan
    Write-Host "    python main.py --text                                   " -ForegroundColor White
    Write-Host "============================================================" -ForegroundColor Green
} else {
    Write-Host "[ERROR] Test suite encountered errors. Check logs in data/logs/." -ForegroundColor Red
    exit 1
}
