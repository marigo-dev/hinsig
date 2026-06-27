function Stop-PidFile($Path) {
    if (Test-Path $Path) {
        $procId = [int](Get-Content $Path -Raw)
        try {
            & taskkill.exe /PID $procId /T /F | Out-Null
            Write-Host "PID dosyasindaki surec kapatildi: $procId"
        } catch {}
        Remove-Item $Path -Force -ErrorAction SilentlyContinue
    }
}

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Logs = Join-Path $Root "logs"
Stop-PidFile (Join-Path $Logs "backend.pid")
Stop-PidFile (Join-Path $Logs "frontend.pid")

function Get-ListeningPids($Port) {
    netstat -ano |
        Select-String "[:.]$Port\s+.*LISTENING\s+(\d+)$" |
        ForEach-Object { [int]$_.Matches[0].Groups[1].Value } |
        Select-Object -Unique
}

foreach ($port in @(8000, 3001)) {
    foreach ($procId in Get-ListeningPids $port) {
        try {
            & taskkill.exe /PID $procId /T /F | Out-Null
            Write-Host "Port $port kapatildi. PID: $procId"
        } catch {
            Write-Host "Port $port kapatilamadi. PID: $procId"
        }
    }
}
Write-Host "Tamam."
