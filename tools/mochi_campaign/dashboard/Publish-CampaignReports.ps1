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
$previousPrompt = $env:GIT_TERMINAL_PROMPT
$failed = $false

Push-Location $repositoryRoot
try {
    $env:GIT_TERMINAL_PROMPT = '0'
    $reference = git @publicGit ls-remote --exit-code $repository refs/heads/main
    if ($LASTEXITCODE -or $reference -cnotmatch '^([0-9a-f]{40})\s+refs/heads/main$') {
        throw 'Unable to resolve the public main revision'
    }
    $revision = $Matches[1]
    $present = $revision | git cat-file --batch-check='%(objecttype)'
    if ($LASTEXITCODE) { throw 'Unable to read the local Git object store' }
    if ($present -ne 'commit') {
        git @publicGit fetch --no-tags --no-write-fetch-head --recurse-submodules=no $repository $revision
        if ($LASTEXITCODE) { throw 'Unable to fetch the pinned public commit' }
    }
    $commonDirectory = git rev-parse --path-format=absolute --git-common-dir
    if ($LASTEXITCODE) { throw 'Unable to locate the campaign slice database' }
    $database = Join-Path $commonDirectory 'campaign-slices.sqlite'

    if (!$Preview) {
        if (!$DevelopmentRoot) { throw 'Specify the configured development storage root' }
        $tokenPath = Join-Path $DevelopmentRoot 'config/mochi-dashboard/MOCHI_PUBLISH_TOKEN.dpapi'
        $secure = ConvertTo-SecureString ((Get-Content -LiteralPath $tokenPath -Raw).Trim())
        $headers = @{Authorization = 'Bearer ' + [Net.NetworkCredential]::new('', $secure).Password}
    }

    $reports = @(
        @{
            Name = 'campaign-registry'
            Receipt = 'X-Campaign-Registry-Digest'
            Generate = {
                $projected = & $Node (Join-Path $PSScriptRoot 'registry-report.mjs') $revision
                if ($LASTEXITCODE) { throw 'Registry projection failed' }
                $snapshotJson = $projected -join "`n"
                $snapshot = $snapshotJson | ConvertFrom-Json
                if ($snapshot.revision -ne $revision) { throw 'Registry revision does not match the requested commit' }
                '{"observed":"' + $observed + '","digest":"' + $revision + '","snapshot":' + $snapshotJson + '}'
            }
        },
        @{
            Name = 'campaign-work'
            Receipt = 'X-Campaign-Work-Digest'
            Generate = {
                $projected = & $Python -B (Join-Path $PSScriptRoot 'campaign_work.py') --revision $revision --database $database --observed $observed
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
    $env:GIT_TERMINAL_PROMPT = $previousPrompt
    Pop-Location
}
if ($failed) { exit 1 }
