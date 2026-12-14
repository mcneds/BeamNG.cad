# Called in the headless client process. Start from the same project and installed
# revision as the manager, then exercise only the public assembly operations.
function Save-RevisionProfile($review) {
    $opened=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($review.ProjectPath,$review.ProjectId,$review.ProjectSha256)
    $metadata=Get-Content -LiteralPath $opened.ProfilePath -Raw|ConvertFrom-Json
    $preview=[NullString]::Value
    if($metadata.PreviewImage){$preview=HashFile $metadata.PreviewImage}
    return [BeamNG.Cad.FramePipeline.PackageProfile]::Save($opened,'Applied while inputs disabled',
        $metadata.Brand,$metadata.Author,$metadata.Description,$metadata.Configuration,[string]$metadata.PreviewImage,$preview,1)
}

function Test-DeliveryRevision([string]$folder) {
    $project=Join-Path $folder 'project.json'
    $profile=$project+'.profile.json'
    $game=Join-Path $folder 'game'
    $mods=Join-Path $folder 'mods'
    $output=Join-Path $folder 'builds'
    $inspect=[BeamNG.Cad.FramePipeline.PackageDeliveryInspection]
    $revision=[BeamNG.Cad.FramePipeline.PackageRevision]
    $select=[BeamNG.Cad.FramePipeline.PackageBuildSelection]
    $install=[BeamNG.Cad.FramePipeline.PackageInstallation]
    $review=$inspect::Latest($project,$mods)
    $profileSave=Save-RevisionProfile $review
    $pin=$profileSave.ProfileSha256
    $preview=[NullString]::Value
    if($profileSave.PreviewSha256){$preview=$profileSave.PreviewSha256}
    $token=[Threading.CancellationToken]::None
    $refusals=@()
    function RevisionFiles {
        Get-ChildItem -LiteralPath $folder -Recurse -File | Sort-Object FullName | ForEach-Object {
            $_.FullName+' '+(HashFile $_.FullName)
        }
    }
    foreach($code in 'invalid_review','missing_project','wrong_identity','stale_project','stale_profile','stale_preview','stale_receipt','missing_python','invalid_output','cancelled'){
        $request=$review
        $worker=$PythonExecutable
        $destination=$output
        $version=1
        $expected=$pin
        $image=$preview
        $cancel=$token
        $source=$null
        $changed=$null
        switch($code){
            invalid_review {$version=2}
            missing_project {$request=$inspect::Open($b,$mods)}
            wrong_identity {$request=$inspect::Open((Join-Path $root 'legacy/static_frame_build.json'),$mods,$project)}
            stale_project {$changed=$project}
            stale_profile {$expected='0'*64}
            stale_preview {$image='0'*64}
            stale_receipt {$changed=$b}
            missing_python {$worker=Join-Path $folder 'missing-python.exe'}
            invalid_output {$destination=$profile}
            cancelled {$source=New-Object Threading.CancellationTokenSource;$source.Cancel();$cancel=$source.Token}
        }
        try {
            if($changed){$saved=[IO.File]::ReadAllBytes($changed);[IO.File]::AppendAllText($changed,' ')}
            $before=@(RevisionFiles)
            $original=@(Fingerprints)
            $message=''
            try {
                $null=$revision::ApplyAsync($request,$worker,$destination,$expected,$image,$null,$cancel,$version).GetAwaiter().GetResult()
            } catch {
                $errorDetail=$_.Exception.GetBaseException()
                $message=if($errorDetail -is [OperationCanceledException]){'cancelled:'}else{$errorDetail.Message}
            }
            if(!$message.StartsWith($code+':')){throw "Expected $code, received '$message'."}
            if(Compare-Object $before @(RevisionFiles) -SyncWindow 0){throw "Revision files changed during $code."}
            RequireSame $original
            $refusals+=$code
        }finally{
            if($changed){[IO.File]::WriteAllBytes($changed,$saved)}
            if($source){$source.Dispose()}
        }
    }
    $child=$revision::ApplyAsync($review,$PythonExecutable,$output,$pin,$preview).GetAwaiter().GetResult()
    if((HashFile $project) -ne $review.ProjectSha256 -or (HashFile $review.InstalledPath) -ne $review.InstalledSha256){
        throw 'Creating a revision also selected or installed it.'
    }
    $selection=$select::Commit($child.Child,1)
    $next=$inspect::Latest($project,$mods,$child.Child.ReceiptSha256,$review.ProjectId)
    $installed=$install::InstallAsync($next,$PythonExecutable,$game).GetAwaiter().GetResult()
    return @{profile=$profileSave;revision=$child;selection=$selection;installation=$installed;refusals=$refusals}
}

# Both callers must be able to select a completed child after a blocked
# project backup, without rerunning customization or changing installation.
function Test-RevisionRecovery([string]$folder) {
    $project=Join-Path $folder 'project.json'
    $profile=$project+'.profile.json'
    $mods=Join-Path $folder 'mods'
    $output=Join-Path $folder 'builds'
    $preferences=Join-Path $folder 'settings.xml'
    $game=Join-Path $folder 'game'
    $inspect=[BeamNG.Cad.FramePipeline.PackageDeliveryInspection]
    $review=$inspect::Latest($project,$mods)
    $pin=HashFile $project
    $backup=$project+'.bak'
    [IO.File]::WriteAllText($backup,'prior project backup')
    $prior=HashFile $backup
    $form=$null
    $probe=$null
    try {
        if($Mode -eq 'ui'){
            $settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@([string]$preferences))
            $settings.ModsDirectory=$mods
            $settings.GameDirectory=$game
            $settings.FrameOutput=$output
            $settings.PythonExecutable=$PythonExecutable
            $vehicle=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$project))
            $form=$managerType.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
                [object[]]@($settings.PSObject.BaseObject,[string]$profile,$vehicle.PSObject.BaseObject))
            ShowManager $form
            $flags=[Reflection.BindingFlags]'Instance,NonPublic'
            $panel=$managerType.GetField('inputs',$flags).GetValue($form)
            $apply=Button $form 'Apply to selected build'
            $install=Button $form 'Install selected build'
            $probe=New-Object DeliveryInspectionUi($panel,$apply,$install)
            $shown=$form.Controls.Find('ModReceipt',$true)[0]
            $form.Controls.Find('ModName',$true)[0].Text='Applied while inputs disabled'
        }
        $lock=[IO.File]::OpenRead($backup)
        try {
            if($form){
                $probe.Click($form,$apply,$managerType.GetProperty('IsBusy',$flags),'Apply to selected build')
                $profileSave=$managerType.GetProperty('LastProfileSave',$flags).GetValue($form)
                $child=$managerType.GetProperty('LastRevision',$flags).GetValue($form).Child
                $failure=$form.Controls.Find('ModStatus',$true)[0].Text
                if(!$failure.StartsWith('revision_unselected:') -or !$failure.Contains($child.ReceiptPath) -or
                    $shown.Text -ne $review.ReceiptPath -or $managerType.GetProperty('LastSelection',$flags).GetValue($form)){
                    throw "Blocked selection lost the recoverable receipt or changed the display. $failure"
                }
            }else{
                $profileSave=Save-RevisionProfile $review
                $preview=[NullString]::Value
                if($profileSave.PreviewSha256){$preview=$profileSave.PreviewSha256}
                $child=[BeamNG.Cad.FramePipeline.PackageRevision]::ApplyAsync($review,$PythonExecutable,$output,
                    $profileSave.ProfileSha256,$preview).GetAwaiter().GetResult().Child
                $failure=''
                try {$null=[BeamNG.Cad.FramePipeline.PackageBuildSelection]::Commit($child)}
                catch {$failure=$_.Exception.Message}
                if(!$failure.Contains('selection_write_failed:')){throw "Blocked selection was not reported. $failure"}
            }
            if((HashFile $project) -ne $pin -or (HashFile $backup) -ne $prior -or (Test-Path -LiteralPath $preferences) -or
                (HashFile $review.InstalledPath) -ne $review.InstalledSha256 -or (HashFile $child.ReceiptPath) -ne $child.ReceiptSha256){
                throw 'Blocked selection changed the project, backup, preferences or installation.'
            }
        }finally{$lock.Dispose()}
        $choice=$child.ReceiptPath
        if($form){
            $probe.Click($form,$install,$managerType.GetProperty('IsBusy',$flags),'Reject the parent before recovery')
            if($managerType.GetProperty('LastInstallation',$flags).GetValue($form) -or
                !$form.Controls.Find('ModStatus',$true)[0].Text.Contains('Apply the edited name/image') -or
                (HashFile $review.InstalledPath) -ne $review.InstalledSha256){
                throw 'The original selection was installable before recovering the completed child.'
            }
            $managerType.GetProperty('BuildPicker',$flags).SetValue($form,[Func[string]]{return $choice})
            (Button $form 'Choose build...').PerformClick()
            [Windows.Forms.Application]::DoEvents()
            [DeliveryInspectionUi]::RequireHealthy()
            if($shown.Text -ne $choice -or $settings.Reload().LastBuildReceipt -ne $choice){throw 'Manager did not recover the selected child.'}
        }else{
            $null=[BeamNG.Cad.FramePipeline.PackageBuildSelection]::Commit($child)
        }
        $saved=$inspect::Latest($project,$mods,$child.ReceiptSha256,$review.ProjectId)
        if($saved.ReceiptPath -ne $choice -or $saved.InstalledSha256 -ne $review.InstalledSha256 -or
           (HashFile $backup) -ne $pin -or @(Get-ChildItem -LiteralPath $output -Directory -Filter 'mod-*').Count -ne 1){
            throw 'Retry changed the installed file, lost the prior project or regenerated the child.'
        }
        if($form){
            $probe.Click($form,$install,$managerType.GetProperty('IsBusy',$flags),'Install recovered build')
            $installed=$managerType.GetProperty('LastInstallation',$flags).GetValue($form)
            if(!$installed){throw "Recovered child not installable: $($form.Controls.Find('ModStatus',$true)[0].Text)"}
            $form.Controls.Find('ModName',$true)[0].Text='Another pending edit'
            $probe.Click($form,$install,$managerType.GetProperty('IsBusy',$flags),'Reject edits after recovery')
            if($managerType.GetProperty('LastInstallation',$flags).GetValue($form) -or
                !$form.Controls.Find('ModStatus',$true)[0].Text.Contains('Apply the edited name/image') -or
                (HashFile $installed.ReceiptPath) -ne $installed.ReceiptSha256){
                throw 'A later edit bypassed the unapplied profile guard.'
            }
        }else{
            $installed=[BeamNG.Cad.FramePipeline.PackageInstallation]::InstallAsync($saved,$PythonExecutable,$game).GetAwaiter().GetResult()
        }
        if($installed.Review.ReceiptSha256 -ne $child.ReceiptSha256 -or
            (HashFile $installed.InstalledPath) -ne $child.ArchiveSha256 -or
            @(Get-ChildItem -LiteralPath $output -Directory -Filter 'mod-*').Count -ne 1){
            throw 'Recovery installed another revision or created a second child.'
        }
        return @{profile=$profileSave;selected=$choice;receipt=$child.ReceiptSha256;previous=$pin;
            installed=$saved.InstalledSha256;installation=$installed}
    }finally{
        if($probe){$probe.Dispose()}
        if($form){$form.Dispose()}
    }
}
