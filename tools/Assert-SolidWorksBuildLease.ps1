# MSBuild and RegAsm run in child processes. Verify the live lease holder is their ancestor.
param([Parameter(Mandatory)][string]$TargetPath)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$status = Get-SolidWorksSlot
$holder = $status.lastReceipt
if ($status.status -ne 'reserved' -or !$holder -or $holder.released -or $status.solidWorksPids.Count) {
    throw 'solidworks_slot_busy: use Invoke-WithSolidWorksSlot.ps1 around the registering build or clean.'
}
if ($holder.dll -is [string] -and $holder.dll -and [IO.Path]::GetFullPath($TargetPath) -ne $holder.dll) {
    throw 'solidworks_build_mismatch: registration target differs from the reserved build.'
}
$process = Get-Process -Id $PID
while ($process -and $process.Id -ne $holder.ownerPid) {
    $id = (Get-CimInstance Win32_Process -Filter "ProcessId=$($process.Id)").ParentProcessId
    if (!$id) { break }
    $parent = Get-Process -Id $id -ErrorAction SilentlyContinue
    if (!$parent -or $parent.StartTime -gt $process.StartTime) { break }
    $process = $parent
}
if ($process.Id -ne $holder.ownerPid -or $process.StartTime.ToUniversalTime().ToString('o') -ne $holder.ownerStarted) {
    throw 'solidworks_slot_busy: another process owns the reservation. Run the registering build inside its own slot.'
}
