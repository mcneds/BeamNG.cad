param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Run in Windows PowerShell STA.'}
if(Test-Path -LiteralPath $Destination){throw 'Use an unused directory for frame definition fixtures.'}
$root=(New-Item -ItemType Directory -Path $Destination).FullName
$dll=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$interop=(Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($dll,$interop,'System.Core','System.Windows.Forms','System.Drawing','System.Web.Extensions','System.Runtime.Serialization')
Add-Type -Path @((Join-Path $PSScriptRoot 'MaterialAssemblyFixture.cs'),(Join-Path $PSScriptRoot 'FrameDefinitionCheck.cs')) -ReferencedAssemblies $refs
try {[FrameDefinitionCheck]::Run($root)}
catch {throw $_.Exception.GetBaseException().ToString()}
