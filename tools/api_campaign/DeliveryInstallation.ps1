# Run from Test-DeliveryInspection.ps1. Each client owns a fresh fixture.
function Test-DeliveryInstallation([string]$folder) {
    $project=Join-Path $folder 'project.json'
    $profile=$project+'.profile.json'
    $mods=Join-Path $folder 'mods'
    $game=Join-Path $folder 'game'
    $selected=Join-Path $folder 'build/static_frame_build.json'
    $op=[BeamNG.Cad.FramePipeline.PackageDeliveryInspection]
    $install=[BeamNG.Cad.FramePipeline.PackageInstallation]
    $review=$op::Latest($project,$mods)
    $target=$review.InstalledPath
    $form=$null
    $probe=$null
    $observations=[ordered]@{receipts=@();refusals=@()}
    function InstallationFiles {
        Get-ChildItem -LiteralPath $folder -Recurse -File | Sort-Object FullName | ForEach-Object {
            $_.FullName+' '+(HashFile $_.FullName)
        }
    }
    function RequestInstallation($inspection,[bool]$again,[int]$version=1) {
        if($Mode -eq 'api'){
            return $install::InstallAsync($inspection,$PythonExecutable,$game,$again,$null,$version).GetAwaiter().GetResult()
        }
        $form.Controls.Find('ReinstallMod',$true)[0].Checked=$again
        $probe.Click($form,$button,$busy,'Install selected build')
        $answer=$last.GetValue($form)
        if(!$answer){throw $form.Controls.Find('ModStatus',$true)[0].Text}
        if($form.Controls.Find('ModReceipt',$true)[0].Text -ne $selected){throw 'Install changed the selection.'}
        return $answer
    }
    function ExpectRefusal([string]$code,[int]$version=1){
        $before=@(InstallationFiles)
        $message=''
        try {$null=RequestInstallation $review $false $version}
        catch {$message=$_.Exception.GetBaseException().Message}
        if(!$message.Contains($code+':')){throw "Expected $code but received '$message'."}
        if(Compare-Object $before @(InstallationFiles) -SyncWindow 0){throw "Files changed during $code."}
        $observations.refusals+=@($code)
    }
    try {
        if($Mode -eq 'ui'){
            $settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@([string](Join-Path $folder 'settings.xml')))
            $settings.ModsDirectory=$mods
            $settings.GameDirectory=$game
            $settings.PythonExecutable=$PythonExecutable
            $vehicle=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$project))
            $form=$managerType.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
                [object[]]@($settings.PSObject.BaseObject,[string]$profile,$vehicle.PSObject.BaseObject))
            ShowManager $form
            $flags=[Reflection.BindingFlags]'Instance,NonPublic'
            $busy=$managerType.GetProperty('IsBusy',$flags)
            $last=$managerType.GetProperty('LastInstallation',$flags)
            $panel=$managerType.GetField('inputs',$flags).GetValue($form)
            $apply=Button $form 'Apply to selected build'
            $button=Button $form 'Install selected build'
            $probe=New-Object DeliveryInspectionUi($panel,$apply,$button)
        }else{
            ExpectRefusal 'invalid_review' 2
        }
        $pins=@($project,$profile,$selected,$review.ArchivePath)
        $beforeInputs=@($pins|ForEach-Object {HashFile $_})
        foreach($step in 'replaced','unchanged','reinstalled'){
            $answer=RequestInstallation $review ($step -eq 'reinstalled')
            if($answer.Action -ne $step -or $answer.InstalledPath -ne $target -or
               $answer.ReceiptSha256 -ne (HashFile $answer.ReceiptPath)){throw "Unverified $step result."}
            $observations.receipts+=@($answer)
            Copy-Item -LiteralPath $answer.ReceiptPath -Destination (Join-Path $folder "$step.json")
            if($step -eq 'replaced'){
                # The API still holds A's review. Give the manager an equivalent
                # conflict by changing the newly displayed B installation.
                if($form){
                    $saved=[IO.File]::ReadAllBytes($target)
                    try {
                        [IO.File]::AppendAllText($target,'!')
                        ExpectRefusal 'stale_installation'
                        if($last.GetValue($form)){throw 'Stale installation showed an earlier success.'}
                    }finally{[IO.File]::WriteAllBytes($target,$saved)}
                    (Button $form 'Refresh status').PerformClick()
                }else{ExpectRefusal 'stale_installation'}
            }
            $review=$op::Latest($project,$mods)
        }
        if(Compare-Object $beforeInputs @($pins|ForEach-Object {HashFile $_}) -SyncWindow 0){
            throw 'Installation changed the project, profile, receipt or source archive.'
        }
        if($form -and ($probe.DisabledEntries -ne 4 -or !$probe.ButtonsDisabled)){throw 'Incomplete manager action sequence.'}
        return $observations
    }finally{
        if($probe){$probe.Dispose()}
        if($form){$form.Dispose()}
    }
}
