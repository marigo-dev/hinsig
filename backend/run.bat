@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8001
    exit /b %ERRORLEVEL%
)

where python >nul 2>&1
if not errorlevel 1 (
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
    exit /b %ERRORLEVEL%
)

where py >nul 2>&1
if not errorlevel 1 (
    py -m uvicorn app.main:app --host 127.0.0.1 --port 8001
    exit /b %ERRORLEVEL%
)

echo Python was not found. Install Python 3.11 or newer and try again.
exit /b 1
