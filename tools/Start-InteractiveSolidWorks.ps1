# Rider's Run profile. Use the resulting CAD PID for an explicit debugger attach.
param([string]$BuildDirectory = (Join-Path $PSScriptRoot '../beamng.cad/bin/Debug/net472'))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose 'Interactive SolidWorks' -BuildDirectory $BuildDirectory
try {
    & "$PSScriptRoot/Register-CurrentUser.ps1" -OutputDirectory $BuildDirectory
    $app = Start-OwnedSolidWorks -RequireRegisteredBuild -Visible
    Write-Output "SolidWorks PID $($app.Id). Close this session to return the workstation reservation."
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
