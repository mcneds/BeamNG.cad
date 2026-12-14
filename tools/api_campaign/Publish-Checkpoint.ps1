<#
.SYNOPSIS
Publish the reviewed API milestone checkpoint to the owner's Mochi dashboard.
#>
param(
    [switch]$Roadmap,
    [string]$Observed
)

$ErrorActionPreference = 'Stop'
$arguments = @('--publish')
if ($Roadmap) {
    if (!$Observed) { throw 'Pass a reviewed UTC observation time with -Roadmap.' }
    $arguments += '--roadmap'
}
if ($Observed) { $arguments += @('--observed', $Observed) }
$file = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'config/mochi-dashboard/MOCHI_PUBLISH_TOKEN.dpapi'
$previous = $env:MOCHI_PUBLISH_TOKEN
try {
    if (!$previous) {
        $secure = ConvertTo-SecureString (Get-Content -LiteralPath $file -Raw).Trim()
        $env:MOCHI_PUBLISH_TOKEN = [Net.NetworkCredential]::new('', $secure).Password
    }
    & python -B "$PSScriptRoot/report.py" @arguments
    if ($LASTEXITCODE) { throw 'Checkpoint publication failed.' }
} finally {
    $env:MOCHI_PUBLISH_TOKEN = $previous
}
