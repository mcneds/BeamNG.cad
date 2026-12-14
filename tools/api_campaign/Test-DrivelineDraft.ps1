param([Parameter(Mandatory)][string]$BuildDirectory, [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][ValidateSet('Client','Panel')][string]$Caller)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use Windows PowerShell STA.'}
$root=(Resolve-Path -LiteralPath $Destination).Path
$dll=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$interop=(Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($dll,'System.Core','System.Web.Extensions')
$files=@((Join-Path $PSScriptRoot 'DrivelineDraftClient.cs'))
if($Caller -eq 'Panel'){
    $refs+=@($interop,'System.Windows.Forms','System.Drawing','System.Runtime.Serialization')
    $refs+=@('UIAutomationClient','UIAutomationTypes','WindowsBase') | ForEach-Object {
        [Reflection.Assembly]::LoadWithPartialName($_).Location
    }
    $files+=@((Join-Path $PSScriptRoot 'DrivelineDraftPanel.cs'),(Join-Path $PSScriptRoot 'FreshProjectCheck.cs'))
}
Add-Type -Path $files -ReferencedAssemblies $refs
try {
    if($Caller -eq 'Panel'){[DrivelineDraftPanel]::Run($root)}
    else{[DrivelineDraftClient]::Run($root)}
}
catch {throw $_.Exception.GetBaseException().ToString()}
