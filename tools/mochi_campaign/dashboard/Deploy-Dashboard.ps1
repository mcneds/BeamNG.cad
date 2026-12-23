<#
.SYNOPSIS
Deploy the private Mochi campaign dashboard Worker to Cloudflare.
#>
param([switch]$EnableDiscord)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path "$PSScriptRoot\..\..\..").Path
. "$repo\tools\Enter-DevelopmentStorage.ps1" -RunName mochi-dashboard-deploy
$env:WRANGLER_LOG_PATH = Join-Path $env:BEAMNG_CAD_RUN_ROOT 'wrangler.log'
$wrangler = "$repo\website\node_modules\.bin\wrangler.cmd"
$config = "$PSScriptRoot\wrangler.jsonc"
$identity = & $wrangler whoami 2>&1 | Out-String
if ($LASTEXITCODE -ne 0 -or $identity -notmatch 'logged in with|authenticated with') {
    throw 'Sign into the target Cloudflare account with Wrangler before deploying.'
}
$secrets = @{}
if ($EnableDiscord) {
    foreach ($name in 'MOCHI_DISCORD_CLIENT_ID','MOCHI_DISCORD_OWNER_ID','MOCHI_DISCORD_CLIENT_SECRET') {
        $value = [Environment]::GetEnvironmentVariable($name)
        if (!$value) { $value = [Environment]::GetEnvironmentVariable($name,'User') }
        if (!$value) { throw "Missing $name" }
        if ($name.EndsWith('_ID') -and $value -notmatch '^\d{15,22}$') { throw "Invalid $name" }
        $secrets[$name] = $value
    }
}
$settingsDir = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'config\mochi-dashboard'
[void][IO.Directory]::CreateDirectory($settingsDir)
foreach ($name in 'MOCHI_PUBLISH_TOKEN','SESSION_KEY') {
    $file = Join-Path $settingsDir "$name.dpapi"
    if (!(Test-Path -LiteralPath $file)) {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        $secure = ConvertTo-SecureString ([Convert]::ToBase64String($bytes)) -AsPlainText -Force
        $secure | ConvertFrom-SecureString | Set-Content -LiteralPath $file -Encoding ASCII
    }
    $secure = Get-Content -LiteralPath $file -Raw | ForEach-Object { ConvertTo-SecureString $_.Trim() }
    $secrets[$name] = [Net.NetworkCredential]::new('', $secure).Password
}
& $wrangler deploy --config $config
if ($LASTEXITCODE -ne 0) { throw 'Worker deployment failed.' }
($secrets | ConvertTo-Json -Compress) | & $wrangler secret bulk --config $config
if ($LASTEXITCODE -ne 0) { throw 'Worker credential setup failed.' }
