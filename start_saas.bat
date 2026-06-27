@echo off
chcp 65001 >nul
set "ROOT=%~dp0"
set "UVICORN=C:\Users\pc\AppData\Local\Programs\Python\Python314\Scripts\uvicorn.exe"

echo Hinsig SaaS baslatiliyor...
echo.

echo Backend penceresi aciliyor: http://127.0.0.1:8001
start "Hinsig Backend" /D "%ROOT%backend" cmd /k ""%UVICORN%" app.main:app --host 127.0.0.1 --port 8001"

echo Frontend penceresi aciliyor: http://127.0.0.1:3001
start "Hinsig Frontend" /D "%ROOT%frontend" cmd /k "npm run dev"

echo.
echo 5 saniye bekleniyor...
timeout /t 5 /nobreak >nul

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "try { $b=(Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8001/health' -TimeoutSec 5).StatusCode } catch { $b='HATA' }; " ^
  "try { $f=(Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3001' -TimeoutSec 10).StatusCode } catch { $f='HATA' }; " ^
  "Write-Host ('Backend : ' + $b); Write-Host ('Frontend: ' + $f); " ^
  "Write-Host ''; Write-Host 'Panel   : http://127.0.0.1:3001'; Write-Host 'API docs: http://127.0.0.1:8001/docs';"

echo.
echo Acilan Backend ve Frontend pencerelerini kapatana kadar servisler calisir.
pause
