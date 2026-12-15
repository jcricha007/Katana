[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
if ($env:OS -ne "Windows_NT") { throw "Build the Windows bundle on Windows." }
$repoRoot = Split-Path -Parent $PSScriptRoot
$distPath = Join-Path $repoRoot "dist\windows"
$workPath = Join-Path $repoRoot "build\windows"

Push-Location $repoRoot
try {
    if (-not $SkipInstall) {
        & $Python -m pip install ".[desktop-build]"
        if ($LASTEXITCODE -ne 0) { throw "Windows build dependencies did not install." }
    }
    $gmshLibrary = & $Python -c "import gmsh; print(gmsh.libpath)"
    if ($LASTEXITCODE -ne 0 -or -not $gmshLibrary -or
        -not (Test-Path -LiteralPath $gmshLibrary -PathType Leaf)) {
        throw "Could not locate the Gmsh native library in the selected Python environment."
    }
    $site = & $Python -c "import sysconfig; print(sysconfig.get_path('platlib'))"
    $buildArguments = @(
        "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--console",
        "--noupx", "--name", "Katana", "--distpath", $distPath,
        "--workpath", $workPath, "--specpath", $workPath,
        "--paths", $repoRoot, "--collect-submodules", "katana_app",
        "--collect-data", "katana_app",
        "--collect-all", "OCP",
        "--add-binary", "${site}\cadquery_ocp.libs:cadquery_ocp.libs",
        "--add-binary", "${site}\vtk.libs:vtk.libs",
        "--copy-metadata", "cadquery", "--copy-metadata", "ezdxf",
        "--hidden-import", "gmsh", "--copy-metadata", "gmsh",
        "--add-binary", "${gmshLibrary}:.", "katana.py"
    )
    & $Python @buildArguments
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller did not produce the Windows bundle." }

    $executable = Join-Path $distPath "Katana\Katana.exe"
    if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
        throw "Expected executable is missing: $executable"
    }
    $smokePath = Join-Path $env:TEMP ("katana-frozen-smoke-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $smokePath | Out-Null
    $samplePath = Join-Path $smokePath "sample.katana"
    $stepPath = Join-Path $smokePath "sample.step"
    & $executable doctor
    if ($LASTEXITCODE -ne 0) { throw "The frozen dependency diagnostic failed." }
    & $executable sample --preset rc-heli-blade --output $samplePath
    if ($LASTEXITCODE -ne 0) { throw "The frozen sample command failed." }
    & $executable validate $samplePath
    if ($LASTEXITCODE -ne 0) { throw "The frozen project validation failed." }
    & $executable export $samplePath --step $stepPath
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $stepPath -PathType Leaf)) {
        throw "The frozen STEP export failed. The bundle must not be distributed."
    }
    $designAcceptance = Join-Path $smokePath "design-manufacturing"
    & $Python (Join-Path $PSScriptRoot "Check-Distribution.py") --executable $executable --output $designAcceptance --tooling
    if ($LASTEXITCODE -ne 0) { throw "Frozen design/manufacturing acceptance failed. Retain logs at $designAcceptance." }
    Copy-Item -LiteralPath (Join-Path $designAcceptance "acceptance.json") -Destination (Join-Path $distPath "Katana\acceptance.json")
    Write-Host "Windows bundle: $distPath\Katana"
    Write-Host "Frozen CLI/CAD smoke outputs: $smokePath"
    Write-Host "Distribute the entire Katana folder, including _internal."
}
finally {
    Pop-Location
}

