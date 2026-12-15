param([Parameter(Mandatory)][string]$BuildDirectory, [Parameter(Mandatory)][string]$Fixture,
      [Parameter(Mandatory)][ValidateSet('ui','api')][string]$Mode,
      [string]$PythonExecutable)
$ErrorActionPreference='Stop'
$root=(Resolve-Path $Fixture).Path
$trace=Join-Path $root "$Mode.trace.log"
function Trace([string]$message) {
    $line=[DateTime]::UtcNow.ToString('o')+' '+$Mode+': '+$message
    [IO.File]::AppendAllText($trace,$line+[Environment]::NewLine)
    Write-Output $line
}
trap {
    $failure=($_|Format-List * -Force|Out-String)+[Environment]::NewLine+$_.ScriptStackTrace
    [Console]::Error.WriteLine($failure)
    try {if($trace){[IO.File]::AppendAllText($trace,$failure)}} catch {[Console]::Error.WriteLine('Could not retain the failure trace: '+$_.Exception.Message)}
    exit 1
}
Trace 'Loading the compiled add-in'
$lib=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$assembly=[Reflection.Assembly]::LoadFrom($lib)
function HashFile([string]$path){(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()}
$result=[ordered]@{build=HashFile $lib;guards=@()}
$active=Join-Path $root 'active.json'
$mods=Join-Path $root 'mods'
$a=Join-Path $root 'A/static_frame_build.json'
$b=Join-Path $root 'B/static_frame_build.json'
$incomplete=Join-Path $root 'missing-selector/static_frame_build.json'
function SelectFixture([string]$name){Copy-Item -LiteralPath (Join-Path $root "$name.selection.json") -Destination $active -Force}
function Fingerprints([switch]$IncludeIncomplete) {
    $paths=@($active)
    $labels=@('A','B','other','legacy')
    if($IncludeIncomplete){$labels+='missing-selector'}
    foreach($label in $labels){
        $receipt=Join-Path $root "$label/static_frame_build.json"
        $build=Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json
        $paths+=@($receipt,(Join-Path (Split-Path $receipt) $build.zip_file))
    }
    $paths+=@(Get-ChildItem -LiteralPath $mods -File | Select-Object -ExpandProperty FullName)
    @($paths | ForEach-Object {HashFile $_})
}
function RequireSame($before,[switch]$IncludeIncomplete){
    $after=@(Fingerprints -IncludeIncomplete:$IncludeIncomplete)
    if ($after.Count -ne $before.Count -or (Compare-Object $before $after -SyncWindow 0)){throw 'Rejected request changed saved files.'}
    if($IncludeIncomplete){$result.selectionPreserved=$after.Count}
    else {$result.preserved=$after.Count}
}
if (!$PythonExecutable) {$PythonExecutable=(Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source}
$PythonExecutable=(Resolve-Path -LiteralPath $PythonExecutable).Path
. (Join-Path $PSScriptRoot 'DeliveryRevision.ps1')
SelectFixture A
if($Mode -eq 'api'){
    $op=[BeamNG.Cad.FramePipeline.PackageDeliveryInspection]
    $result.A=$op::Open($a,$mods,$active,(HashFile $a))
    $before=@(Fingerprints -IncludeIncomplete)
    try { $null=$op::Open($incomplete,$mods,$active,(HashFile $incomplete)) }
    catch { $result.selectionRefusal=$_.Exception.GetBaseException().Message.Split(':')[0] }
    if ($result.selectionRefusal -ne 'missing_selector') { throw 'Expected selector refusal from inspection.' }
    RequireSame $before -IncludeIncomplete
    $result.chosen=$op::Open($b,$mods,$active,(HashFile $b))
    SelectFixture B
    $result.B=$op::Latest($active,$mods,(HashFile $b))
    $result.legacy=$op::Open((Join-Path $root 'legacy/static_frame_build.json'),$mods)
    foreach($code in 'stale_receipt','wrong_identity'){
        if($code -eq 'wrong_identity'){SelectFixture other}
        $before=@(Fingerprints)
        $message=''
        try {
            if($code -eq 'stale_receipt'){$null=$op::Latest($active,$mods,(HashFile $a))}
            else {$null=$op::Latest($active,$mods)}
        }catch{$message=$_.Exception.GetBaseException().Message}
        if(!$message.StartsWith($code+':')){throw "Expected $code but received '$message'"}
        RequireSame $before
        $result.guards+=@($code)
    }
    $result.revision=Test-DeliveryRevision (Join-Path $root 'api-actions')
}else{
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -Path (Join-Path $PSScriptRoot 'DeliveryInspectionUi.cs') -ReferencedAssemblies System.Windows.Forms,System.Drawing
    [DeliveryInspectionUi]::Initialize($trace)
    $settingsType=$assembly.GetType('BeamNG.Cad.UI.ExporterSettings',$true)
    $managerType=$assembly.GetType('BeamNG.Cad.UI.ModManager',$true)
    $projectType=$assembly.GetType('BeamNG.Cad.Preparation.VehicleProject',$true)
    $settingsFile=[string](Join-Path $root 'manager.settings.xml')
    $settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@($settingsFile))
    $settings.ModsDirectory=$mods
    $settings.LastBuildReceipt=$a
    $profile=Join-Path $root 'A.profile.json'
    function Button($form,[string]$caption){
        foreach($control in $form.Controls){
            if($control -is [Windows.Forms.Button] -and $control.Text -eq $caption){return $control}
            if($control.HasChildren){$found=Button $control $caption;if($found){return $found}}
        }
    }
    function ShowManager($form){
        $form.StartPosition='Manual'
        $form.Location=New-Object Drawing.Point(-30000,-30000)
        $form.Show()
        [Windows.Forms.Application]::DoEvents()
        [DeliveryInspectionUi]::RequireHealthy()
    }
    function Click($form,[string]$caption){
        $button=Button $form $caption
        if(!$button -or !$button.Enabled -or !$button.Visible){throw "Missing enabled $caption"}
        $button.PerformClick()
        [Windows.Forms.Application]::DoEvents()
        [DeliveryInspectionUi]::RequireHealthy()
        return @{text=$form.Controls.Find('ModStatus',$true)[0].Text;selected=$form.Controls.Find('ModReceipt',$true)[0].Text}
    }
    Trace 'Inspecting the standalone selected package'
    $standalone=$managerType.GetConstructor([type[]]@($settingsType,[string])).Invoke(
        [object[]]@($settings.PSObject.BaseObject,[string]$profile))
    try {ShowManager $standalone; $result.A=Click $standalone 'Refresh status'} finally {$standalone.Dispose()}
    $project=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$active))
    $form=$managerType.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
        [object[]]@($settings.PSObject.BaseObject,[string]$profile,$project.PSObject.BaseObject))
    try {
        Trace 'Inspecting latest selection and wrong-project refusal'
        ShowManager $form
        $choose=$managerType.GetMethod('ChooseBuild',[Reflection.BindingFlags]'Instance,NonPublic')
        $settings.Save()
        $before=@(Fingerprints -IncludeIncomplete)
        $settingsPin=HashFile $settingsFile
        try { $choose.Invoke($form,[object[]]@([string]$incomplete)) }
        catch { $result.selectionRefusal=$_.Exception.GetBaseException().Message.Split(':')[0] }
        if ($result.selectionRefusal -ne 'missing_selector' -or (HashFile $settingsFile) -ne $settingsPin -or
            $settings.LastBuildReceipt -ne $a -or $form.Controls.Find('ModReceipt',$true)[0].Text -ne $a) {
            throw 'Missing selector accepted or changed the previous manager selection.'
        }
        RequireSame $before -IncludeIncomplete
        $choose.Invoke($form,[object[]]@([string]$b))
        $result.chosen=$form.Controls.Find('ModReceipt',$true)[0].Text
        $result.chosenText=$form.Controls.Find('ModStatus',$true)[0].Text
        if ($settings.Reload().LastBuildReceipt -ne $b) { throw 'Selected receipt was not remembered.' }
        Copy-Item -LiteralPath $active -Destination (Join-Path $root 'chosen-project.json')
        $choose.Invoke($form,[object[]]@([string]$a))
        if ($form.Controls.Find('ModReceipt',$true)[0].Text -ne $a) { throw 'Failed to restore A before following latest.' }
        SelectFixture B
        $result.B=Click $form 'Follow latest package'
        if ($result.B.selected -ne $b){throw 'Follow latest did not switch to the new saved receipt.'}
        SelectFixture other
        $before=@(Fingerprints)
        $reject=Click $form 'Refresh status'
        if(!$reject.text.StartsWith('wrong_identity:') -or $reject.selected -ne $b){throw 'Wrong project changed the selected build or was accepted.'}
        RequireSame $before
        $result.guards+=@('wrong_identity')
    } finally {$form.Dispose()}

    # These actions use the shipped worker and a separate project, profile and
    # mods folder. The game marker is checked by the installer, never executed.
    Trace 'Preparing the isolated Apply and Install actions'
    Trace ('Worker interpreter: '+$PythonExecutable)
    $actionRoot=Join-Path $root 'actions'
    $actionMods=Join-Path $actionRoot 'mods'
    $actionGame=Join-Path $actionRoot 'game'
    $actionOutput=Join-Path $actionRoot 'builds'
    if (Test-Path -LiteralPath $actionRoot) {throw 'Use a fresh delivery action fixture.'}
    foreach($folder in $actionRoot,$actionMods,$actionGame,$actionOutput){New-Item -ItemType Directory -Path $folder | Out-Null}
    Set-Content -Encoding ASCII -LiteralPath (Join-Path $actionGame 'BeamNG.drive.exe') -Value 'Synthetic installer marker; not an executable.'
    $actionProject=Join-Path $actionRoot 'project.json'
    $actionProfile=$actionProject+'.profile.json'
    Copy-Item -LiteralPath (Join-Path $root 'B.selection.json') -Destination $actionProject
    Copy-Item -LiteralPath (Join-Path $root 'B.profile.json') -Destination $actionProfile
    Copy-Item -LiteralPath (Get-ChildItem -LiteralPath $mods -Filter '*.zip').FullName -Destination $actionMods
    $actionSettings=$settingsType.GetConstructor([type[]]@([string])).Invoke(
        [object[]]@([string](Join-Path $actionRoot 'settings.xml')))
    $actionSettings.PythonExecutable=$PythonExecutable
    $actionSettings.ModsDirectory=$actionMods
    $actionSettings.GameDirectory=$actionGame
    $actionSettings.FrameOutput=$actionOutput
    $actionProjectObject=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$actionProject))
    $actionForm=$managerType.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
        [object[]]@($actionSettings.PSObject.BaseObject,[string]$actionProfile,$actionProjectObject.PSObject.BaseObject))
    $flags=[Reflection.BindingFlags]'Instance,NonPublic'
    $busyProperty=$managerType.GetProperty('IsBusy',$flags)
    $inputs=$managerType.GetField('inputs',$flags).GetValue($actionForm)
    $actionProbe=$null
    function ActionFingerprints {
        @(Get-ChildItem -LiteralPath $actionRoot -Recurse -File | Sort-Object FullName | ForEach-Object {
            $_.FullName+' '+(HashFile $_.FullName)
        })
    }
    function ClickAction([string]$caption){
        $button=Button $actionForm $caption
        $actionProbe.Click($actionForm,$button,$busyProperty,$caption)
        return @{text=$actionForm.Controls.Find('ModStatus',$true)[0].Text;selected=$actionForm.Controls.Find('ModReceipt',$true)[0].Text}
    }
    $originalInputs=@(Fingerprints)
    try {
        ShowManager $actionForm
        $applyAction=Button $actionForm 'Apply to selected build'
        $installAction=Button $actionForm 'Install selected build'
        # The build behind the displayed path may change without changing its
        # identity or archive. Neither command may silently accept that revision.
        $actionProbe=New-Object DeliveryInspectionUi($inputs,$applyAction,$installAction)
        $oldReceipt=[IO.File]::ReadAllBytes($b)
        foreach($caption in 'Install selected build','Apply to selected build'){
            if($caption.StartsWith('Apply')){$actionForm.Controls.Find('ModName',$true)[0].Text='Unreviewed draft'}
            try{
                [IO.File]::AppendAllText($b,' ')
                $changedPin=HashFile $b
                $before=@(ActionFingerprints)
                $refusal=ClickAction $caption
                $after=@(ActionFingerprints)
                if(!$refusal.text.StartsWith('stale_receipt:') -or $refusal.selected -ne $b -or
                    $changedPin -ne (HashFile $b) -or $before.Count -ne $after.Count -or
                    (Compare-Object $before $after -SyncWindow 0)){
                    throw "$caption accepted an unreviewed parent or changed files. $($refusal.text)"
                }
                Trace "$caption preserved the selection and all $($after.Count) files on stale receipt."
            }finally{[IO.File]::WriteAllBytes($b,$oldReceipt)}
            (Button $actionForm 'Refresh status').PerformClick()
            [DeliveryInspectionUi]::RequireHealthy()
        }
        $actionProbe.Dispose()
        $actionProbe=New-Object DeliveryInspectionUi($inputs,$applyAction,$installAction)
        $actionForm.Controls.Find('ModName',$true)[0].Text='Applied while inputs disabled'
        $applied=ClickAction 'Apply to selected build'
        if ($applied.selected -eq $b -or !(Test-Path -LiteralPath $applied.selected)) {
            throw "Apply did not publish a metadata revision: $($applied.text)"
        }
        $appliedRecord=Get-Content -LiteralPath $applied.selected -Raw | ConvertFrom-Json
        $actionArchive=Join-Path (Split-Path $applied.selected) $appliedRecord.zip_file
        $actionInstalled=Join-Path $actionMods ($appliedRecord.identity.namespace+'.zip')
        $installed=ClickAction 'Install selected build'
        $result.revision=@{
            profile=$managerType.GetProperty('LastProfileSave',$flags).GetValue($actionForm)
            revision=$managerType.GetProperty('LastRevision',$flags).GetValue($actionForm)
            selection=$managerType.GetProperty('LastSelection',$flags).GetValue($actionForm)
            installation=$managerType.GetProperty('LastInstallation',$flags).GetValue($actionForm)
        }
        if ($installed.selected -ne $applied.selected -or !(Test-Path -LiteralPath $actionInstalled) -or
            (HashFile $actionInstalled) -ne (HashFile $actionArchive)) {
            throw "Install did not preserve the selection and install its bytes: $($installed.text)"
        }
        $savedActionProject=[IO.File]::ReadAllBytes($actionProject)
        $missing=Get-Content -LiteralPath $actionProject -Raw | ConvertFrom-Json
        $missing.LastBuildReceipt=Join-Path $actionRoot 'missing/static_frame_build.json'
        [IO.File]::WriteAllText($actionProject,($missing | ConvertTo-Json -Depth 100),(New-Object System.Text.UTF8Encoding($false)))
        try {
            $beforeReject=@(ActionFingerprints)
            $rejected=ClickAction 'Apply to selected build'
            if (!$rejected.text.StartsWith('No package available.') -or $rejected.selected -ne $installed.selected) {
                throw 'Missing-build action was accepted or changed the selected receipt.'
            }
            $afterReject=@(ActionFingerprints)
            if ($beforeReject.Count -ne $afterReject.Count -or (Compare-Object $beforeReject $afterReject -SyncWindow 0)) {
                throw 'Rejected action changed project, profile, package or installed files.'
            }
        } finally {[IO.File]::WriteAllBytes($actionProject,$savedActionProject)}
        RequireSame $originalInputs
        $result.actions=@{
            appliedSelected=$applied.selected;installedSelected=$installed.selected;rejectedSelected=$rejected.selected
            archiveSha256=HashFile $actionArchive;installedSha256=HashFile $actionInstalled
            projectSha256=HashFile $actionProject;profileSha256=HashFile $actionProfile
            disabledEntries=$actionProbe.DisabledEntries;buttonsDisabled=$actionProbe.ButtonsDisabled
            missingBuildRejected=$true;preservedFiles=$beforeReject.Count
        }
    } finally {
        if ($actionProbe) {$actionProbe.Dispose()}
        $actionForm.Dispose()
    }
}
Trace 'Checking replacement, replay and reinstall against an isolated copy of B'
. (Join-Path $PSScriptRoot 'DeliveryInstallation.ps1')
$result.installation=Test-DeliveryInstallation (Join-Path $root "$Mode-install")
$result.recovery=Test-RevisionRecovery (Join-Path $root "$Mode-recovery")
Trace 'Writing the verified client observations'
$result | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root "$Mode.json")
Write-Output "$Mode inspected both revisions and preserved $($result.preserved) files on rejection."
