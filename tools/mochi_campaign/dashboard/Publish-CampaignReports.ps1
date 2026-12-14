param(
    [string]$DevelopmentRoot = $env:BEAMNG_CAD_DEV_ROOT,
    [string]$Node = 'node',
    [string]$Python = 'python',
    [switch]$Preview
)

$ErrorActionPreference = 'Stop'
$repository = 'https://github.com/mcneds/BeamNG.cad.git'
$publicGit = @('-c', 'credential.helper=', '-c', 'core.askPass=', '-c', 'http.extraHeader=', '-c', 'http.followRedirects=false')
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$observed = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
$failed = $false
if (!$DevelopmentRoot) { throw 'Specify the configured development storage root' }
$transport = Join-Path $DevelopmentRoot 'config/mochi-dashboard/public-registry.git'
$gitEnvironment = @{
    GIT_CONFIG_NOSYSTEM = '1'; GIT_CONFIG_GLOBAL = 'NUL'; GIT_CONFIG_SYSTEM = $null
    GIT_CONFIG = $null; GIT_CONFIG_COUNT = $null; GIT_CONFIG_PARAMETERS = $null
    GIT_DIR = $null; GIT_COMMON_DIR = $null; GIT_WORK_TREE = $null; GIT_OBJECT_DIRECTORY = $null
    GIT_ASKPASS = $null; SSH_ASKPASS = $null; GIT_TERMINAL_PROMPT = '0'; GIT_NO_REPLACE_OBJECTS = '1'
    GIT_SSL_NO_VERIFY = $null
    GIT_ALTERNATE_OBJECT_DIRECTORIES = $null
}
$previousEnvironment = @{}

function Read-RegistryProjection([string]$Revision) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = (Get-Command $Node -CommandType Application | Select-Object -First 1).Source
    $start.Arguments = '"' + (Join-Path $PSScriptRoot 'registry-report.mjs') + '" ' + $Revision + ' --manifest-proof'
    $start.WorkingDirectory = $transport
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.StandardOutputEncoding = [Text.UTF8Encoding]::new($false, $true)
    $process = [Diagnostics.Process]::Start($start)
    try {
        $output = $process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        if ($process.ExitCode) { throw 'Registry projection failed' }
        return $output
    } finally {
        $process.Dispose()
    }
}

Push-Location $repositoryRoot
try {
    $commonDirectory = git rev-parse --path-format=absolute --git-common-dir
    if ($LASTEXITCODE) { throw 'Unable to locate the campaign slice database' }
    $database = Join-Path $commonDirectory 'campaign-slices.sqlite'
    $gitEnvironment.GIT_ALTERNATE_OBJECT_DIRECTORIES = Join-Path $commonDirectory 'objects'
    foreach ($name in $gitEnvironment.Keys) {
        $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $gitEnvironment[$name])
    }
    if (!(Test-Path -LiteralPath $transport)) {
        git init --bare --quiet '--template=' $transport
        if ($LASTEXITCODE) { throw 'Unable to initialize the isolated public Git store' }
    }
    $config = Join-Path $transport 'config'
    $keys = git config --file $config --no-includes --name-only --list
    if ($LASTEXITCODE -or ($keys | Where-Object { $_ -notin @('core.repositoryformatversion','core.filemode','core.bare','core.symlinks','core.ignorecase','core.logallrefupdates') })) {
        throw 'Unexpected configuration in the isolated public Git store'
    }
    $reference = git "--git-dir=$transport" @publicGit ls-remote --exit-code $repository refs/heads/main
    if ($LASTEXITCODE -or $reference -cnotmatch '^([0-9a-f]{40})\s+refs/heads/main$') {
        throw 'Unable to resolve the public main revision'
    }
    $revision = $Matches[1]
    $present = $revision | git "--git-dir=$transport" cat-file --batch-check='%(objecttype)'
    if ($LASTEXITCODE) { throw 'Unable to read the isolated Git object store' }
    if ($present -ne 'commit') {
        git "--git-dir=$transport" @publicGit fetch --no-tags --no-write-fetch-head --recurse-submodules=no $repository $revision
        if ($LASTEXITCODE) { throw 'Unable to fetch the pinned public commit' }
    }
    git "--git-dir=$transport" update-ref refs/heads/main $revision
    if ($LASTEXITCODE) { throw 'Unable to cache the pinned public commit' }

    if (!$Preview) {
        $tokenPath = Join-Path $DevelopmentRoot 'config/mochi-dashboard/MOCHI_PUBLISH_TOKEN.dpapi'
        $secure = ConvertTo-SecureString ((Get-Content -LiteralPath $tokenPath -Raw).Trim())
        $headers = @{Authorization = 'Bearer ' + [Net.NetworkCredential]::new('', $secure).Password}
    }

    $reports = @(
        @{
            Name = 'campaign-registry'
            Receipt = 'X-Campaign-Registry-Digest'
            Generate = {
                $projection = (Read-RegistryProjection $revision).Trim()
                $report = $projection | ConvertFrom-Json
                if ($report.revision -ne $revision) { throw 'Registry revision does not match the requested commit' }
                '{"observed":"' + $observed + '","digest":"' + $revision + '","proof":' + ($report.proof | ConvertTo-Json -Depth 5 -Compress) + '}'
            }
        },
        @{
            Name = 'campaign-work'
            Receipt = 'X-Campaign-Work-Digest'
            Generate = {
                $projected = & $Python -B (Join-Path $PSScriptRoot 'campaign_work.py') --root $transport --revision $revision --database $database --observed $observed
                if ($LASTEXITCODE) { throw 'Campaign work projection failed' }
                $projected -join "`n"
            }
        }
    )

    foreach ($report in $reports) {
        try {
            $body = & $report.Generate
            $snapshot = $body | ConvertFrom-Json
            if (!$Preview) {
                $url = 'https://mochi.mcneds.dev/api/publish/' + $report.Name
                $response = Invoke-WebRequest -UseBasicParsing -Uri $url -Headers $headers -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -MaximumRedirection 0 -TimeoutSec 20
                if ($response.StatusCode -ne 204 -or $response.Headers[$report.Receipt] -ne $snapshot.digest) {
                    throw 'The publisher did not acknowledge the submitted digest'
                }
            }
            $status = if ($Preview) { 'generated' } else { 'accepted' }
            Write-Output "$($report.Name) $status at $observed from $revision"
        } catch {
            $failed = $true
            $reason = if ($_.Exception.Response) { 'HTTP ' + [int]$_.Exception.Response.StatusCode } else { $_.Exception.GetType().Name }
            Write-Warning "$($report.Name) update failed ($reason)."
        }
    }
} finally {
    $headers = $null
    if ($secure) { $secure.Dispose() }
    foreach ($name in $previousEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name])
    }
    Pop-Location
}
if ($failed) { exit 1 }
