@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"

where python >nul 2>&1
if errorlevel 1 (
    set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
)

"%PYTHON%" hinsig_revize.py
pause
