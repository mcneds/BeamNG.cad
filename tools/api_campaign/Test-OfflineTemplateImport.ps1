param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$RunDirectory,
      [Parameter(Mandatory)][string]$TemplateReceipt)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $RunDirectory).Path
[void][Reflection.Assembly]::LoadFrom((Join-Path $BuildDirectory 'beamng.cad.dll'))
$seed=Join-Path $root 'import-input.json'
$path=Join-Path $root 'import-api-project.json'
$settings=Join-Path $root 'settings.xml'
$template=(Resolve-Path -LiteralPath $TemplateReceipt).Path
$archiveRoot=Split-Path $template
function Pin([string]$f) { (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLowerInvariant() }
$templatePin=Pin $template
$snapshotPin=Pin (Join-Path $archiveRoot 'project.snapshot.json')
$token=[Threading.CancellationToken]::None
function Submit([string]$file,[string]$pin,[string]$importedPin,[string]$groupsPin,$cancellation) {
    $job=[BeamNG.Cad.Preparation.PhysicsTemplateImport]::ApplyAsync($file,$pin,$template,$importedPin,$groupsPin,$cancellation,$settings,$null)
    $job.GetAwaiter().GetResult()
}
function Reject([string]$errorCode,[scriptblock]$action,[string]$file) {
    $before=Pin $file
    try { $null=& $action; throw "Unexpected acceptance of $errorCode" } catch {
        $cause=$_.Exception.GetBaseException()
        if (!($cause.Message.StartsWith($errorCode+':') -or ($errorCode -eq 'cancelled' -and $cause -is [OperationCanceledException]) -or
             ($errorCode -eq 'fork_failed' -and $cause.Message.Contains('A template fork needs a new project identity')))) { throw }
    }
    if ((Pin $file) -ne $before) { throw "$errorCode changed the saved project" }
    $errorCode
}
if (Test-Path -LiteralPath $path) {
    if ((Pin $path) -ne (Pin $seed)) { throw "The previous caller already saved a result" }
} else { Copy-Item -LiteralPath $seed -Destination $path -ErrorAction Stop }
$pin=Pin $path
$invalid='0'*64
$full=Join-Path $root 'import-button-project.json'
$conflict=Join-Path $root 'import-identity-conflict.json'
$doc=Get-Content -Raw -LiteralPath $seed|ConvertFrom-Json
$doc.Identity=(Get-Content -Raw -LiteralPath $template|ConvertFrom-Json).identity
[IO.File]::WriteAllText($conflict,($doc|ConvertTo-Json -Depth 100))
$before=@(Get-ChildItem (Join-Path $root 'builds') -Directory -Filter 'template-fork-*'|ForEach-Object Name)
$blockers=@(
    Reject 'stale_project' { Submit $path $invalid $templatePin $snapshotPin $token } $path
    Reject 'stale_template' { Submit $path $pin $invalid $snapshotPin $token } $path
    Reject 'stale_template_snapshot' { Submit $path $pin $templatePin $invalid $token } $path
    Reject 'cancelled' { Submit $path $pin $templatePin $snapshotPin ([Threading.CancellationToken]::new($true)) } $path
    Reject 'project_not_empty' { Submit $full (Pin $full) $templatePin $snapshotPin $token } $full
    Reject 'fork_failed' { Submit $conflict (Pin $conflict) $templatePin $snapshotPin $token } $conflict
)
$after=@(Get-ChildItem (Join-Path $root 'builds') -Directory -Filter 'template-fork-*'|ForEach-Object Name)
if (Compare-Object $before $after) {throw 'Failed import left a partial fork'}
$result=Submit $path $pin $templatePin $snapshotPin $token
$result|ConvertTo-Json|Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'import-api-receipt.json')
@{blockers=$blockers;process=$PID;template=$template}|ConvertTo-Json|Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'import-api-guards.json')
