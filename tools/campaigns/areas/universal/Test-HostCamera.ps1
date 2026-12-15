param(
    [string]$Project,
    [Parameter(Mandatory)][string]$AddinDirectory,
    [Parameter(Mandatory)][string]$WorkDirectory,
    [Parameter(Mandatory)][string]$Python,
    [string]$Cgal
)
$ErrorActionPreference = 'Stop'
$Python = (Get-Command -Name $Python -CommandType Application -ErrorAction Stop).Source
if ($Cgal) { $Cgal = (Resolve-Path -LiteralPath $Cgal).Path }
$work = (New-Item -ItemType Directory -Path $WorkDirectory).FullName
$AddinDirectory = (Resolve-Path -LiteralPath $AddinDirectory).Path
$application = Join-Path $PSScriptRoot '../../../../beamng.cad'
$capture = Join-Path $application 'FramePipeline/vehicle_capture.py'
$worker = Join-Path $AddinDirectory 'FramePipeline/component_worker.py'
$assembly = Join-Path $AddinDirectory 'beamng.cad.dll'

function Invoke-HostCheck([string]$Name, [string]$Program, [string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    $log = Join-Path $work "$Name.log"
    Push-Location -LiteralPath $work
    try {
        & $Program @Arguments *> $log
        if ($LASTEXITCODE) { throw "$Name exited with $LASTEXITCODE. See $log" }
    } finally { Pop-Location }
}

if (!$Project) {
    Invoke-HostCheck 'fixture' $Python @('-B', "$PSScriptRoot/stage_host_roadster.py", $work)
    $Project = "$work/roadster.json"
}
$projectFile = (Resolve-Path -LiteralPath $Project).Path
$pin = (Get-FileHash -LiteralPath $projectFile).Hash
$extra = @()
if ($Cgal) { $extra = @('--cgal', $Cgal) }
$sta = @('-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File')
Invoke-HostCheck 'addin' powershell.exe ($sta + @("$PSScriptRoot/Test-AddinSeatEdit.ps1",
    '-AssemblyPath', $assembly, '-Project', $projectFile, '-WorkDirectory', $work))
Invoke-HostCheck 'capture' $Python @('-B', $capture, 'capture', $projectFile,
    '--configuration', 'AnalyticRoadster', '--output', "$work/original")
$parent = "$work/original/capture.json"
$snapshot = (Get-FileHash $parent).Hash.ToLowerInvariant()
Invoke-HostCheck 'standalone' powershell.exe ($sta + @("$PSScriptRoot/Test-SeatCamera.ps1",
    '-Manifest', $parent, '-Snapshot', $snapshot, '-WorkDirectory', $work, '-Python', $Python))
foreach ($mm in 400, 650) {
    $inputFile = "$work/addin-$mm.json"
    Invoke-HostCheck "addin-$mm" $Python (@('-B', $worker, 'vehicle', '--project', $inputFile,
        '--source-project', $inputFile, '--output', "$work/addin-$mm") + $extra)
    $manifest = "$work/seat-$mm/capture.json"
    $snapshot = (Get-FileHash $manifest).Hash.ToLowerInvariant()
    Invoke-HostCheck "offline-$mm" $Python (@('-B', $capture, 'build', $manifest, '--snapshot', $snapshot,
        '--output', "$work/offline-$mm") + $extra)
}
if ((Get-FileHash -LiteralPath $projectFile).Hash -ne $pin) { throw 'Original project changed' }
Invoke-HostCheck 'compare' $Python @('-B', "$PSScriptRoot/check_host_camera.py", $work, $work, "$work/parity.json")
Get-Content "$work/compare.log" -Tail 1
