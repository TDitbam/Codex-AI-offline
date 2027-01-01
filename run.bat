@echo off
setlocal
cd /d "%~dp0"

rem Own .venv first, then the one of TDitbam-Streamer-Suite (it already has PySide6).
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=TDitbam-Streamer-Suite\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Python environment not found. See README.md for the setup.
    pause
    exit /b 1
)
"%PY%" main.py %*
if errorlevel 1 pause
