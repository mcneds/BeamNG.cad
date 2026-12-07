<#
.SYNOPSIS
Build and record three final-drive ratios from a pinned, published capture with SolidWorks closed.
#>
param(
    [Parameter(Mandatory)][string]$Capture,
    [Parameter(Mandatory)][string]$Snapshot,
    [Parameter(Mandatory)][string]$Device,
    [Parameter(Mandatory)][double[]]$Ratios,
    [Parameter(Mandatory)][string]$CalibrationPython,
    [string]$CgalPython,
    [Parameter(Mandatory)][string]$GameDirectory,
    [Parameter(Mandatory)][string]$WorkerDirectory,
    [string]$PackageRoot,
    [ValidateRange(1,86400)][int]$StartupTimeout = 180,
    [string]$Scenario = 'acceleration'
)
$ErrorActionPreference = 'Stop'
if (!$env:BEAMNG_CAD_RUN_ROOT) { throw 'Initialize development storage for a fresh run first.' }
if ($Ratios.Count -ne 3 -or @($Ratios | Select-Object -Unique).Count -ne 3) { throw 'Supply three distinct final-drive ratios.' }
foreach ($ratio in $Ratios) {
    if ([double]::IsNaN($ratio) -or [double]::IsInfinity($ratio) -or $ratio -le 0) { throw 'Ratios must be positive and finite.' }
}
$root = Join-Path $env:BEAMNG_CAD_RUN_ROOT 'sweep'
if (Test-Path -LiteralPath $root) { throw "Choose a fresh run. The existing sweep is at $root" }
if (Get-Process SLDWORKS -ErrorAction SilentlyContinue) { throw 'Close SolidWorks before the offline acceptance run.' }
$null = New-Item -ItemType Directory -Path $root
$env:OPENBLAS_NUM_THREADS = '1'
$env:PYTHONHASHSEED = '0'
$invariant = [Globalization.CultureInfo]::InvariantCulture

function Invoke-SweepWorker([string]$Script, [string[]]$WorkerArguments, [string]$Log) {
    # The worker may write progress and warnings to stderr on a successful run.
    $ErrorActionPreference = 'Continue'
    & $CalibrationPython -B $Script @WorkerArguments *> $Log
    if ($LASTEXITCODE -ne 0) {
        Get-Content -LiteralPath $Log -Tail 4 | Write-Output
        throw "Worker exited $LASTEXITCODE. See $Log"
    }
}

if (!$PackageRoot -and !$CgalPython) { throw 'Supply the CGAL interpreter for a new build.' }
$packages = @()
foreach ($ratio in $Ratios) {
    if (Get-Process SLDWORKS -ErrorAction SilentlyContinue) { throw 'SolidWorks opened before a variant build.' }
    $value = $ratio.ToString('R', $invariant)
    if ($PackageRoot) {
        $package = Join-Path $PackageRoot "ratio-$value"
        $receipt = Get-Content -LiteralPath (Join-Path $package 'capture-build.json') -Raw | ConvertFrom-Json
        if ($receipt.snapshot -cne $Snapshot -or $receipt.deviceId -cne $Device -or
            $receipt.requestedRatio -ne $ratio -or [Math]::Abs([double]$receipt.effectiveRatio) -ne $ratio) { throw "Package receipt differs for ratio $value" }
        $packages += $package
        continue
    }
    $package = Join-Path $root "ratio-$value"
    Invoke-SweepWorker (Join-Path $WorkerDirectory 'vehicle_capture.py') @(
        'build', $Capture, '--snapshot', $Snapshot, '--device', $Device, '--ratio', $value,
        '--cgal', $CgalPython, '--output', $package
    ) (Join-Path $root "build-$value.log")
    $packages += $package
}
if (Get-Process SLDWORKS -ErrorAction SilentlyContinue) { throw 'SolidWorks opened during the offline builds.' }

$auditArguments = @('--capture', $Capture, '--snapshot', $Snapshot)
foreach ($package in $packages) {
    $label = Split-Path $package -Leaf
    $profile = Join-Path $root "profile-$label"
    $recording = Join-Path $root "recording-$label"
    $receipt = Get-Content (Join-Path $package 'capture-build.json') -Raw | ConvertFrom-Json
    if ($Scenario -in @('acceleration', 'settle')) {
        $cli = Join-Path $WorkerDirectory 'harness_jobs.py'
        $plan = Join-Path $root "plan-$label.json"
        & $CalibrationPython -B $cli test.plan $package --revision $receipt.revision --scenario $Scenario | Set-Content -Encoding UTF8 $plan
        if ($LASTEXITCODE) { throw "Planning failed for $label. See $plan" }
        $store = Join-Path $root 'jobs'
        $job = & $CalibrationPython -B $cli test.run --store $store --request-id $label --plan $plan --package $package --game $GameDirectory --profile $profile --startup-timeout $StartupTimeout --wait 2> (Join-Path $root "run-$label.log")
        if ($LASTEXITCODE) { throw "Recording failed for $label. $job" }
        $jobId = ($job | ConvertFrom-Json).jobId
        $result = & $CalibrationPython -B $cli test.result $jobId --store $store
        if ($LASTEXITCODE) { throw "Evidence verification failed for $label. $result" }
        $recording = Split-Path -Parent (($result | ConvertFrom-Json).repeats[0].path)
    } else {
        # Existing callers can request scenarios outside the current job protocol.
        Invoke-SweepWorker (Join-Path $WorkerDirectory 'runtime_record.py') @(
            $package, '--revision', $receipt.revision, '--scenario', $Scenario, '--game', $GameDirectory,
            '--profile', $profile, '--output', $recording
        ) (Join-Path $root "run-$label.log")
    }
    $auditArguments += @('--pair', $package, $recording)
}

$audit = Join-Path $root 'sweep.json'
& $CalibrationPython -B (Join-Path $PSScriptRoot 'check_sweep.py') @auditArguments | Set-Content -Encoding UTF8 $audit
if ($LASTEXITCODE) { throw "Sweep evidence verification failed in $root" }
Get-Item -LiteralPath $audit | Select-Object -ExpandProperty FullName
