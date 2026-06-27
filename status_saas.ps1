Write-Host "Port durumu:"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Logs = Join-Path $Root "logs"

foreach ($name in @("backend", "frontend")) {
    $pidFile = Join-Path $Logs "$name.pid"
    if (Test-Path $pidFile) {
        $procId = [int](Get-Content $pidFile -Raw)
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Host "$name PID=$procId Process=$($proc.ProcessName)"
        } else {
            Write-Host "$name PID=$procId calismiyor"
        }
    }
}

function Get-ListeningLines($Port) {
    netstat -ano | Select-String "[:.]$Port\s+.*LISTENING\s+(\d+)$"
}

foreach ($port in @(8000, 3001)) {
    $lines = Get-ListeningLines $port
    if ($lines) {
        foreach ($line in $lines) {
            $procId = [int]$line.Matches[0].Groups[1].Value
            $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
            Write-Host "Port $port LISTEN PID=$procId Process=$($proc.ProcessName)"
        }
    } else {
        Write-Host "Port $port kapali"
    }
}

Write-Host ""
Write-Host "HTTP kontrol:"
try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8000/health" -TimeoutSec 5
    Write-Host "Backend  $($r.StatusCode) $($r.Content)" -ForegroundColor Green
} catch {
    Write-Host "Backend HATA: $($_.Exception.Message)" -ForegroundColor Red
}

try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:3001" -TimeoutSec 5
    Write-Host "Frontend $($r.StatusCode)" -ForegroundColor Green
} catch {
    Write-Host "Frontend HATA: $($_.Exception.Message)" -ForegroundColor Red
}

Write-Host ""
Write-Host "Servis pencereleri:"
Write-Host "Backend ve Frontend minimize komut pencerelerinde calisir."
