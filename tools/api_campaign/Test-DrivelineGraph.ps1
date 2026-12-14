param([Parameter(Mandatory)][string]$BuildDirectory, [Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Run in Windows PowerShell STA.'}
if(Test-Path -LiteralPath $Destination){throw 'Use a new folder for the graph fixture.'}
$folder=[IO.Directory]::CreateDirectory($Destination).FullName
$dll=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$interop=(Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($dll,$interop,'System.Core','System.Windows.Forms','System.Drawing','System.Runtime.Serialization','System.Web.Extensions')
Add-Type -Path @((Join-Path $PSScriptRoot '../HandbookAssemblyFixture.cs'),(Join-Path $PSScriptRoot 'DrivelineGraphCheck.cs')) -ReferencedAssemblies $refs
try {[DrivelineGraphCheck]::Run($folder)}
catch {throw $_.Exception.GetBaseException().ToString()}
