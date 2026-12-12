@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul

set "PYTHON=python"
where python >nul 2>&1
if errorlevel 1 (
    set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
    if not exist "%PYTHON%" (
        echo Python was not found. Install Python or add it to PATH.
        pause
        exit /b 1
    )
)

"%PYTHON%" -m PyInstaller trivago_bot.spec
if errorlevel 1 (
    echo The build failed.
    pause
    exit /b 1
)

if exist credentials.json copy /Y credentials.json dist\TrivagoBot\ >nul
if exist db_config.json copy /Y db_config.json dist\TrivagoBot\ >nul
if exist email_config.json copy /Y email_config.json dist\TrivagoBot\ >nul
if exist etkinlikler.json copy /Y etkinlikler.json dist\TrivagoBot\ >nul

echo.
echo Build complete:
echo   dist\TrivagoBot\TrivagoBot.exe
echo.
pause
