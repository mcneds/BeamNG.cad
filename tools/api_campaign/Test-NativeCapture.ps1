<#
.SYNOPSIS
Exercise the shipped native capture API against a read-only assembly in an owned SolidWorks process.
#>
param([Parameter(Mandatory)][string]$BuildDirectory,
      [Parameter(Mandatory)][string]$ProjectPath,
      [Parameter(Mandatory)][string]$Configuration,
      [switch]$InProcess)
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell -STA.' }
if (!$env:BEAMNG_CAD_RUN_ROOT) { throw 'Initialize development storage first.' }
$run = $env:BEAMNG_CAD_RUN_ROOT
$bin = (Resolve-Path $BuildDirectory).Path
$project = Join-Path $run 'native-project.json'
Copy-Item -LiteralPath $ProjectPath -Destination $project -ErrorAction Stop
$document = (Get-Content $project -Raw | ConvertFrom-Json).SourceDocument
if (!(Test-Path -LiteralPath $document -PathType Leaf)) { throw 'The archived assembly is unavailable.' }
$settings = [xml](Get-Content "$env:LOCALAPPDATA/beamng.cad/settings.xml" -Raw)
$settings.SelectSingleNode('//*[local-name()="FrameOutput"]').InnerText = Join-Path $run 'exports'
$settingsPath = Join-Path $run 'settings.xml'
$settings.Save($settingsPath)
$refs = @('System.Core','System.Web.Extensions','System.Windows.Forms','System.Drawing',
    "$bin/SolidWorks.Interop.sldworks.dll","$bin/SolidWorks.Interop.swconst.dll","$bin/beamng.cad.dll")
foreach ($ref in $refs[4..6]) { [void][Reflection.Assembly]::LoadFrom($ref) }
$helper = Get-Content -Raw (Join-Path $PSScriptRoot '../New-SyntheticVehicle.ps1')
$start = $helper.IndexOf('using System;')
$end = $helper.IndexOf("'@", $start)
Add-Type -ReferencedAssemblies $refs -TypeDefinition ($helper.Substring($start, $end - $start))
Add-Type -ReferencedAssemblies $refs -Path (Join-Path $PSScriptRoot 'NativeCaptureCheck.cs')
$existing = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$exe = Join-Path $env:ProgramFiles 'SOLIDWORKS Corp/SOLIDWORKS/SLDWORKS.exe'
$process = Start-Process -FilePath $exe -ArgumentList '/r' -WindowStyle Hidden -PassThru
if ($existing -contains $process.Id) { throw 'The new native session was not isolated.' }
$app = $null
try {
    $limit = (Get-Date).AddSeconds(120)
    while (!$app -and !$process.HasExited -and (Get-Date) -lt $limit) {
        $app = [SyntheticNativeCad]::Find($process.Id)
        if (!$app) { Start-Sleep -Milliseconds 500 }
    }
    if (!$app) { throw 'Owned SolidWorks session failed to register.' }
    Write-Output "Owned SolidWorks PID $($process.Id), started $($process.StartTime.ToUniversalTime().ToString('o'))"
    if ($InProcess) {
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
    } else {
        [NativeCaptureCheck]::Run($app,$project,$document,$Configuration,(Join-Path $run 'capture'),$settingsPath)
    }
} finally {
    try { if ($app -and !$process.HasExited) { [SyntheticNativeCad]::Finish($app) } }
    catch { Write-Warning ("Owned session cleanup: " + $_.Exception.Message) }
    finally { if (!$process.HasExited -and !$process.WaitForExit(15000)) { $process.Kill(); $process.WaitForExit() } }
}
