@echo off
setlocal
set "UVICORN=C:\Users\pc\AppData\Local\Programs\Python\Python314\Scripts\uvicorn.exe"
"%UVICORN%" app.main:app --host 127.0.0.1 --port 8001
