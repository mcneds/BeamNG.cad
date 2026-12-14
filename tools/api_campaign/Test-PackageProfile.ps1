# Use one new check_delivery_inspection.py prepare directory. Run Client, then Manager in fresh STA processes.
param([Parameter(Mandatory)][string]$BuildDirectory, [Parameter(Mandatory)][string]$Fixture,
    [Parameter(Mandatory)][ValidateSet('Client','Manager')][string]$Caller)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Fixture).Path
$work=Join-Path $root "profile-$Caller"
$null=New-Item -ItemType Directory -Path $work
$assembly=[Reflection.Assembly]::LoadFrom((Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path)
Add-Type -AssemblyName System.Drawing
if($Caller -eq 'Manager'){
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -Path "$PSScriptRoot/DeliveryInspectionUi.cs" -ReferencedAssemblies System.Windows.Forms,System.Drawing
    [DeliveryInspectionUi]::Initialize("$work/trace.log")
    $flags=[Reflection.BindingFlags]'Instance,NonPublic'
    $settingsType=$assembly.GetType('BeamNG.Cad.UI.ExporterSettings',$true)
    $projectType=$assembly.GetType('BeamNG.Cad.Preparation.VehicleProject',$true)
    $manager=$assembly.GetType('BeamNG.Cad.UI.ModManager',$true)
}
function Get-Digest([string]$file){(Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant()}
function Get-State {
    $state=[ordered]@{}
    foreach($file in Get-ChildItem -LiteralPath $root -Force -File -Recurse|Sort-Object FullName){
        if($file.FullName -ne "$work\trace.log"){$state[$file.FullName]=Get-Digest $file.FullName}
    }
    return $state
}
function Find-Action($panel,$caption){
    foreach($control in $panel.Controls){
        if($control -is [Windows.Forms.Button] -and $control.Text -eq $caption){return $control}
        if($control.HasChildren){$found=Find-Action $control $caption;if($found){return $found}}
    }
}
function Assert-Profile($condition,$message){
    if(!$condition){throw "$Caller $case - $message"}
}

function New-TestManager($path,$profile,$dir){
    $settings=$settingsType.GetConstructor([type[]]@([string])).Invoke([object[]]@([string]"$dir/settings.xml"))
    $settings.ModsDirectory=Join-Path $root 'mods'
    $project=$projectType.GetMethod('Load').Invoke($null,[object[]]@([string]$path))
    $form=$manager.GetConstructor([type[]]@($settingsType,[string],$projectType)).Invoke(
        [object[]]@($settings.PSObject.BaseObject,[string]$profile,$project.PSObject.BaseObject))
    $form.StartPosition='Manual'
    $form.Location=New-Object Drawing.Point(-30000,-30000)
    $form.Show()
    [Windows.Forms.Application]::DoEvents()
    return $form
}

$identity=(Get-Content "$root/A.selection.json" -Raw|ConvertFrom-Json).Identity
$jpeg=Join-Path $root 'preview.jpg'
if($Caller -eq 'Client'){
    if(Test-Path -LiteralPath $jpeg){throw 'Use a new delivery fixture.'}
    $bitmap=New-Object Drawing.Bitmap(64,32)
    try{$bitmap.Save($jpeg,[Drawing.Imaging.ImageFormat]::Jpeg)}finally{$bitmap.Dispose()}
}
$cases=[ordered]@{
    replace='';first='';remove='';temporary=''
    changed='stale_profile';appeared='stale_profile';deleted='stale_profile'
    project='stale_project';foreign='stale_project';long='invalid_profile';blank='invalid_profile'
    absent='missing_project';gone='missing_preview';backup='profile_write_failed';locked='profile_write_failed';preview='stale_preview'
}
if($Caller -eq 'Client'){
    $cases.relative='invalid_preview'
    $cases.version='invalid_review'
    $cases.unpinned='invalid_preview'
    $cases.corrupt='invalid_preview'
}
$results=[ordered]@{}
foreach($case in $cases.Keys){
    $dir=Join-Path $work $case
    $null=New-Item -ItemType Directory -Path $dir
    $path=Join-Path $dir 'active.json'
    $profile="$path.profile.json"
    Copy-Item "$root/A.selection.json" $path
    $image=$jpeg
    if($case -in 'preview','corrupt','gone'){
        $image=Join-Path $dir 'preview.jpg'
        Copy-Item $jpeg $image
        if($case -eq 'corrupt'){[IO.File]::WriteAllText($image,'not a JPEG')}
    }
    $pin=Get-Digest $image
    if($case -eq 'relative'){$image=$image.Substring(2)}
    $original=Get-Content "$root/A.profile.json" -Raw|ConvertFrom-Json
    $original|Add-Member NoteProperty PreviewImage $image
    if($case -notin 'first','appeared'){[IO.File]::WriteAllText($profile,($original|ConvertTo-Json))}
    $fields=[ordered]@{Name=' New name ';Brand=' Fixture ';Author='Builder';Description='Test car';Configuration='CAD model'}
    if($case -eq 'blank'){$fields.Configuration='  '}
    if($case -eq 'long'){$fields.Description='x'*2001}
    $version=1
    if($case -eq 'version'){$version=2}
    if($case -eq 'unpinned'){$pin=$null}
    $form=$held=$result=$null
    try{
        if($Caller -eq 'Client'){
            $review=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($path,$identity.id,(Get-Digest $path),[NullString]::Value,[NullString]::Value,$identity.namespace)
        }else{
            $form=New-TestManager $path $profile $dir
            foreach($key in $fields.Keys){$form.Controls.Find("Mod$key",$true)[0].Text=$fields[$key]}
            if($case -in 'first','appeared'){$manager.GetMethod('SetImage',$flags).Invoke($form,[object[]]@([string]$image))}
        }
        switch($case){
            'absent' {Remove-Item -LiteralPath $path}
            'gone' {Remove-Item -LiteralPath $image}
            'changed' {Copy-Item "$root/B.profile.json" $profile -Force}
            'appeared' {Copy-Item "$root/B.profile.json" $profile}
            'deleted' {Remove-Item -LiteralPath $profile}
            'project' {[IO.File]::AppendAllText($path,' ')}
            'foreign' {Copy-Item "$root/other.project.json" $path -Force}
            'temporary' {[IO.File]::WriteAllText("$profile.tmp",'foreign file')}
            'backup' {[IO.File]::WriteAllText("$profile.bak",'prior');$held=[IO.File]::OpenRead("$profile.bak")}
            'locked' {$held=[IO.File]::OpenRead($profile)}
            'preview' {[IO.File]::AppendAllText($image,' ')}
        }
        $before=Get-State
        if($case -eq 'remove'){
            if($form){
                Assert-Profile ($null -ne $form.Controls.Find('ModPreview',$true)[0].Image) 'missing initial image'
                (Find-Action $form 'Remove image').PerformClick()
                Assert-Profile ($null -eq $form.Controls.Find('ModPreview',$true)[0].Image) 'still displayed'
                Assert-Profile (($before|ConvertTo-Json) -ceq ((Get-State)|ConvertTo-Json)) 'draft removal wrote files'
            }
            $image=''
            $pin=$null
        }
        $errorText=''
        if($form){
            (Find-Action $form 'Save for future builds').PerformClick()
            [Windows.Forms.Application]::DoEvents()
            $result=$manager.GetProperty('LastProfileSave',$flags).GetValue($form)
            if(!$result){$manager.GetMethod('OnActivated',$flags).Invoke($form,[object[]]@([EventArgs]::Empty))}
            [DeliveryInspectionUi]::RequireHealthy()
            if(!$result){$errorText=$form.Controls.Find('ModStatus',$true)[0].Text}
        }else{
            try{
                $hash=$pin
                if(!$hash){$hash=[NullString]::Value}
                $result=[BeamNG.Cad.FramePipeline.PackageProfile]::Save($review,$fields.Name,$fields.Brand,
                    $fields.Author,$fields.Description,$fields.Configuration,$image,$hash,$version)
            }catch{$errorText=$_.Exception.GetBaseException().Message
                if($_.Exception.InnerException){$errorText=$_.Exception.InnerException.Message}}
        }
        $after=Get-State
        $keys=@($before.Keys)+@($after.Keys)|Sort-Object -Unique
        $changes=@($keys|Where-Object {$before[$_] -ne $after[$_]})
        if($cases[$case]){
            Assert-Profile (!$result -and $errorText.StartsWith($cases[$case]+':') -and !$changes.Count) "wrong refusal or writes $changes $errorText"
            $results[$case]=$cases[$case]
        }else{
            Assert-Profile ($result -and $result.Version -eq 1 -and $result.Operation -ceq 'package.saveProfile') "save failed $errorText"
            Assert-Profile ($result.ProjectId -ceq $identity.id -and $result.VehicleNamespace -ceq $identity.namespace -and
                $result.ProjectSha256 -ceq $before[$path] -and $result.ProfilePath -eq $profile -and
                $result.ProfileSha256 -ceq $after[$profile] -and $result.PreviousProfileSha256 -ceq $before[$profile] -and
                $result.PreviewSha256 -ceq $pin -and $result.PreviewImage -ceq $image -and !$result.CleanupPending.Count) 'receipt mismatch'
            Assert-Profile ($changes -contains $profile -and $after["$profile.bak"] -ceq $before[$profile] -and
                $changes.Count -eq (1+[int]($case -ne 'first'))) "unexpected changes $changes"
            $saved=Get-Content $profile -Raw|ConvertFrom-Json
            foreach($key in $fields.Keys){
                Assert-Profile ($result.$key -ceq $fields[$key].Trim() -and $saved.$key -ceq $result.$key) "incorrect $key"
            }
            Assert-Profile ($saved.PreviewImage -ceq $image) 'incorrect image'
            $results[$case]=$result
        }
    }finally{
        if($held){$held.Dispose()}
        if($form){$form.Dispose()}
    }
}
$results|ConvertTo-Json -Depth 6|Set-Content "$work/observations.json" -Encoding UTF8
if($Caller -eq 'Manager'){
    $client=Get-Content "$root/profile-Client/observations.json" -Raw|ConvertFrom-Json
    foreach($case in $cases.Keys){
        $expected=($client.$case|ConvertTo-Json -Depth 5).Replace('profile-Client','profile-Manager')
        Assert-Profile ($expected -ceq ($results[$case]|ConvertTo-Json -Depth 5)) 'client and manager disagree'
    }
}
Write-Output "$Caller verified $($results.Count) profile cases"

. "$PSScriptRoot/Check-SelectorPreview.ps1"
