# Run in a fresh STA process against an unused check_delivery_inspection.py prepare fixture.
param([Parameter(Mandatory)][string]$BuildDirectory, [Parameter(Mandatory)][string]$Fixture)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Fixture).Path
$work=Join-Path $root 'selection'
$proof=Join-Path $work 'proof'
$active=Join-Path $work 'project.json'
$prefs=Join-Path $work 'settings.xml'
$mods=Join-Path $root 'mods'
$first=Join-Path $root 'A/static_frame_build.json'
$next=Join-Path $work 'B/static_frame_build.json'
$relative='work/dist/inspection_e87a2221.zip'
$archive=Join-Path (Join-Path $work 'B') $relative
$identity=(Get-Content (Join-Path $root 'A.selection.json') -Raw|ConvertFrom-Json).Identity
if(Test-Path -LiteralPath $work){throw 'Prepare a fresh delivery fixture.'}
$null=New-Item -ItemType Directory -Path $proof
# Apply corruptions only to disposable copies under this run's new folder.
$null=New-Item -ItemType Directory -Path (Split-Path $archive)
Copy-Item -LiteralPath (Join-Path $root "B/$relative") -Destination $archive
Copy-Item -LiteralPath (Join-Path $root 'B/static_frame_build.json') -Destination $next
$foreign=Get-Content $next -Raw|ConvertFrom-Json
$foreign.identity.namespace='unrelated_e87a2221'
$foreign.zip_file='work/dist/unrelated_e87a2221.zip'
[IO.File]::WriteAllText("$work/foreign.json",($foreign|ConvertTo-Json -Depth 20))
Copy-Item -LiteralPath (Join-Path $root 'A.selection.json') -Destination $active
$lib=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$assembly=[Reflection.Assembly]::LoadFrom($lib)
$inspect=$assembly.GetType('BeamNG.Cad.FramePipeline.PackageDeliveryInspection',$true)
$select=$assembly.GetType('BeamNG.Cad.FramePipeline.PackageBuildSelection',$true)
$settingsType=$assembly.GetType('BeamNG.Cad.UI.ExporterSettings',$true)
$projectType=$assembly.GetType('BeamNG.Cad.Preparation.VehicleProject',$true)
$manager=$assembly.GetType('BeamNG.Cad.UI.ModManager',$true)
$flags=[Reflection.BindingFlags]'Instance,NonPublic'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -Path (Join-Path $PSScriptRoot 'DeliveryInspectionUi.cs') -ReferencedAssemblies System.Windows.Forms,System.Drawing
[DeliveryInspectionUi]::Initialize((Join-Path $proof 'trace.log'))

function Get-Digest([string]$file){(Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant()}
function Get-State {
    $state=[ordered]@{}
    foreach($file in Get-ChildItem -LiteralPath $root -Force -File -Recurse|Sort-Object FullName){
        if(!$file.FullName.StartsWith($proof+'\')){$state[$file.FullName.Substring($root.Length+1)]=Get-Digest $file.FullName}
    }
    return $state
}
function Find-Choice($panel,$caption='Choose build...'){
    foreach($control in $panel.Controls){
        if($control -is [Windows.Forms.Button] -and $control.Text -eq $caption){return $control}
        if($control.HasChildren){$found=Find-Choice $control $caption;if($found){return $found}}
    }
}
function Read-Review([string]$path){
    $inspect::Open($path,$mods,$active,(Get-Digest $path),$identity.id)
}
function Require-Condition([bool]$condition,[string]$description){
    if(!$condition){throw "Failed $description"}
}

$settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@([string]$prefs))
$settings.ModsDirectory=Join-Path $work 'old-mods'
$null=New-Item -Type Directory -Path $settings.ModsDirectory
$settings.LastBuildReceipt=$first
$settings.Save()
# Preserve an unrelated preference saved by a second window.
$other=$settings.Reload()
$other.VerificationMode='detailed'
$other.ModsDirectory=$mods
$other.Save()
Add-Type -AssemblyName System.IO.Compression.FileSystem
$invalid=@{'empty'='{}';'brand'='{"Brand":"Fixture"}';'blank'='{"Name":"  "}'}
foreach($sample in $invalid.Keys){
    $zip=Join-Path "$work/$sample" $relative
    $null=New-Item -Type Directory -Path (Split-Path $zip)
    Copy-Item -LiteralPath $archive -Destination $zip
    $package=[IO.Compression.ZipFile]::Open($zip,'Update')
    try{
        $entry="vehicles/$($identity.namespace)/info.json"
        $package.GetEntry($entry).Delete()
        $writer=[IO.StreamWriter]::new($package.CreateEntry($entry).Open())
        try{$writer.Write($invalid[$sample])}finally{$writer.Dispose()}
    }finally{$package.Dispose()}
    $record=Get-Content $next -Raw|ConvertFrom-Json
    $record.zip_sha256=Get-Digest $zip
    [IO.File]::WriteAllText("$work/$sample/static_frame_build.json",($record|ConvertTo-Json -Depth 20))
}
foreach($path in ($active+'.tmp'),($prefs+'.tmp'),($active+'.bak')){
    [IO.File]::WriteAllText($path,'existing file')
}
$initial=[IO.File]::ReadAllBytes($active)
$oldBackup=[IO.File]::ReadAllBytes($active+'.bak')
$baseline=Get-State
$rows=@()
foreach($actor in 'client','button'){
    $form=$null
    if($actor -eq 'button'){
        $project=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$active))
        $form=$manager.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
            [object[]]@($settings.PSObject.BaseObject,[string]($active+'.profile.json'),$project.PSObject.BaseObject))
        $form.StartPosition='Manual'
        $form.Location=New-Object Drawing.Point(-30000,-30000)
        $form.Show()
        [Windows.Forms.Application]::DoEvents()
        $button=Find-Choice $form
        $shown=$form.Controls.Find('ModReceipt',$true)[0]
        Require-Condition ($shown.Text -eq $first -and $button.Enabled -and $button.Visible) 'initial selection and button'
        $manager.GetProperty('BuildPicker',$flags).SetValue($form,[Func[string]]{return $choice})
    }
    try {
        $cases=[ordered]@{
            'wrong-owner'='wrong_identity'
            'wrong-namespace'='wrong_identity'
            'legacy'='wrong_identity'
            'missing-selector'='missing_selector'
            'empty'='missing_selector'
            'brand'='missing_selector'
            'blank'='missing_selector'
            'project'='selection_write_failed'
            'backup'='selection_write_failed'
            'stale-project'='stale_project'
            'archive'='changed_archive'
        }
        if($form){
            $cases['settings']='selection_write_failed'
            $cases['settings-backup']='selection_write_failed'
            $cases['other-window']='stale_settings'
        }else{
            $cases['stale-receipt']='stale_receipt'
            $cases['latest']='invalid_review'
            $cases['version']='invalid_review'
            $cases['standalone']='missing_project'
        }
        $cases['success']=''
        foreach($case in $cases.Keys){
            $choice=switch($case){
                'wrong-owner' {Join-Path $root 'other/static_frame_build.json'}
                'wrong-namespace' {Join-Path $work 'foreign.json'}
                'legacy' {Join-Path $root 'legacy/static_frame_build.json'}
                'missing-selector' {Join-Path $root 'missing-selector/static_frame_build.json'}
                { $invalid.ContainsKey($_) } {Join-Path $work "$case/static_frame_build.json"}
                default {$next}
            }
            $held=$changed=$review=$result=$null
            $reason=''
            $lock=switch($case){
                'project' {$active}
                'backup' {$active+'.bak'}
                'settings' {$prefs}
                'settings-backup' {$prefs+'.bak'}
            }
            try {
                if($case -in 'stale-receipt','stale-project','archive'){
                    if(!$form){$review=Read-Review $choice}
                    $changed=switch($case){'stale-receipt' {$next} 'stale-project' {$active} 'archive' {$archive}}
                    $bytes=[IO.File]::ReadAllBytes($changed)
                    [IO.File]::AppendAllText($changed,' ')
                }
                if($case -eq 'other-window'){
                    $changed=$prefs
                    $bytes=[IO.File]::ReadAllBytes($prefs)
                    $xml=[xml][IO.File]::ReadAllText($prefs)
                    $xml.DocumentElement.SelectSingleNode('LastBuildReceipt').InnerText=[string]$next
                    $xml.Save($prefs)
                }
                if($lock){$held=[IO.File]::OpenRead($lock)}
                $before=Get-State
                if($form){
                    $button.PerformClick()
                    [Windows.Forms.Application]::DoEvents()
                    [DeliveryInspectionUi]::RequireHealthy()
                    if($case -ne 'success'){
                        # Returning to the manager after a modal picker can deliver a delayed activation.
                        $manager.GetMethod('OnActivated',$flags).Invoke($form,[object[]]@([EventArgs]::Empty))
                        [DeliveryInspectionUi]::RequireHealthy()
                    }
                    $result=$manager.GetProperty('LastSelection',$flags).GetValue($form)
                    if(!$result){$reason=$form.Controls.Find('ModStatus',$true)[0].Text.Split(':')[0]}
                    $expected=if($case -eq 'success'){$next}else{$first}
                    Require-Condition ($shown.Text -eq $expected -and $settings.LastBuildReceipt -eq $expected -and
                        $manager.GetProperty('CurrentProject',$flags).GetValue($form).LastBuildReceipt -eq $expected) "manager state for $case"
                }else{
                    try {
                        if($case -eq 'latest'){$review=$inspect::Latest($active,$mods)}
                        elseif($case -eq 'standalone'){$review=$inspect::Open($choice,$mods)}
                        elseif(!$review){$review=Read-Review $choice}
                        $version=if($case -eq 'version'){2}else{1}
                        $result=$select::Commit($review,$version)
                    }catch{
                        $failure=$_.Exception.InnerException
                        if(!$failure){throw}
                        $reason=$failure.Message.Split(':')[0]
                    }
                }
                Require-Condition ($reason -eq $cases[$case]) "$actor $case expected '$($cases[$case])', got '$reason'"
                $after=Get-State
                if($case -eq 'success'){
                    $allowed=@('selection\project.json','selection\project.json.bak')
                    if($form){
                        $allowed+=@('selection\settings.xml','selection\settings.xml.bak')
                        $saved=$settings.Reload()
                        Require-Condition ($saved.LastBuildReceipt -eq $next -and $saved.LastProjectPath -eq $active -and
                            $saved.VerificationMode -eq 'detailed' -and $settings.VerificationMode -eq 'detailed' -and
                            $saved.ModsDirectory -eq $mods -and $settings.ModsDirectory -eq $mods -and
                            $result.Review.InstalledPath -eq (Join-Path $mods (Split-Path $archive -Leaf))) 'merged preferences'
                        (Find-Choice $form 'Refresh status').PerformClick()
                        Require-Condition ($form.Controls.Find('ModStatus',$true)[0].Text -eq $result.Review.Description) 'refreshed installation target'
                    }
                    $reopened=$inspect::Latest($active,$mods,(Get-Digest $next),$identity.id)
                    Require-Condition ($result.Version -eq 1 -and $result.Operation -eq 'package.selectBuild' -and
                        $result.CleanupPending.Count -eq 0 -and $result.PreviousReceiptPath -eq $first -and
                        $result.ProjectSha256 -eq $reopened.ProjectSha256 -and $reopened.ReceiptPath -eq $next -and
                        $result.Review.ArchiveSha256 -eq $reopened.ArchiveSha256 -and
                        (Get-Digest ($active+'.bak')) -eq $baseline['selection\project.json']) 'reopened project and backup'
                    $result|ConvertTo-Json -Depth 8|Set-Content -Encoding UTF8 "$proof/$actor.json"
                    Copy-Item -LiteralPath $active -Destination "$proof/$actor.project.json"
                    if($form){
                        $choice=Join-Path $root 'other/static_frame_build.json'
                        $button.PerformClick()
                        $manager.GetMethod('OnActivated',$flags).Invoke($form,[object[]]@([EventArgs]::Empty))
                        $status=$form.Controls.Find('ModStatus',$true)[0]
                        Require-Condition ($null -eq $manager.GetProperty('LastSelection',$flags).GetValue($form) -and
                            $status.Text.StartsWith('wrong_identity:') -and $shown.Text -eq $next) 'no previous success after refusal'
                        (Find-Choice $form 'Refresh status').PerformClick()
                        Require-Condition ($status.Text -eq $result.Review.Description -and
                            ($after|ConvertTo-Json -Compress) -ceq ((Get-State)|ConvertTo-Json -Compress)) 'explicit retry after refusal'
                    }
                    foreach($item in $allowed){$before.Remove($item);$after.Remove($item)}
                }else{Require-Condition ($null -eq $result) "refusal for $actor $case"}
                Require-Condition (($before|ConvertTo-Json -Compress) -ceq ($after|ConvertTo-Json -Compress)) "preservation for $actor $case"
                $rows+=[ordered]@{actor=$actor;case=$case;reason=$reason;preserved=$after.Count;hashes=$after}
                Write-Output "PASS $actor $case"
            }finally{
                if($held){$held.Dispose()}
                if($changed){[IO.File]::WriteAllBytes($changed,$bytes)}
            }
        }
    }finally{if($form){$form.Dispose()}}
    if($actor -eq 'client'){
        [IO.File]::WriteAllBytes($active,$initial)
        [IO.File]::WriteAllBytes($active+'.bak',$oldBackup)
        Require-Condition (((Get-State)|ConvertTo-Json -Compress) -ceq ($baseline|ConvertTo-Json -Compress)) 'identical starting fixture'
    }
}
foreach($suffix in '.json','.project.json'){
    Require-Condition ((Get-Digest "$proof/button$suffix") -eq (Get-Digest "$proof/client$suffix")) "caller equality $suffix"
}
$recovery=@()
foreach($caption in 'Refresh status','Follow latest package'){
    $folder=(New-Item -Type Directory -Path "$work/$caption").FullName
    $path=Join-Path $folder 'project.json'
    [IO.File]::WriteAllBytes($path,$initial)
    $project=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$path))
    $settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@([string]"$folder/settings.xml"))
    $settings.ModsDirectory=$mods
    $settings.LastBuildReceipt=$first
    $settings.Save()
    $form=$manager.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
        [object[]]@($settings.PSObject.BaseObject,[string]($path+'.profile.json'),$project.PSObject.BaseObject))
    try{
        $form.StartPosition='Manual'
        $form.Location=New-Object Drawing.Point(-30000,-30000)
        $form.Show()
        [Windows.Forms.Application]::DoEvents()
        $manager.GetProperty('BuildPicker',$flags).SetValue($form,[Func[string]]{return $next})
        $button=Find-Choice $form
        $saved=Get-Content $path -Raw|ConvertFrom-Json
        $saved.LastBuildReceipt=if($caption -eq 'Refresh status'){$null}else{"$folder/missing.json"}
        [IO.File]::WriteAllText($path,($saved|ConvertTo-Json -Depth 20))
        $before=Get-State
        $status=$form.Controls.Find('ModStatus',$true)[0]
        $button.PerformClick()
        Require-Condition ($status.Text.StartsWith('stale_project:')) 'stale project requires recovery'
        (Find-Choice $form $caption).PerformClick()
        Require-Condition ($status.Text.StartsWith('No package available') -and
            ($before|ConvertTo-Json -Compress) -ceq ((Get-State)|ConvertTo-Json -Compress)) "read-only $caption"
        $stale=Get-Digest $path
        $button.PerformClick()
        [DeliveryInspectionUi]::RequireHealthy()
        $chosen=$manager.GetProperty('LastSelection',$flags).GetValue($form)
        Require-Condition ($chosen.Review.ProjectSha256 -eq $stale -and (Get-Digest ($path+'.bak')) -eq $stale -and
            $chosen.ProjectSha256 -eq (Get-Digest $path) -and $settings.Reload().LastBuildReceipt -eq $next -and
            $inspect::Latest($path,$mods).ReceiptPath -eq $next) "successful selection after $caption"
        $recovery+=[ordered]@{action=$caption;previous=$stale;saved=$chosen.ProjectSha256}
        Write-Output "PASS recovery after $caption"
    }finally{$form.Dispose()}
}
[ordered]@{version=1;assembly=Get-Digest $lib;receipt=Get-Digest "$proof/button.json";cases=$rows;recovery=$recovery} |
    ConvertTo-Json -Depth 6|Set-Content -Encoding UTF8 "$proof/comparison.json"
Write-Output 'PASS matching saved project and receipt bytes'
