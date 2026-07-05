# start.ps1 — Start the Manwha Automation dashboard
# Usage: .\start.ps1
# Optional: .\start.ps1 -Port 8080

param(
    [int]$Port = 7860
)

# Kill any existing process on the port
$existing = netstat -ano | Select-String ":$Port\s.*LISTENING" | ForEach-Object {
    ($_ -split '\s+')[-1]
} | Select-Object -Unique

foreach ($pid in $existing) {
    if ($pid -match '^\d+$' -and $pid -ne '0') {
        Write-Host "Stopping existing process on port $Port (PID $pid)..." -ForegroundColor Yellow
        taskkill /PID $pid /F | Out-Null
    }
}

Write-Host ""
Write-Host "  Manwha Automation Dashboard" -ForegroundColor Cyan
Write-Host "  http://127.0.0.1:$Port" -ForegroundColor Green
Write-Host "  Press Ctrl+C to stop" -ForegroundColor Gray
Write-Host ""

python web_app.py --port $Port
