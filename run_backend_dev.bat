@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
"C:\Users\pc\AppData\Local\Programs\Python\Python314\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8001
