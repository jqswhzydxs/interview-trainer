param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
$appRoot = Split-Path $PSScriptRoot -Parent
$pidFile = Join-Path $appRoot "data/server-$Port.json"
if (-not (Test-Path -LiteralPath $pidFile)) { Write-Host 'No server started by start.ps1 was recorded.'; return }
$record = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
$serverId = [int]$record.pid
$server = Get-Process -Id $serverId -ErrorAction SilentlyContinue
if (-not $server) { Write-Host 'The recorded server has already exited.'; return }
$expected = [System.IO.Path]::GetFullPath((Join-Path $appRoot '.venv/Scripts/python.exe'))
$recordedPath = [System.IO.Path]::GetFullPath([string]$record.executable)
$recordedStart = ([datetime]$record.started).ToUniversalTime()
if ($server.Path -ne $expected -or $recordedPath -ne $expected -or [int]$record.port -ne $Port -or [Math]::Abs(($server.StartTime.ToUniversalTime() - $recordedStart).TotalMilliseconds) -gt 1) { throw 'The PID belongs to another process; it will not be stopped.' }
# Windows venv python.exe starts a child Python process; stop the verified tree.
if ($PSVersionTable.PSVersion.Major -ge 7) { $server.Kill($true); $server.WaitForExit(5000) | Out-Null }
else { & taskkill.exe /PID $serverId /T /F; if ($LASTEXITCODE -ne 0) { throw 'Could not stop the application process tree.' } }
Write-Host "Stopped server on port $Port."
