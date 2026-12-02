param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')]
    [string]$RunName
)

$storageRoot = $env:BEAMNG_CAD_DEV_ROOT
if (-not $storageRoot) {
    $storageRoot = [Environment]::GetEnvironmentVariable('BEAMNG_CAD_DEV_ROOT', 'User')
}
if ($storageRoot -notmatch '^[a-zA-Z]:[\\/]') {
    throw 'Configure BEAMNG_CAD_DEV_ROOT with an absolute path on the development drive.'
}
$storageRoot = [IO.Path]::GetFullPath($storageRoot)
$storageDrive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($storageRoot))
if ($storageDrive.Name.TrimEnd('\') -eq $env:SystemDrive) {
    throw "Development storage cannot use the Windows system drive at $storageRoot."
}
if (-not (Test-Path -LiteralPath $storageRoot -PathType Container)) {
    throw "Development storage is unavailable at $storageRoot."
}
if ($storageDrive.AvailableFreeSpace -lt 8GB) {
    throw "Development storage needs 8 GiB free before starting a run at $storageRoot."
}

$id = '{0}-{1}-{2}' -f $RunName, [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss'), [Guid]::NewGuid().ToString('N').Substring(0, 8)
$runDirectory = Join-Path $storageRoot "runs\$id"
$scratch = Join-Path $runDirectory 'scratch'
$cache = Join-Path $storageRoot 'cache'
$settings = @{
    TEMP = $scratch
    TMP = $scratch
    TMPDIR = $scratch
    PIP_CACHE_DIR = Join-Path $cache 'pip'
    npm_config_cache = Join-Path $cache 'npm'
    NUMBA_CACHE_DIR = Join-Path $cache 'numba'
    MPLCONFIGDIR = Join-Path $cache 'matplotlib'
}
foreach ($path in ($settings.Values | Sort-Object -Unique)) {
    [void][IO.Directory]::CreateDirectory($path)
}
foreach ($setting in $settings.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($setting.Key, $setting.Value, 'Process')
}
$env:BEAMNG_CAD_DEV_ROOT = $storageRoot
$env:BEAMNG_CAD_RUN_ROOT = $runDirectory
Write-Output $runDirectory
