param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Run in Windows PowerShell STA.'}
$root=(Resolve-Path -LiteralPath $Destination).Path
$python=Join-Path $env:BEAMNG_CAD_DEV_ROOT 'venv/Scripts/python.exe'
$worker=Join-Path $PSScriptRoot 'check_joint_bindings.py'
& $python -B $worker prepare $root
if ($LASTEXITCODE) { throw 'Cannot prepare the RWD graph' }
$dll=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$interop=(Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($dll,$interop,'System.Core','System.Windows.Forms','System.Drawing','System.Runtime.Serialization','System.Web.Extensions')
Add-Type -Path @((Join-Path $PSScriptRoot '../HandbookAssemblyFixture.cs'),(Join-Path $PSScriptRoot 'JointBindingCheck.cs')) -ReferencedAssemblies $refs
try {[JointBindingCheck]::Run($root)}
catch {throw $_.Exception.GetBaseException().ToString()}
& $python -B $worker verify $root
if ($LASTEXITCODE) { throw 'Saved bindings failed downstream resolution' }
