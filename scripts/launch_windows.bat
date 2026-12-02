@echo off
setlocal
REM OncoLab Studio — Cell Cycle & Apoptosis Profiler (v0.1.0)
REM Research Use Only — Localhost-only binding (127.0.0.1)

set ONCOLAB_HOST=127.0.0.1
if "%ONCOLAB_PORT%"=="" set ONCOLAB_PORT=8000

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Please run: powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
    pause
    exit /b 1
)

echo Starting OncoLab Studio — Cell Cycle ^& Apoptosis Profiler on http://%ONCOLAB_HOST%:%ONCOLAB_PORT% ...
start "" "http://%ONCOLAB_HOST%:%ONCOLAB_PORT%"
".venv\Scripts\python.exe" -m backend.api.main
endlocal
