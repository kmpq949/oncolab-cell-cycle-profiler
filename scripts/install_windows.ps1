# OncoLab Studio — Cell Cycle & Apoptosis Profiler (v0.1.0)
# Windows x64 Local Installation Script (PowerShell)
# Research Use Only (RUO) — Installs strictly locally without cloud telemetry.

$ErrorActionPreference = "Stop"

Write-Host "=== OncoLab Studio — Cell Cycle & Apoptosis Profiler v0.1.0 Installer ===" -ForegroundColor Cyan

# Check Python 3.11+
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    Write-Error "Python 3.11+ was not found on PATH. Install Python 3.11 or 3.12 (x64) first."
}
python --version

# Create local virtual environment
if (-not (Test-Path ".venv")) {
    Write-Host "Creating Python virtual environment (.venv)..." -ForegroundColor Yellow
    python -m venv .venv
}

Write-Host "Activating virtual environment and installing locked backend dependencies..." -ForegroundColor Yellow
& .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .

# Build frontend if Node.js is present and dist/ is missing
$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if ($npmCmd -and (-not (Test-Path "frontend\dist\index.html"))) {
    Write-Host "Building local React/TypeScript frontend bundle..." -ForegroundColor Yellow
    npm --prefix frontend ci
    npm --prefix frontend run build
} elseif (-not (Test-Path "frontend\dist\index.html")) {
    Write-Warning "Node.js/npm not found and frontend\dist\index.html is not pre-built. Install Node.js 20+ LTS to build the UI."
}

Write-Host "Installation complete. Run scripts\launch_windows.bat to start locally on http://127.0.0.1:8000" -ForegroundColor Green
