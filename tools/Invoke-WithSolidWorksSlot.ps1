[CmdletBinding(DefaultParameterSetName='Run')]
param([Parameter(Mandatory,ParameterSetName='Status')][switch]$Status,
      [Parameter(Mandatory,ParameterSetName='Run')][string]$Purpose,
      [Parameter(ParameterSetName='Run')][string]$BuildDirectory,
      [Parameter(ParameterSetName='Run')][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSha256,
      [Parameter(Mandatory,ParameterSetName='Run')][scriptblock]$Action,
      [Parameter(ParameterSetName='Run')][ValidateRange(0,86400)][int]$WaitSeconds=300)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
if ($Status) { Get-SolidWorksSlot; return }
$pin = @{}
if ($ExpectedSha256) { $pin.ExpectedSha256 = $ExpectedSha256 }
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $Purpose -BuildDirectory $BuildDirectory -WaitSeconds $WaitSeconds @pin
try { & $Action } finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
