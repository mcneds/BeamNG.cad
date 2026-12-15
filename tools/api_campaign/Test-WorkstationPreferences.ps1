param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Run in Windows PowerShell STA.'}
if(Test-Path -LiteralPath $Destination){throw 'Use an unused directory for preferences fixtures.'}
$root=(New-Item -ItemType Directory -Path $Destination).FullName
$aliases=Join-Path $root 'aliases'
foreach($subfolder in 'game/mods','user/mods','user/packages','inside','outside','misleading','stores') {
    $null=New-Item -ItemType Directory -Path (Join-Path $aliases $subfolder)
}
foreach($entry in @{
    'inside/mods'='game/mods'
    'outside/destination'='user/mods'
    'misleading/mods'='user/packages'
    'game-alias'='game'
    'store-alias'='stores'
}.GetEnumerator()) {
    $null=New-Item -ItemType Junction -Path (Join-Path $aliases $entry.Key) -Target (Join-Path $aliases $entry.Value)
}
Set-Content -LiteralPath (Join-Path $aliases 'game/BeamNG.drive.exe') -Value 'fixture'
$dll=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$interop=(Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($dll,$interop,'System.Core','System.Windows.Forms','System.Drawing','System.Web.Extensions','System.Runtime.Serialization')
Add-Type -Path @((Join-Path $PSScriptRoot 'MaterialAssemblyFixture.cs'),(Join-Path $PSScriptRoot 'PreferenceCheck.cs')) -ReferencedAssemblies $refs
try {[PreferenceCheck]::Run($root)}
catch {throw $_.Exception.GetBaseException().ToString()}
