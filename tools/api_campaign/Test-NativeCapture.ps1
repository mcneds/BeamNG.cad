<#
.SYNOPSIS
Exercise the shipped native capture API against a read-only assembly in an owned SolidWorks process.
#>
param([Parameter(Mandatory)][string]$BuildDirectory,
      [Parameter(Mandatory)][string]$ProjectPath,
      [Parameter(Mandatory)][string]$Configuration,
      [ValidateSet('source-button','previous-button','api')][string]$OpenCompanionMode, [string]$CompanionFixture,
      [string]$TaggedCadSwitchDocument, [string]$ShowAssignmentComponent, [string]$EditAssignmentComponent, [switch]$VisualAssignment, [switch]$AppearanceAlignment, [switch]$PackageAppearances, [switch]$ResetTemplate, [switch]$CreateFreshProject, [switch]$OpenSavedProject, [switch]$CreateNamedGroups, [string]$GroupWorkingProject, [string]$PickFixture, [string]$EstimateComponent, [string]$PreviewComponent, [switch]$InProcess, [string]$SelectionComponent, [string]$SelectionBody, [string]$JobPackage, [string]$ArchiveSpawnPackage, [string]$AttachmentPackage, [string]$ScenarioPackage, [switch]$ExpectStaleAttachments, [string]$CalibrationRecord)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/../SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $BuildDirectory
try {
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
if ($CalibrationRecord) {
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
    $automation = @([System.Windows.Automation.AutomationElement].Assembly.Location,
        [System.Windows.Automation.ControlType].Assembly.Location,[Windows.Point].Assembly.Location)
    Add-Type -ReferencedAssemblies ($refs + $automation) -Path (Join-Path $PSScriptRoot 'CalibrationSelectionCheck.cs')
}
if ($ResetTemplate) {
    & (Join-Path $PSScriptRoot 'Test-OfflineTemplateReset.ps1') -RunDirectory $run
}
if ($AppearanceAlignment) {
    & (Join-Path $PSScriptRoot 'Test-OfflineAlignment.ps1') -RunDirectory $run
}
if ($CreateNamedGroups) {
    Add-Type -ReferencedAssemblies $refs -Path (Join-Path $PSScriptRoot 'ComponentGroupCheck.cs')
    [ComponentGroupCheck]::Offline($run)
    if ($GroupWorkingProject) { [ComponentGroupCheck]::OfflineGuards($run,$GroupWorkingProject) }
}
$existing = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$process = Start-OwnedSolidWorks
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
    if ($OpenCompanionMode) {
        Set-Content -LiteralPath (Join-Path $run 'open-companion.txt') -Value $OpenCompanionMode -Encoding Ascii
        Copy-Item -LiteralPath $CompanionFixture -Destination (Join-Path $run 'fixture.json')
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
        return
    }
    if ($OpenSavedProject) {
        Set-Content -LiteralPath (Join-Path $run 'open-project.txt') -Value '1' -Encoding Ascii
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
        return
    }
    if ($CreateFreshProject) {
        Set-Content -LiteralPath (Join-Path $run 'fresh-project.txt') -Value '1' -Encoding Ascii
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
        return
    }
    if ($ResetTemplate) {
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
        return
    }
    if ($PackageAppearances) {
        Set-Content -LiteralPath (Join-Path $run 'package-appearances.txt') -Value '1' -Encoding Ascii
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
    } elseif ($CreateNamedGroups -or $AppearanceAlignment) {
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
    } elseif ($VisualAssignment) {
        if (!$TaggedCadSwitchDocument) { throw 'Supply the second assembly for the document switch check.' }
        Set-Content -LiteralPath (Join-Path $run 'visual-assignment.txt') -Value '1' -Encoding Ascii
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration -TaggedCadSwitchDocument $TaggedCadSwitchDocument
    } elseif ($EditAssignmentComponent) {
        Copy-Item -LiteralPath $PickFixture -Destination (Join-Path $run 'pick-fixture.json')
        Set-Content -LiteralPath (Join-Path $run 'edit-assignment.txt') -Value $EditAssignmentComponent -Encoding Ascii
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
    } elseif ($ShowAssignmentComponent) {
        if (!$TaggedCadSwitchDocument) { throw 'Supply the second assembly for the document switch check.' }
        Set-Content -LiteralPath (Join-Path $run 'assignment-component.txt') -Value $ShowAssignmentComponent -Encoding Ascii
        Add-Type -ReferencedAssemblies $refs -Path (Join-Path $PSScriptRoot 'AssignmentInspectionCheck.cs')
        [AssignmentInspectionCheck]::CheckExternalThread($app,$project,$document,$Configuration,$ShowAssignmentComponent)
        Set-Content -LiteralPath (Join-Path $run 'external-sta.txt') -Value 'wrong_thread' -Encoding Ascii
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration -TaggedCadSwitchDocument $TaggedCadSwitchDocument
    } elseif ($TaggedCadSwitchDocument -or $EstimateComponent -or $PreviewComponent) {
        $component = if ($PreviewComponent) { $PreviewComponent } else { $EstimateComponent }
        if ($component) {
            $marker = if ($PreviewComponent) { 'preview-component.txt' } else { 'estimate-component.txt' }
            Set-Content -LiteralPath (Join-Path $run $marker) -Value $component -Encoding Ascii
            Set-Content -LiteralPath (Join-Path $run 'estimate-host-pid.txt') -Value $process.Id -Encoding Ascii
        }
        [NativeCaptureCheck]::CheckExternalRefreshThread($app,$project,$document,$Configuration,$settingsPath,$component,[bool]$PreviewComponent)
        Set-Content -LiteralPath (Join-Path $run 'external-sta.txt') -Encoding Ascii -Value 'wrong_thread'
        Write-Output 'External STA received the owning-thread blocker.'
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration -TaggedCadSwitchDocument $TaggedCadSwitchDocument
    } elseif ($CalibrationRecord) {
        [CalibrationSelectionCheck]::Run($app,$project,$document,$Configuration,$settingsPath,$CalibrationRecord,$run)
    } elseif ($ScenarioPackage) {
        [NativeCaptureCheck]::CheckPackage($app,$project,$document,$Configuration,$settingsPath,$ScenarioPackage,$false,$false,$true)
    } elseif ($AttachmentPackage) {
        [NativeCaptureCheck]::CheckPackage($app,$project,$document,$Configuration,$settingsPath,$AttachmentPackage,$true,$ExpectStaleAttachments.IsPresent)
    } elseif ($ArchiveSpawnPackage) {
        [NativeCaptureCheck]::CheckPackage($app,$project,$document,$Configuration,$settingsPath,$ArchiveSpawnPackage,$false,$false)
    } elseif ($JobPackage) {
        [NativeCaptureCheck]::CheckTestWindow($app,$document,$Configuration,$settingsPath,$JobPackage,$run)
    } elseif ($SelectionComponent) {
        if (!$SelectionBody) { throw 'Supply the expected single body for the selection check.' }
        [NativeCaptureCheck]::CheckSelection($app,$project,$document,$Configuration,$run,$SelectionComponent,$SelectionBody)
    } elseif ($InProcess) {
        & (Join-Path $PSScriptRoot 'Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $bin -Document $document -Configuration $Configuration
    } else {
        [NativeCaptureCheck]::Run($app,$project,$document,$Configuration,(Join-Path $run 'capture'),$settingsPath)
    }
} finally {
    try { if ($app -and !$process.HasExited) { [SyntheticNativeCad]::Finish($app) } }
    catch { Write-Warning ("Owned session cleanup: " + $_.Exception.Message) }
    finally {
        if (!$process.HasExited -and !$process.WaitForExit(15000)) {
            try { $process.Kill(); $process.WaitForExit() }
            catch { if (Get-Process -Id $process.Id -ErrorAction SilentlyContinue) { throw } }
        }
    }
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
