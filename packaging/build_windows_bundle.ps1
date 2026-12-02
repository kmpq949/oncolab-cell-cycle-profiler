# OncoLab Studio — Cell Cycle & Apoptosis Profiler (v0.3.0)
# Standalone Windows x64 Bundle Builder (PyInstaller + Built React SPA)
# Research Use Only (RUO)

$ErrorActionPreference = "Stop"

Write-Host "=== Building Standalone Windows x64 Package for OncoLab Studio v0.3.0 ===" -ForegroundColor Cyan

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "Building React/TypeScript frontend bundle..." -ForegroundColor Yellow
    npm --prefix frontend ci
    npm --prefix frontend run build
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
}

& .\.venv\Scripts\Activate.ps1
pip install -e . pyinstaller

Write-Host "Running PyInstaller with packaging\oncolab_profiler.spec..." -ForegroundColor Yellow
pyinstaller --noconfirm --clean packaging\oncolab_profiler.spec

Write-Host "Standalone Windows bundle built under dist\OncoLabCellCycleProfiler\" -ForegroundColor Green
