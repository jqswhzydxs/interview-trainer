param([int]$Port = 8765, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$appRoot = $PSScriptRoot
$url = "http://127.0.0.1:$Port"
function Open-AppBrowser {
    try { Start-Process $url; return } catch { }
    foreach ($browser in @('C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')) {
        if (Test-Path -LiteralPath $browser) {
            try { Start-Process -FilePath $browser -ArgumentList $url; return } catch { }
        }
    }
    Write-Warning "The application is running. Windows could not open a browser automatically; open $url manually."
}
function Get-AppHealth {
    try { return Invoke-RestMethod "$url/api/health" -TimeoutSec 2 } catch { return $null }
}
$health = Get-AppHealth
if ($health -and $health.app -eq 'interview-study') {
    Write-Host "Application already running: $url"
    if (-not $NoBrowser) { Open-AppBrowser }
    return
}
$probe = [System.Net.Sockets.TcpClient]::new()
try {
    $connected = $probe.ConnectAsync('127.0.0.1', $Port).Wait(600)
    if ($connected -and $probe.Connected) { throw "Port $Port is occupied. Stop that application or use -Port with another port." }
} catch [System.AggregateException] { } finally { $probe.Dispose() }
$python = [System.IO.Path]::GetFullPath((Join-Path $appRoot '.venv/Scripts/python.exe'))
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath (Join-Path $appRoot 'frontend/dist/index.html'))) {
    Write-Host 'First run: preparing Python, frontend, and database...'
    & (Join-Path $appRoot 'scripts/setup.ps1')
}
Push-Location $appRoot
try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed. See the error above.' }
    & $python -m importer
    if ($LASTEXITCODE -ne 0) { throw 'Question import failed. The previous database has not been replaced.' }
    $data = Join-Path $appRoot 'data'
    New-Item -ItemType Directory -Force -Path $data | Out-Null
    $process = Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',"$Port") -WorkingDirectory $appRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $data "server-$Port.out.log") -RedirectStandardError (Join-Path $data "server-$Port.err.log")
    $process.Id | Set-Content -LiteralPath (Join-Path $data "server-$Port.pid")
    @{ pid=$process.Id; started=$process.StartTime.ToUniversalTime().ToString('o'); executable=$python; port=$Port } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $data "server-$Port.json") -Encoding UTF8
    for ($attempt=0; $attempt -lt 45; $attempt++) {
        Start-Sleep -Milliseconds 250
        $health = Get-AppHealth
        if ($health -and $health.status -eq 'ok') { break }
        if ($process.HasExited) { throw "Server exited. See data/server-$Port.err.log." }
    }
    if (-not $health -or $health.status -ne 'ok') { throw "Server did not become ready. See data/server-$Port.err.log." }
    Write-Host "Ready: $url"
    Write-Host "Stop: ./scripts/stop.ps1 -Port $Port"
    if (-not $NoBrowser) { Open-AppBrowser }
} finally { Pop-Location }
