param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$RunDirectory)
$ErrorActionPreference='Stop'
[void][Reflection.Assembly]::LoadFrom((Resolve-Path "$BuildDirectory/beamng.cad.dll"))
$root=(Resolve-Path $RunDirectory).Path
$settings=Join-Path $root 'settings.xml'
$guards=New-Object 'System.Collections.Generic.List[string]'
$observations=@{}
$a=Join-Path $root 'A.json'
$b=Join-Path $root 'B.json'
function HashFile([string]$path){(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()}
function Reject([string]$code,[scriptblock]$action){
    $before=@($preserved|ForEach-Object {HashFile $_})
    $message=''
    try{ $null=& $action }catch{ $message=$_.Exception.GetBaseException().Message }
    if(!$message.StartsWith($code+':')){throw "Expected $code, received '$message'"}
    $after=@($preserved|ForEach-Object {HashFile $_})
    if(Compare-Object $before $after -SyncWindow 0){throw "Rejected $code changed saved files"}
    $guards.Add($code)
}
$preserved=@($a,$b,($a+'.profile.json'),($b+'.profile.json'),$settings,($settings+'.projects.xml'))
foreach($label in 'A','B'){
    $path=Join-Path $root ($label+'.json')
    $project=Get-Content -Encoding UTF8 -LiteralPath $path -Raw|ConvertFrom-Json
    $observations['explicit'+$label]=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($path,$project.Identity.id,(HashFile $path),(HashFile ($path+'.profile.json')),$project.SourceDocument)
    $observations['resume'+$label]=[BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($project.SourceDocument,$settings)
}
$one=$observations.explicitA
$two=$observations.explicitB
Reject 'wrong_identity' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$two.ProjectId)}
Reject 'wrong_document' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,[NullString]::Value,[NullString]::Value,[NullString]::Value,$two.SourceDocument)}
Reject 'stale_project' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$one.ProjectId,$two.ProjectSha256)}
Reject 'stale_profile' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$one.ProjectId,$one.ProjectSha256,$two.ProfileSha256)}
Reject 'missing_project' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open((Join-Path $root 'missing.json'))}
$legacy=Join-Path $root 'legacy-settings.xml'
Copy-Item -LiteralPath $settings -Destination $legacy
$index=[xml](Get-Content -Encoding UTF8 -LiteralPath ($settings+'.projects.xml') -Raw)
foreach($entry in $index.BeamNGCadProjects.SelectedProjects.Project){$entry.RemoveAttribute('id');$entry.RemoveAttribute('namespace')}
$index.Save($legacy+'.projects.xml')
if([BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($two.SourceDocument,$legacy).ProjectId -ne $two.ProjectId){throw 'Version 1 path-only association failed'}
$old=Join-Path $root 'legacy-project.json'
Copy-Item -LiteralPath $a -Destination $old
$defaults=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($old)
if($defaults.ProfileSource -ne 'defaults' -or $defaults.ProfileSha256 -or (Test-Path ($old+'.profile.json'))){throw 'Absent profile provenance failed'}
$unused=Join-Path $root 'unselected.SLDASM'
Copy-Item -LiteralPath $one.SourceDocument -Destination $unused
Reject 'missing_project' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($unused,$legacy)}
if(Test-Path ($unused+'.beamng-project.json')){throw 'Resume created a project'}
@{process=$PID;observations=$observations;guards=$guards;legacyAssociation=$true;defaultProfile=$true}|ConvertTo-Json -Depth 7|Set-Content -Encoding UTF8 -LiteralPath "$root/open-offline.json"
