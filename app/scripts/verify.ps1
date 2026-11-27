$ErrorActionPreference = 'Stop'
$appRoot = Split-Path $PSScriptRoot -Parent
Push-Location $appRoot
try {
    $python = Join-Path $appRoot '.venv/Scripts/python.exe'
    & (Join-Path $appRoot 'tests/setup-prerequisites.ps1')
    New-Item -ItemType Directory -Force -Path 'tests/artifacts' | Out-Null
    $testRoot = 'tests/artifacts/pytest-' + [guid]::NewGuid().ToString('N')
    & $python -m pytest -q --basetemp=$testRoot
    if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' }
    & npm --prefix frontend test
    if ($LASTEXITCODE -ne 0) { throw 'Component tests failed.' }
    & npm --prefix frontend run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
    & node tests/browser.cjs
    if ($LASTEXITCODE -ne 0) { throw 'Browser validation failed. See tests/artifacts/latest-browser.json.' }
    & node tests/sync-browser.cjs
    if ($LASTEXITCODE -ne 0) { throw 'Sync browser validation failed. See tests/artifacts/latest-sync-browser.json.' }
    & node tests/resume-browser.cjs
    if ($LASTEXITCODE -ne 0) { throw 'Resume browser validation failed. See tests/artifacts/latest-resume-browser.json.' }
    Write-Host 'All checks passed. See tests/artifacts for reports and screenshots.'
} finally { Pop-Location }
