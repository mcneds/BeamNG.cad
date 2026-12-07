<# Run the managed capture check on the owned SolidWorks STA through a VBA macro. #>
param([Parameter(Mandatory)]$Application,
      [Parameter(Mandatory)][string]$BuildDirectory,
      [Parameter(Mandatory)][string]$Document,
      [Parameter(Mandatory)][string]$Configuration, [string]$TaggedCadSwitchDocument, [string]$RunDirectory)
$ErrorActionPreference = 'Stop'
if (![Environment]::Is64BitProcess) { throw 'Use 64-bit Windows PowerShell for the native check.' }
$run = if ($RunDirectory) { (Resolve-Path -LiteralPath $RunDirectory).Path } else { $env:BEAMNG_CAD_RUN_ROOT }
$bin = (Resolve-Path -LiteralPath $BuildDirectory).Path
Set-Content -LiteralPath (Join-Path $run 'branch-bin.txt') -Value $bin -Encoding UTF8
Set-Content -LiteralPath (Join-Path $run 'document.txt') -Value $Document -Encoding UTF8

if ($TaggedCadSwitchDocument) {
    Set-Content -LiteralPath (Join-Path $run 'switch-document.txt') -Value (Resolve-Path -LiteralPath $TaggedCadSwitchDocument).Path -Encoding UTF8
}
$id = [Guid]::NewGuid()
$guid = $id.ToString('B').ToUpperInvariant()
$prog = 'BeamNG.CadTest.P' + $id.ToString('N').Substring(0,20)
$dll = Join-Path $run 'NativeCaptureHost.dll'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$template = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'NativeCaptureHost.cs.in') -Raw
$template.Replace('RUN_CLASS_ID',$id.ToString()).Replace('RUN_PROG_ID',$prog) |
    Set-Content -LiteralPath (Join-Path $run 'NativeCaptureHost.cs') -Encoding UTF8
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'NativeCaptureCheck.cs') -Destination $run
$checkSources = @('NativeCaptureCheck.cs','NativeCaptureHost.cs')
$defines = '/define:CAPTURE_WORKER'
$extraReferences = @()
if (Test-Path -LiteralPath (Join-Path $run 'open-companion.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'CompanionOpeningCheck.cs') -Destination $run
    $checkSources += 'CompanionOpeningCheck.cs'
    $defines += ';COMPANION_OPENING_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'vehicle-configuration-check.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '../VehicleConfigurationCheck.cs') -Destination $run
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'AssignmentFixture.cs') -Destination $run
    $checkSources += 'VehicleConfigurationCheck.cs','AssignmentFixture.cs'
    $defines += ';VEHICLE_CONFIGURATION_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'assignment-component.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'AssignmentInspectionCheck.cs') -Destination $run
    $checkSources += 'AssignmentInspectionCheck.cs'
    $defines += ';ASSIGNMENT_CHECK'
}
if ((Test-Path -LiteralPath (Join-Path $run 'edit-assignment.txt')) -or (Test-Path -LiteralPath (Join-Path $run 'visual-assignment.txt')) -or (Test-Path -LiteralPath (Join-Path $run 'alignment-offline.json')) -or (Test-Path -LiteralPath (Join-Path $run 'package-appearances.txt')) -or (Test-Path -LiteralPath (Join-Path $run 'reset-api-guards.json'))) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'AssignmentFixture.cs') -Destination $run
    $checkSources += 'AssignmentFixture.cs'
}
if ((Test-Path -LiteralPath (Join-Path $run 'fresh-project.txt')) -or (Test-Path -LiteralPath (Join-Path $run 'open-project.txt'))) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'FreshProjectCheck.cs') -Destination $run
    $checkSources += 'FreshProjectCheck.cs'
    if(Test-Path -LiteralPath (Join-Path $run 'open-project.txt')){
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'SavedProjectCheck.cs') -Destination $run
        $checkSources += 'SavedProjectCheck.cs'
        $defines += ';SAVED_PROJECT_CHECK'
    }else{ $defines += ';FRESH_PROJECT_CHECK' }
    $extraReferences = @('UIAutomationClient','UIAutomationTypes','WindowsBase') | ForEach-Object {
        '/reference:' + (Join-Path $framework ('WPF/'+$_+'.dll'))
    }
}
if (Test-Path -LiteralPath (Join-Path $run 'reset-api-guards.json')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'TemplateResetCheck.cs') -Destination $run
    $checkSources += 'TemplateResetCheck.cs'
    $defines += ';TEMPLATE_RESET_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'package-appearances.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'AppearancePackageCheck.cs') -Destination $run
    $checkSources += 'AppearancePackageCheck.cs'
    $defines += ';APPEARANCE_PACKAGE_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'alignment-offline.json')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'AppearanceAlignmentCheck.cs') -Destination $run
    $checkSources += 'AppearanceAlignmentCheck.cs'
    $defines += ';ALIGNMENT_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'visual-assignment.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'VisualAssignmentCheck.cs') -Destination $run
    $checkSources += 'VisualAssignmentCheck.cs'
    $defines += ';VISUAL_ASSIGNMENT_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'edit-assignment.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'PhysicalAssignmentCheck.cs') -Destination $run
    $checkSources += 'PhysicalAssignmentCheck.cs'
    $defines += ';PHYSICAL_EDIT_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'group-blockers.json')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'ComponentGroupCheck.cs') -Destination $run
    $checkSources += 'ComponentGroupCheck.cs'
    $defines += ';GROUP_CREATION_CHECK'
}
if (Test-Path -LiteralPath (Join-Path $run 'WorkingAssemblyTest.cs')) {
    $checkSources += 'WorkingAssemblyTest.cs'
    $defines += ';COMPANION_EXCLUSION_CHECK'
}
Push-Location -LiteralPath $run
try {
    & (Join-Path $framework 'csc.exe') /nologo /target:library /out:NativeCaptureHost.dll "/reference:$bin\SolidWorks.Interop.sldworks.dll" NativeCaptureHost.cs
    if ($LASTEXITCODE) { throw 'Capture host compilation failed.' }
    & (Join-Path $framework 'csc.exe') /nologo /target:exe $defines /out:NativeCaptureCheck.exe "/reference:$bin\SolidWorks.Interop.swconst.dll" /reference:System.Runtime.Serialization.dll /reference:System.Windows.Forms.dll /reference:System.Web.Extensions.dll /reference:System.Drawing.dll "/reference:$bin\SolidWorks.Interop.sldworks.dll" "/reference:$bin\beamng.cad.dll" @extraReferences @checkSources
    if ($LASTEXITCODE) { throw 'Capture host compilation failed.' }
    & (Join-Path $framework 'RegAsm.exe') NativeCaptureHost.dll /codebase /regfile:class.reg /nologo
    if ($LASTEXITCODE) { throw 'Capture host registration export failed.' }
} finally { Pop-Location }

$registration = Get-Content -LiteralPath (Join-Path $run 'class.reg') -Raw
$roots = @("CLSID\$guid",$prog)
foreach ($header in [regex]::Matches($registration,'(?m)^\[([^\]]+)\]')) {
    $allowed = $false
    foreach ($key in $roots) {
        $prefix = "HKEY_CLASSES_ROOT\$key"
        if ($header.Groups[1].Value -eq $prefix -or $header.Groups[1].Value.StartsWith($prefix+'\',[StringComparison]::OrdinalIgnoreCase)) { $allowed = $true }
    }
    if (!$allowed) { throw "Unexpected registration scope: $header" }
}
foreach ($key in $roots) {
    if (Test-Path -LiteralPath "Registry::HKEY_CLASSES_ROOT\$key") { throw "Test class already exists: $key" }
}
$userRegistration = Join-Path $run 'user-class.reg'
$registration.Replace('HKEY_CLASSES_ROOT\','HKEY_CURRENT_USER\Software\Classes\') | Set-Content -LiteralPath $userRegistration -Encoding Unicode
$macro = Join-Path $run 'capture.swb'
$configurationLiteral = $Configuration.Replace('"','""')
$errorPath = (Join-Path $run 'macro-error.txt').Replace('"','""')
@"
Sub main()
On Error GoTo failed
Dim probe As Object
Set probe = CreateObject("$prog")
Call probe.Capture(Application.SldWorks, "$configurationLiteral")
Exit Sub
failed:
Dim why As String
why = CStr(Err.Number) & ": " & Err.Description
Dim channel As Integer
channel = FreeFile
Open "$errorPath" For Output As #channel
Print #channel, why
Close #channel
End Sub
"@ | Set-Content -LiteralPath $macro -Encoding Default
$source = @"
using System;
using SolidWorks.Interop.sldworks;
public static class NativeMacroDispatch {
    public static int ProcessId(object application) { return ((ISldWorks)application).GetProcessID(); }
    public static void Run(object application, string path) {
        var app=(ISldWorks)application;
        app.UserControlBackground=true;
        int error=0;
        if(!app.RunMacro2(path, String.Empty, "main", 1, out error) || error!=0)
            throw new InvalidOperationException("RunMacro2 failed: "+error);
    }
}
"@
Add-Type -ReferencedAssemblies "$bin/SolidWorks.Interop.sldworks.dll" -TypeDefinition $source
. "$PSScriptRoot/../SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $bin -ExistingProcessId ([NativeMacroDispatch]::ProcessId($Application))
try {
try {
    & reg.exe import $userRegistration /reg:64
    if ($LASTEXITCODE) { throw 'Could not register the isolated capture test class.' }
    $registered=(Get-ItemProperty "Registry::HKEY_CURRENT_USER\Software\Classes\CLSID\$guid\InprocServer32").CodeBase
    if (([Uri]$registered).LocalPath -ne $dll) { throw 'The test class resolved to another assembly.' }
    [NativeMacroDispatch]::Run($Application,$macro)
    foreach ($name in 'capture-error.txt','macro-error.txt') {
        $file = Join-Path $run $name
        if (Test-Path -LiteralPath $file) { throw (Get-Content -LiteralPath $file -Raw) }
    }
    $resultName = if (Test-Path -LiteralPath (Join-Path $run 'fresh-project.txt')) { 'fresh-runtime.txt' } elseif (Test-Path -LiteralPath (Join-Path $run 'reset-api-guards.json')) { 'reset-button-receipt.json' } elseif (Test-Path -LiteralPath (Join-Path $run 'package-appearances.txt')) { 'package-appearance-guards.json' } elseif (Test-Path -LiteralPath (Join-Path $run 'alignment-offline.json')) { 'alignment-button.txt' } elseif (Test-Path -LiteralPath (Join-Path $run 'visual-assignment.txt')) { 'visual-blockers.json' } elseif (Test-Path -LiteralPath (Join-Path $run 'group-blockers.json')) { 'group-button-result.txt' } elseif (Test-Path -LiteralPath (Join-Path $run 'WorkingAssemblyTest.cs')) { 'body-removal-result.txt' } elseif (Test-Path -LiteralPath (Join-Path $run 'edit-assignment.txt')) { 'edit-blockers.json' } elseif (Test-Path -LiteralPath (Join-Path $run 'assignment-component.txt')) { 'assignment-blockers.json' } elseif (Test-Path -LiteralPath (Join-Path $run 'preview-component.txt')) { 'preview-blockers.json' } elseif (Test-Path -LiteralPath (Join-Path $run 'estimate-component.txt')) { 'estimate-blockers.json' } elseif ($TaggedCadSwitchDocument) { 'blockers.json' } else { 'snapshot.txt' }
    if (Test-Path -LiteralPath (Join-Path $run 'vehicle-configuration-check.txt')) { $resultName='vehicle-configuration-result.json' }
    if(Test-Path -LiteralPath (Join-Path $run 'open-project.txt')){ $resultName='open-native.json' }
    $file=Join-Path $run $resultName
    if(Test-Path -LiteralPath (Join-Path $run 'open-companion.txt')){ $file=Join-Path $run 'opened-companion.json' }
    if (!(Test-Path -LiteralPath $file)) { throw 'The native macro returned without a terminal result.' }
    Get-Content -LiteralPath $file -Raw
} finally {
    # These two random, prechecked registry roots are exclusive to this run.
    foreach ($key in $roots) {
        if ($key -ne "CLSID\$guid" -and $key -ne $prog) { throw 'Unexpected cleanup target' }
        [Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree("Software\Classes\$key",$false)
        if (Test-Path -LiteralPath "Registry::HKEY_CURRENT_USER\Software\Classes\$key") { throw "Test registration remains: $key" }
    }
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
