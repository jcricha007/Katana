[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$EnvironmentPath = "",
    [switch]$SkipInstall,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ApplicationArgs = @()
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $EnvironmentPath) {
    $EnvironmentPath = Join-Path $repoRoot ".venv"
}
$environmentFullPath = [System.IO.Path]::GetFullPath($EnvironmentPath)
$venvPython = Join-Path $environmentFullPath "Scripts\python.exe"
$readyMarker = Join-Path $environmentFullPath ".katana-ready"

Push-Location $repoRoot
try {
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        if ($SkipInstall) {
            throw "No Katana environment exists at $environmentFullPath. Run without -SkipInstall to create it."
        }
        & $Python -m venv $environmentFullPath
        if ($LASTEXITCODE -ne 0) { throw "Could not create the Katana Python environment." }
    }

    $dependencyHash = (Get-FileHash -LiteralPath (Join-Path $repoRoot "pyproject.toml") -Algorithm SHA256).Hash
    $installedHash = if (Test-Path -LiteralPath $readyMarker) {
        (Get-Content -LiteralPath $readyMarker -Raw).Trim()
    } else { "" }
    if (-not $SkipInstall -and $installedHash -ne $dependencyHash) {
        & $venvPython -m pip install --editable ".[tooling]"
        if ($LASTEXITCODE -ne 0) {
            throw "Katana dependencies did not install. Check network access and the pip message above."
        }
        Set-Content -LiteralPath $readyMarker -Value $dependencyHash -Encoding ascii
    }

    & $venvPython -m katana_app @ApplicationArgs
    if ($LASTEXITCODE -ne 0) { throw "Katana exited with code $LASTEXITCODE." }
}
finally {
    Pop-Location
}
