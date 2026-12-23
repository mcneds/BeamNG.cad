<#
.SYNOPSIS
Start the Mochi dashboard evidence publisher on the workstation.
#>
param([switch]$Once, [switch]$InitializeOnly)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path "$PSScriptRoot\..\..\..").Path
. "$repo\tools\Enter-DevelopmentStorage.ps1" -RunName mochi-dashboard-publisher
$file = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'config\mochi-dashboard\MOCHI_PUBLISH_TOKEN.dpapi'
$secure = ConvertTo-SecureString (Get-Content -LiteralPath $file -Raw).Trim()
$env:MOCHI_PUBLISH_TOKEN = [Net.NetworkCredential]::new('', $secure).Password
$env:PYTHONDONTWRITEBYTECODE = '1'
if ($InitializeOnly) { return }
$publishArgs = @("$PSScriptRoot\publish.py")
if ($Once) { $publishArgs += '--once' }
try {
    # Keep the publisher attached to the task. Avoid PowerShell's native stderr error conversion.
    $ErrorActionPreference = 'Continue'
    & python @publishArgs *> (Join-Path $env:BEAMNG_CAD_RUN_ROOT 'publisher.log')
    exit $LASTEXITCODE
} finally {
    Remove-Item Env:MOCHI_PUBLISH_TOKEN -ErrorAction SilentlyContinue
}
