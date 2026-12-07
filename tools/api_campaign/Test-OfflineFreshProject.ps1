param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$RunDirectory)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $RunDirectory).Path
[void][Reflection.Assembly]::LoadFrom((Join-Path $BuildDirectory 'beamng.cad.dll'))
$seed=Join-Path $root 'native-project.json'
$document=(Get-Content -Raw -LiteralPath $seed|ConvertFrom-Json).SourceDocument
$profile=$seed+'.profile.json'
$token=[Threading.CancellationToken]::None
$layout=[Collections.Generic.Dictionary[string,string]]::new()
$choices=Get-Content -Raw -LiteralPath (Join-Path $root 'layout-choices.json')|ConvertFrom-Json
foreach($p in $choices.PSObject.Properties){$layout.Add($p.Name,$p.Value)}
function Review($doc,$source){[BeamNG.Cad.Preparation.FreshProjectCreation]::Review($doc,$source)}
foreach($mode in 'authored','legacy','layout'){
    $destination=Join-Path $root ("api-"+$mode+'.beamng-project.json')
    if($mode -eq 'layout'){
        $plan=Review $document $seed
        $result=$plan.Create($destination,$mode,$token,$layout)
    }else{
        $plan=[BeamNG.Cad.Preparation.FreshProjectCreation]::Review($document)
        $result=$plan.Create($destination,$mode,$token,$null)
    }
    $result|ConvertTo-Json -Depth 10|Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root ("api-"+$mode+'-receipt.json'))
}
$guardDir=Join-Path $root 'fresh-guards'
[void][IO.Directory]::CreateDirectory($guardDir)
$unused=Join-Path $guardDir 'rejected.json'
function MustReject($id,[scriptblock]$action){
    try { $null=& $action; throw "Unexpected acceptance of $id" } catch {
        $errorDetail=$_.Exception.GetBaseException()
        if (!($errorDetail.Message.StartsWith($id+':') -or ($id -eq 'cancelled' -and $errorDetail -is [OperationCanceledException]))) {throw}
    }
    if ((Test-Path -LiteralPath $unused) -or (Test-Path -LiteralPath ($unused+'.profile.json'))) { throw 'Rejected request published files' }
    $id
}
$blockers=@()
$docCopy=Join-Path $guardDir 'saved.SLDASM'
[IO.File]::WriteAllText($docCopy,'Closed document fixture')
$plan=[BeamNG.Cad.Preparation.FreshProjectCreation]::Review($docCopy)
[IO.File]::AppendAllText($docCopy,' edited')
$blockers+=MustReject 'stale_document' {$plan.Create($unused,'authored',$token,$null)}
$plan=[BeamNG.Cad.Preparation.FreshProjectCreation]::Review($document)
$blockers+=MustReject 'invalid_mode' {$plan.Create($unused,'unknown',$token,$null)}
$blockers+=MustReject 'cancelled' {$plan.Create($unused,'authored',[Threading.CancellationToken]::new($true),$null)}
$seedCopy=Join-Path $guardDir 'seed.json'
Copy-Item -LiteralPath $seed -Destination $seedCopy
$plan=Review $document $seedCopy
[IO.File]::AppendAllText($seedCopy,' ')
$blockers+=MustReject 'stale_project' {$plan.Create($unused,'layout',$token,$layout)}
$plan=Review $document $seedCopy
Copy-Item -LiteralPath $profile -Destination ($seedCopy+'.profile.json')
$blockers+=MustReject 'stale_profile' {$plan.Create($unused,'layout',$token,$layout)}
$plan=Review $docCopy $seedCopy
$blockers+=MustReject 'wrong_document' {$plan.Create($unused,'layout',$token,$layout)}
$plan=Review $document $seedCopy
$bad=[Collections.Generic.Dictionary[string,string]]::new()
$bad.Add('missing category','missing option')
$blockers+=MustReject 'invalid_layout' {$plan.Create($unused,'layout',$token,$bad)}
@{blockers=$blockers;process=$PID}|ConvertTo-Json|Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'fresh-api-guards.json')
