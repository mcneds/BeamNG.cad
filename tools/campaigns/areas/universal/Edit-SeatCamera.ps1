param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$Snapshot,
    [Parameter(Mandatory)][string]$Destination,
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\SeatCamera.ps1"
$session = New-SeatCameraDialog $Manifest $Snapshot
try {
    if ($session.Form.ShowDialog() -eq 'OK') {
        Save-SeatCameraCapture $session $Destination | ConvertTo-Json -Depth 10
    }
} finally { $session.Form.Dispose() }
