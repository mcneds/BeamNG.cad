param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$RunDirectory)
$ErrorActionPreference='Stop'
# Synthetic saved inputs exercise the compiled managed operation. The source
# placeholders are never opened in SolidWorks and establish no picker parity.
$root=(New-Item -ItemType Directory -Path $RunDirectory).FullName
$binary=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$assembly=[Reflection.Assembly]::LoadFrom($binary)
$projectType=$assembly.GetType('BeamNG.Cad.Preparation.VehicleProject',$true)
$settingsType=$assembly.GetType('BeamNG.Cad.UI.ExporterSettings',$true)
$members=[Reflection.BindingFlags]'Instance,Public,NonPublic'
function SaveJson([string]$path,$value) {
    [IO.File]::WriteAllText($path,($value|ConvertTo-Json -Depth 12))
}
function HashFile([string]$path) {(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()}
function Fingerprints {
    @(Get-ChildItem -LiteralPath $root -Recurse -File | Sort-Object FullName | ForEach-Object {
        $_.FullName+'|'+(HashFile $_.FullName)
    })
}
$checks=New-Object 'System.Collections.Generic.List[string]'
function Reject([string]$label,[string]$message,[scriptblock]$action) {
    $before=@(Fingerprints)
    $reason=''
    try {$null=& $action} catch {$reason=$_.Exception.GetBaseException().Message}
    if (!$reason.Contains($message)) {throw "Expected $label refusal, received '$reason'"}
    if (Compare-Object $before @(Fingerprints) -SyncWindow 0) {throw "Rejected $label changed fixture files"}
    $checks.Add($label)
}

$original=@{}
foreach($label in 'A','B') {
    $id=if($label -eq 'A'){'a'*32}else{'b'*32}
    $document=Join-Path $root ('assembly-'+$label+'.SLDASM')
    [IO.File]::WriteAllText($document,'Synthetic source path for saved-project '+$label+'; not a CAD document.')
    $project=Join-Path $root ($label+'.json')
    SaveJson $project @{
        Version=3;Identity=@{id=$id;namespace=('saved_'+$id.Substring(0,8))};SourceDocument=$document
        Components=@();Anchors=@();Connections=@();JointWorkspace=@{Mode='legacy'}
    }
    SaveJson ($project+'.profile.json') @{
        Name=('Saved fixture '+$label);Configuration=('Fixture '+$label);Brand='Fixture';Author='';Description='';PreviewImage=''
    }
    foreach($path in $project,($project+'.profile.json'),$document) {$original[$path]=HashFile $path}
}
$settingsPath=Join-Path $root 'settings.xml'
$settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@([string]$settingsPath))
foreach($label in 'A','B') {
    $settings.SelectProject($projectType::Load((Join-Path $root ($label+'.json'))))
    $settings.Save()
}
$index=[xml](Get-Content -Encoding UTF8 -LiteralPath ($settingsPath+'.projects.xml') -Raw)
foreach($entry in $index.BeamNGCadProjects.SelectedProjects.Project) {
    $saved=$projectType::Load([string]$entry.path)
    if($entry.id -ne $saved.Identity.Id -or $entry.namespace -ne $saved.Identity.Namespace) {
        throw 'Saved association lost the project ID or namespace'
    }
}
$checks.Add('association_identity')
foreach($file in Get-ChildItem -LiteralPath $root -File) {$original[$file.FullName]=HashFile $file.FullName}

# Keep the maintained external-client checks shared with the native comparison.
& (Join-Path $PSScriptRoot 'Test-OfflineOpenSaved.ps1') -BuildDirectory $BuildDirectory -RunDirectory $root
$offline=Get-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'open-offline.json') -Raw|ConvertFrom-Json
foreach($label in 'A','B') {
    $path=Join-Path $root ($label+'.json')
    $project=Get-Content -Encoding UTF8 -LiteralPath $path -Raw|ConvertFrom-Json
    $profile=Get-Content -Encoding UTF8 -LiteralPath ($path+'.profile.json') -Raw|ConvertFrom-Json
    foreach($route in 'explicit','resume') {
        $row=$offline.observations.PSObject.Properties[$route+$label].Value
        $selection=if($route -eq 'resume'){'assembly'}else{'explicit'}
        if($row.Version -ne 1 -or $row.Operation -ne 'project.openSaved' -or $row.Selection -ne $selection -or
            $row.ProjectId -ne $project.Identity.id -or $row.VehicleNamespace -ne $project.Identity.namespace -or
            $row.ProjectPath -ne $path -or $row.SourceDocument -ne $project.SourceDocument -or
            $row.ProfilePath -ne ($path+'.profile.json') -or $row.ProjectSha256 -ne (HashFile $path) -or
            $row.ProfileSha256 -ne (HashFile ($path+'.profile.json')) -or $row.ProfileSource -ne 'saved' -or
            $row.ProfileName -ne $profile.Name -or $row.ProfileConfiguration -ne $profile.Configuration) {
            throw "Incorrect saved identity/profile on $route$label"
        }
    }
}
if($offline.legacyAssociation -ne $true -or $offline.defaultProfile -ne $true) {throw 'Legacy compatibility check did not complete'}
$checks.Add('explicit_and_resume_routes')
$a=Join-Path $root 'A.json'
$b=Join-Path $root 'B.json'
$one=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a)
$two=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($b)
$before=@(Fingerprints)
$pinned=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$one.ProjectId,$one.ProjectSha256,$one.ProfileSha256,$one.SourceDocument,$one.VehicleNamespace)
if($pinned.ProjectSha256 -ne (HashFile $a) -or $pinned.ProfileSha256 -ne (HashFile $one.ProfilePath) -or
    $pinned.ProfileName -ne 'Saved fixture A' -or $pinned.ProfileConfiguration -ne 'Fixture A' -or
    (Compare-Object $before @(Fingerprints) -SyncWindow 0)) {throw 'Pinned opening changed or misidentified its saved inputs'}
$checks.Add('pinned_profile_and_project')
Reject 'wrong_namespace' 'wrong_identity:' {
    [BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$one.ProjectId,$one.ProjectSha256,$one.ProfileSha256,$one.SourceDocument,$two.VehicleNamespace)
}
Reject 'missing_document' 'missing_document:' {
    [BeamNG.Cad.Preparation.SavedProjectOpening]::Resume((Join-Path $root 'missing.SLDASM'),$settingsPath)
}

# A selected missing/replaced project must not fall through to a valid adjacent
# project or the global last-project choice. Both ordinary navigation and the
# explicit Resume operation retain the selected identity.
$savedBytes=[IO.File]::ReadAllBytes($a)
$adjacent=$one.SourceDocument+'.beamng-project.json'
[IO.File]::WriteAllBytes($adjacent,$savedBytes)
[IO.File]::Move($a,$a+'.held')
try {
    Reject 'missing_selection' 'missing_project:' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($one.SourceDocument,$settingsPath)}
    [IO.File]::WriteAllBytes($a,[IO.File]::ReadAllBytes($b))
    Reject 'replaced_identity' 'wrong_identity:' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($one.SourceDocument,$settingsPath)}
    $replacement=[Text.Encoding]::UTF8.GetString($savedBytes)|ConvertFrom-Json
    $replacement.Identity.namespace='changed_aaaaaaaa'
    SaveJson $a $replacement
    Reject 'replaced_namespace' 'wrong_identity:' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($one.SourceDocument,$settingsPath)}
    Reject 'navigation_identity' 'selected project identity changed' {$settings.Reload().ProjectForDocument($one.SourceDocument)}
} finally {
    if(Test-Path -LiteralPath $a){[IO.File]::Delete($a)}
    [IO.File]::Move($a+'.held',$a)
    [IO.File]::Delete($adjacent)
}

$profile=$one.ProfilePath
[IO.File]::Move($profile,$profile+'.held')
try {
    Reject 'missing_pinned_profile' 'stale_profile:' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$one.ProjectId,$one.ProjectSha256,$one.ProfileSha256)}
    $before=@(Fingerprints)
    $defaults=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a)
    if($defaults.ProfileSource -ne 'defaults' -or $null -ne $defaults.ProfileSha256 -or
        (Compare-Object $before @(Fingerprints) -SyncWindow 0)) {throw 'Missing unpinned profile did not return read-only defaults'}
    $checks.Add('missing_profile_defaults')
    [IO.File]::WriteAllBytes($profile,[IO.File]::ReadAllBytes($two.ProfilePath))
    Reject 'replaced_profile' 'stale_profile:' {[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($a,$one.ProjectId,$one.ProjectSha256,$one.ProfileSha256)}
} finally {
    if(Test-Path -LiteralPath $profile){[IO.File]::Delete($profile)}
    [IO.File]::Move($profile+'.held',$profile)
}

# The reopened object keeps VehicleProject's exact revision; opening through the
# API must not drop its existing stale-save protection.
$draft=$one.GetType().GetProperty('Project',$members).GetValue($one,$null)
$changed=[Text.Encoding]::UTF8.GetString($savedBytes)|ConvertFrom-Json
$changed|Add-Member -NotePropertyName LastBuildReceipt -NotePropertyValue 'concurrent selection'
SaveJson $a $changed
try {Reject 'opened_revision' 'stale_project:' {$draft.Save()}}
finally {[IO.File]::WriteAllBytes($a,$savedBytes)}

$legacy=Join-Path $root 'id-only-settings.xml'
[IO.File]::Copy($settingsPath,$legacy)
foreach($entry in $index.BeamNGCadProjects.SelectedProjects.Project){$entry.RemoveAttribute('namespace')}
$index.Save($legacy+'.projects.xml')
$before=@(Fingerprints)
if([BeamNG.Cad.Preparation.SavedProjectOpening]::Resume($two.SourceDocument,$legacy).ProjectId -ne $two.ProjectId -or
    (Compare-Object $before @(Fingerprints) -SyncWindow 0)) {throw 'Existing ID-only selection no longer resumes read-only'}
$checks.Add('id_only_association')
$defaultSettings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@($null))
if($null -ne $settingsType.GetProperty('SettingsPath',$members).GetValue($defaultSettings,$null) -or
    !$settingsType.GetField('defaultStore',$members).GetValue($defaultSettings.Reload())) {throw 'Default settings discovery was lost on reload'}
$checks.Add('default_store_reload')
foreach($path in $original.Keys) {if((HashFile $path) -ne $original[$path]) {throw 'Saved inputs changed: '+$path}}
SaveJson (Join-Path $root 'managed-open-saved.json') @{
    version=1;operation='project.openSaved';fixture='synthetic-managed';addInSha256=(HashFile $binary)
    process=$PID;checks=@($checks);preservedInputs=$original.Count;offlineSha256=(HashFile (Join-Path $root 'open-offline.json'))
}
Write-Output ('PASS saved-project opening: '+$checks.Count+' managed identity/profile checks and the shared offline client fixture')
