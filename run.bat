@echo off
setlocal
cd /d "%~dp0"

rem Own .venv first, then the one of TDitbam-Streamer-Suite (it already has PySide6).
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%~dp0TDitbam-Streamer-Suite\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%~dp0..\TDitbam-Streamer-Suite\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Python environment not found. See README.md for the setup.
    pause
    exit /b 1
)

rem The AI may be changing the files of this folder right now. So start what is committed in "main", from a copy in
rem the folder .run. "run.bat --here" starts the files as they are.
if /i "%~1"=="--here" (
    shift
    goto here
)
set "GIT="
for /f "delims=" %%g in ('where git 2^>nul') do if not defined GIT set "GIT=%%g"
if not defined GIT for /d %%d in ("%LOCALAPPDATA%\GitHubDesktop\app-*") do if exist "%%d\resources\app\git\cmd\git.exe" set "GIT=%%d\resources\app\git\cmd\git.exe"
if not defined GIT goto here
set "NEWEST="
for /f "delims=" %%c in ('call "%GIT%" rev-parse --short main 2^>nul') do set "NEWEST=%%c"
if not defined NEWEST goto here
set "RUN=%~dp0.run\%NEWEST%"
if not exist "%RUN%\ready" (
    md "%RUN%" 2>nul
    "%GIT%" archive --format=tar -o "%~dp0.run\main.tar" main
    if errorlevel 1 goto here
    "%SystemRoot%\System32\tar.exe" -xf "%~dp0.run\main.tar" -C "%RUN%"
    if errorlevel 1 goto here
    echo ok>"%RUN%\ready"
)
echo Starting the newest version from main (%NEWEST%)
cd /d "%RUN%"

:here
"%PY%" main.py %1 %2 %3 %4 %5
if errorlevel 1 pause
