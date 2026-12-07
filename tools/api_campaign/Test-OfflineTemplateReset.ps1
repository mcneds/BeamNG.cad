param([Parameter(Mandatory)][string]$RunDirectory)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.IO;
using System.Threading;
public sealed class ResetInterruption : IProgress<string>
{
    readonly string project;
    readonly CancellationTokenSource cancellation;
    int fired;
    public ResetInterruption(string project, CancellationTokenSource cancellation)
    { this.project=project; this.cancellation=cancellation; }
    public void Report(string message)
    {
        if (Interlocked.Exchange(ref fired, 1) != 0) return;
        if (cancellation != null) cancellation.Cancel();
        else File.AppendAllText(project, " ");
    }
}
public sealed class TemplateResetLog : IProgress<string>
{
    readonly string path;
    public TemplateResetLog(string path) { this.path=path; }
    public void Report(string message) { lock(this) File.AppendAllText(path, message+Environment.NewLine); }
}
"@
$root = $RunDirectory
$log = New-Object TemplateResetLog (Join-Path $root 'reset-worker.log')
$seed = Join-Path $root 'native-project.json'
$path = Join-Path $root 'reset-api-project.json'
Copy-Item -LiteralPath $seed -Destination $path
$settings = Join-Path $root 'settings.xml'
$template = (Get-Content -Raw -LiteralPath $path | ConvertFrom-Json).PhysicsTemplateReceipt
function Pin([string]$file) { (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
$projectPin = Pin $seed
$templatePin = Pin $template
$snapshotPin = Pin (Join-Path (Split-Path $template) 'project.snapshot.json')
$foreign = '0' * 64
$token = [Threading.CancellationToken]::None
$cancelled = New-Object Threading.CancellationToken($true)
function Reset-Project($projectSha, $templateSha, $snapshotSha, $cancellation) {
    $task = [BeamNG.Cad.Preparation.ImportedTemplateReset]::ApplyAsync($path, $projectSha, $templateSha, $snapshotSha, $cancellation, $settings, $log)
    $task.GetAwaiter().GetResult()
}
$blockers = foreach ($case in @(
    @('stale_project', $foreign, $templatePin, $snapshotPin, $token),
    @('stale_template', $projectPin, $foreign, $snapshotPin, $token),
    @('stale_template_snapshot', $projectPin, $templatePin, $foreign, $token),
    @('cancelled', $projectPin, $templatePin, $snapshotPin, $cancelled)
)) {
    try {
        $null = Reset-Project $case[1] $case[2] $case[3] $case[4]
        throw "Unexpected acceptance of $($case[0])"
    } catch {
        $cause = $_.Exception.GetBaseException()
        if (!($cause.Message.StartsWith($case[0] + ':') -or ($case[0] -eq 'cancelled' -and $cause -is [OperationCanceledException]))) { throw }
    }
    if ((Pin $path) -ne $projectPin) { throw "Rejected reset changed the project" }
    $case[0]
}
$race = Join-Path $root 'reset-racing-project.json'
$exports = Join-Path $root 'exports'
foreach ($interrupt in 'concurrent_edit','interrupted') {
    Copy-Item -LiteralPath $seed -Destination $race -Force
    $cts = New-Object Threading.CancellationTokenSource
    try {
        $callback = if ($interrupt -eq 'interrupted') { [ResetInterruption]::new($race, $cts) } else { [ResetInterruption]::new($race, $null) }
        $task = [BeamNG.Cad.Preparation.ImportedTemplateReset]::ApplyAsync($race, $projectPin, $templatePin, $snapshotPin, $cts.Token, $settings, $callback)
        try {
            $null = $task.GetAwaiter().GetResult()
            throw "Reset accepted $interrupt"
        } catch {
            $failure = $_.Exception.GetBaseException()
            if ($interrupt -eq 'interrupted' -and $failure -isnot [OperationCanceledException]) { throw }
            if ($interrupt -eq 'concurrent_edit' -and !$failure.Message.StartsWith('stale_project:')) { throw }
        }
        if ($interrupt -eq 'interrupted') {
            if ((Pin $race) -ne $projectPin) { throw 'Interrupted reset modified the saved project' }
        } else {
            $original = [IO.File]::ReadAllBytes($seed)
            $edited = [IO.File]::ReadAllBytes($race)
            if ($edited.Length -ne $original.Length+1 -or $edited[-1] -ne 32 -or
                [Convert]::ToBase64String($edited,0,$original.Length) -ne [Convert]::ToBase64String($original)) { throw 'Concurrent project edit lost' }
        }
        if ((Test-Path ($race+'.template-reset-backups')) -or @(Get-ChildItem -LiteralPath $exports -Filter 'template-reset-*').Count) { throw 'Rejected reset left a backup or partial package' }
        $blockers += $interrupt
    } finally { $cts.Dispose() }
}
$receipt = Reset-Project $projectPin $templatePin $snapshotPin $token
$receipt | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'reset-api-receipt.json')
@{blockers=$blockers;process=$PID} | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'reset-api-guards.json')
