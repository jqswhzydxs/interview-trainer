param([switch]$SkipFrontend)
$ErrorActionPreference = 'Stop'
$appRoot = Split-Path $PSScriptRoot -Parent
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed: $Program $Arguments" }
}
function Assert-FrontendTools {
    if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw 'Node.js 22.12.0 or later with npm is required to build the frontend.'
    }
    # Inline JavaScript quotes are stripped by Windows PowerShell 5.1's native
    # argument passing. Parse the standard version output in PowerShell instead.
    $nodeVersionText = (Invoke-Checked 'node' @('--version') | Out-String).Trim()
    if ($nodeVersionText -notmatch '^v?(\d+\.\d+\.\d+)$') {
        throw "Cannot read Node.js version: $nodeVersionText"
    }
    if ([version]$Matches[1] -lt [version]'22.12.0') {
        throw "Node.js 22.12.0 or later is required; detected $nodeVersionText."
    }
}
Push-Location $appRoot
try {
    if (-not $SkipFrontend) { Assert-FrontendTools }
    $python = Join-Path $appRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        if (Get-Command py -ErrorAction SilentlyContinue) { Invoke-Checked 'py' @('-3','-m','venv','.venv') }
        elseif (Get-Command python -ErrorAction SilentlyContinue) { Invoke-Checked 'python' @('-m','venv','.venv') }
        else { throw 'Python 3.11 or later is required. Install Python and run setup again.' }
    }
    Invoke-Checked $python @('-c','import sys; assert sys.version_info >= (3,11), "Python 3.11 or later is required"')
    Invoke-Checked $python @('-m','pip','install','-r','backend/requirements.lock.txt')
    if (-not $SkipFrontend) {
        Push-Location (Join-Path $appRoot 'frontend')
        try {
            Invoke-Checked 'npm' @('ci','--cache','.npm-cache','--registry','https://registry.npmjs.org','--no-audit','--no-fund')
            Invoke-Checked 'npm' @('run','build')
        } finally { Pop-Location }
    }
    Invoke-Checked $python @('-m','alembic','upgrade','head')
    Invoke-Checked $python @('-m','importer')
    Write-Host 'Setup completed. Run ./start.ps1 to open the app.'
} finally { Pop-Location }
