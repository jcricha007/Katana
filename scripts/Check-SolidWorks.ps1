[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$Output = (Join-Path $env:TEMP ("katana-sw-" + [Guid]::NewGuid().ToString("N"))),
    [string]$Interop,
    [switch]$PrepareOnly
)
$ErrorActionPreference = "Stop"
if (-not $PrepareOnly -and -not $Interop) {
    $roots = @("$env:ProgramFiles\Dassault Systemes", "$env:ProgramFiles\SOLIDWORKS Corp")
    $Interop = Get-ChildItem -Path $roots -Recurse -Filter SolidWorks.Interop.sldworks.dll -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -eq 'redist' } |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $PrepareOnly -and -not ("KatanaReceiver" -as [type])) {
    if (-not $Interop) { throw "Specify the SOLIDWORKS API redist interop DLL using -Interop." }
    Add-Type -Path $Interop
    Add-Type -ReferencedAssemblies $Interop -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
public static class KatanaReceiver {
    public static string Exchange(string path, string output) {
        var sw = (ISldWorks)Marshal.GetActiveObject("SldWorks.Application");
        if (sw.GetOpenDocumentByName(path) != null)
            throw new Exception("Source already open.");
        int errors=0, warnings=0;
        var data = sw.GetImportFileData(path);
        var part = sw.LoadFile4(path, "r", data, ref errors);
        if (part == null || errors != 0) throw new Exception("STEP import error " + errors);
        var title = part.GetTitle();
        try {
            var bodies = ((IPartDoc)part).GetBodies2(0,false) as Array;
            if (bodies == null || bodies.Length != 1)
                throw new Exception("Expected one solid body.");
            var body = (IBody2)bodies.GetValue(0);
            if (body.Check()!=0) throw new Exception("SolidWorks body check failed.");
            if (!part.Extension.SaveAs(output,0,1,null,ref errors,ref warnings) || errors!=0 || warnings!=0)
                throw new Exception("STEP export errors " + errors + " warnings " + warnings);
            return sw.RevisionNumber();
        } finally {
            if (!String.IsNullOrEmpty(title) && title == part.GetTitle()) sw.CloseDoc(title);
        }
    }
}
"@
}
$Output = [IO.Path]::GetFullPath($Output)
New-Item -ItemType Directory -Path $Output -ErrorAction Stop | Out-Null
$check = Join-Path $PSScriptRoot "receiver_check.py"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    foreach ($preset in "rc-heli-blade","curved-swept-blade","fpv-tri-blade") {
        $stem = "$preset-$([Guid]::NewGuid().ToString('N'))"
        $project = Join-Path $Output "$stem.katana"
        $source = Join-Path $Output "$stem.step"
        $returned = Join-Path $Output "$stem-return.step"
        & $Python -m katana_app sample --preset $preset --output $project
        if ($LASTEXITCODE) { throw "Sample generation failed." }
        & $Python -m katana_app export $project --step $source
        if ($LASTEXITCODE) { throw "Source export failed." }
        if ($PrepareOnly) {
            & $Python $check $source $source $preset --self-test
        } else {
            $revision = [KatanaReceiver]::Exchange($source,$returned)
            & $Python $check $source $returned $preset --revision $revision
        }
        if ($LASTEXITCODE) { throw "Receiver comparison failed for $preset." }
    }
    Write-Host "Evidence in $Output"
} finally {
    Pop-Location
}
