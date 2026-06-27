$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Logs = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

$LocalPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python314\python.exe"
if (Test-Path $LocalPython) {
    $Python = $LocalPython
} else {
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCmd) {
        $Python = $pythonCmd.Source
    } else {
        $Python = $LocalPython
    }
}

if (!(Test-Path $Python)) {
    Write-Host "Python bulunamadi: $Python" -ForegroundColor Red
    exit 1
}

$npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (!$npmCmd) {
    $npmCmd = Get-Command npm -ErrorAction SilentlyContinue
}
if (!$npmCmd) {
    Write-Host "npm bulunamadi. Node.js kurulu olmali." -ForegroundColor Red
    exit 1
}

Write-Host "Eski SaaS servisleri durduruluyor..."
function Get-ListeningPids($Port) {
    netstat -ano |
        Select-String "[:.]$Port\s+.*LISTENING\s+(\d+)$" |
        ForEach-Object { [int]$_.Matches[0].Groups[1].Value } |
        Select-Object -Unique
}

foreach ($port in @(8000, 3000)) {
    foreach ($procId in Get-ListeningPids $port) {
        try { & taskkill.exe /PID $procId /T /F | Out-Null } catch {}
    }
}
Start-Sleep -Seconds 1

$BackendLog = Join-Path $Logs "backend.log"
$FrontendLog = Join-Path $Logs "frontend.log"
Remove-Item $BackendLog, $FrontendLog -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $Logs "backend.pid"), (Join-Path $Logs "frontend.pid") -Force -ErrorAction SilentlyContinue

$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"

Write-Host "Backend baslatiliyor: http://127.0.0.1:8000"
$backendBat = Join-Path $Root "run_backend_dev.bat"
$backend = Start-Process -FilePath "cmd.exe" -ArgumentList @("/k", "`"$backendBat`"") -WorkingDirectory $Root -WindowStyle Minimized -PassThru
$backend.Id | Set-Content -Encoding ASCII (Join-Path $Logs "backend.pid")

Write-Host "Frontend baslatiliyor: http://127.0.0.1:3000"
$frontendBat = Join-Path $Root "run_frontend_dev.bat"
$frontend = Start-Process -FilePath "cmd.exe" -ArgumentList @("/k", "`"$frontendBat`"") -WorkingDirectory $Root -WindowStyle Minimized -PassThru
$frontend.Id | Set-Content -Encoding ASCII (Join-Path $Logs "frontend.pid")

function Test-Url($Url, $TimeoutSec) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec $TimeoutSec
        return $response.StatusCode -eq 200
    } catch {
        return $false
    }
}

Write-Host "Servislerin hazir olmasi bekleniyor..."
$backendOk = $false
$frontendOk = $false
for ($i = 0; $i -lt 30; $i++) {
    if (!$backendOk) { $backendOk = Test-Url "http://127.0.0.1:8000/health" 2 }
    if (!$frontendOk) { $frontendOk = Test-Url "http://127.0.0.1:3000" 2 }
    if ($backendOk -and $frontendOk) { break }
    Start-Sleep -Seconds 1
}

Write-Host ""
if ($backendOk) {
    Write-Host "Backend : OK" -ForegroundColor Green
} else {
    Write-Host "Backend : HATA - acilan Backend penceresine bak" -ForegroundColor Red
}

if ($frontendOk) {
    Write-Host "Frontend: OK" -ForegroundColor Green
} else {
    Write-Host "Frontend: HATA - acilan Frontend penceresine bak" -ForegroundColor Red
}

Write-Host ""
Write-Host "Panel   : http://127.0.0.1:3000"
Write-Host "API docs: http://127.0.0.1:8000/docs"
Write-Host ""
Write-Host "Kapatmak icin: stop_saas.bat"
