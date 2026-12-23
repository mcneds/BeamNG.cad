param(
    [Parameter(Mandatory=$true)][string]$AddinDirectory,
    [Parameter(Mandatory=$true)][string]$Config,
    [string]$SolidWorks = 'C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\sldworks.exe',
    [switch]$WithoutTiming,
    [switch]$HoldBeforeExport
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $AddinDirectory
try {
$configPath = (Resolve-Path -LiteralPath $Config).Path
$destination = Split-Path -Parent $configPath
$started = Join-Path $destination 'started.json'
if (Test-Path -LiteralPath $started) { throw 'Use a fresh benchmark configuration directory.' }
$addin = (Resolve-Path -LiteralPath (Join-Path $AddinDirectory 'beamng.cad.dll')).Path
$server = 'HKCU:\Software\Classes\CLSID\{CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60}\InprocServer32'
$keys = @($server, (Join-Path $server '1.0.0.0'))
$registration = foreach ($key in $keys) {
    [pscustomobject]@{ Key = $key; CodeBase = (Get-ItemProperty -LiteralPath $key -Name CodeBase).CodeBase }
}
$registration | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $destination 'prior-registration.json')
$previousConfig = $env:BEAMNG_CAD_PERF_CONFIG
$previousTiming = $env:BEAMNG_CAD_PERF_DIR
$previousHold = $env:BEAMNG_CAD_PERF_HOLD
try {
    foreach ($entry in $registration) {
        Set-ItemProperty -LiteralPath $entry.Key -Name CodeBase -Value ('file:///' + $addin.Replace('\','/'))
    }
    $env:BEAMNG_CAD_PERF_CONFIG = $configPath
    $env:BEAMNG_CAD_PERF_DIR = if ($WithoutTiming) { $null } else { $destination }
    $env:BEAMNG_CAD_PERF_HOLD = if ($HoldBeforeExport) { '1' } else { $null }
    $process = Start-OwnedSolidWorks -Executable $SolidWorks
    $process.Id | Set-Content -LiteralPath (Join-Path $destination 'solidworks.pid')
    Write-Output "Started isolated SolidWorks process $($process.Id)."
    $deadline = [DateTime]::UtcNow.AddMinutes(3)
    $loadAfter = [DateTime]::UtcNow.AddSeconds(20)
    $loadAttempted = $false
    while (!(Test-Path -LiteralPath $started)) {
        if ($process.HasExited) { throw 'The isolated SolidWorks process exited before loading the performance add-in.' }
        if ([DateTime]::UtcNow -ge $deadline) { throw 'SolidWorks did not load the performance add-in within three minutes.' }
        $process.Refresh()
        if (!$loadAttempted -and [DateTime]::UtcNow -ge $loadAfter -and $process.MainWindowHandle -ne [IntPtr]::Zero -and $process.Responding) {
            & (Join-Path $PSScriptRoot 'Invoke-SolidWorksPerformance.ps1') `
                -SolidWorksProcessId $process.Id -AddinDirectory $AddinDirectory -Action Load
            $loadAttempted = $?
            $loadAfter = [DateTime]::UtcNow.AddSeconds(5)
        }
        if (Test-Path -LiteralPath (Join-Path $destination 'startup-error.txt')) {
            throw (Get-Content -LiteralPath (Join-Path $destination 'startup-error.txt') -Raw)
        }
        Start-Sleep -Milliseconds 500
    }
    $result = Get-Content -LiteralPath $started -Raw | ConvertFrom-Json
    if ($result.Pid -ne $process.Id -or !$result.InProcess) { throw 'The benchmark started in a different process.' }
} finally {
    foreach ($entry in $registration) { Set-ItemProperty -LiteralPath $entry.Key -Name CodeBase -Value $entry.CodeBase }
    $env:BEAMNG_CAD_PERF_CONFIG = $previousConfig
    $env:BEAMNG_CAD_PERF_DIR = $previousTiming
    $env:BEAMNG_CAD_PERF_HOLD = $previousHold
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease -ReturnForAttachment }
