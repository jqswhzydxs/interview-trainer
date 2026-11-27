$ErrorActionPreference = 'Stop'
$setupFile = Join-Path (Split-Path $PSScriptRoot -Parent) 'scripts/setup.ps1'
$parseTokens = $null
$parseErrors = $null
$setupAst = [System.Management.Automation.Language.Parser]::ParseFile($setupFile, [ref]$parseTokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Setup script contains a PowerShell syntax error.' }
# Load only the checked tool functions, without installing dependencies or
# touching the database. Native Node is exercised before simulating versions.
foreach ($functionName in @('Invoke-Checked','Assert-FrontendTools')) {
    $definition = $setupAst.Find({ param($item) $item -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $item.Name -eq $functionName }, $true)
    if (-not $definition) { throw "Missing setup function: $functionName" }
    Invoke-Expression $definition.Extent.Text
}
Assert-FrontendTools
$script:nodeTestExitCode = 0
function node {
    param([string]$VersionArgument)
    if ($VersionArgument -ne '--version') { throw 'Version checking must use node --version.' }
    $global:LASTEXITCODE = $script:nodeTestExitCode
    Write-Output $script:nodeTestVersion
}
$cases = @(
    @{ version='v22.12.0'; accepted=$true },
    @{ version='v22.12.1'; accepted=$true },
    @{ version='v24.18.0'; accepted=$true },
    @{ version='v22.11.0'; accepted=$false },
    @{ version='v22.0.0'; accepted=$false },
    @{ version='v21.9.0'; accepted=$false },
    @{ version='v20.19.0'; accepted=$false },
    @{ version='invalid'; accepted=$false }
)
foreach ($case in $cases) {
    $script:nodeTestVersion = $case.version
    $accepted = $true
    try { Assert-FrontendTools } catch { $accepted = $false }
    if ($accepted -ne $case.accepted) { throw "Unexpected version check result: $($case.version)" }
}
$script:nodeTestVersion = 'v24.18.0'
$script:nodeTestExitCode = 17
$failedCommandRejected = $false
try { Assert-FrontendTools } catch { $failedCommandRejected = $_.Exception.Message -like 'Command failed:*' }
if (-not $failedCommandRejected) { throw 'A failed Node command was accepted.' }
$global:LASTEXITCODE = 0
Write-Host "Frontend prerequisite checks passed (10 cases; PowerShell $($PSVersionTable.PSVersion))."
