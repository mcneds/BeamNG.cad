# Run from Test-PackageProfile in each caller process. A build with an unowned
# parent is valid only if its original JBeam still matches the parent package.
$source=Join-Path $root 'square.png'
$hull=Join-Path $root 'legacy/work/mochi_hull.off'
$foreign=Join-Path $root 'other/static_frame_build.json'
$legacy=Join-Path $root 'legacy/static_frame_build.json'
$frame=Join-Path $root 'A/static_frame_build.json'
$component=Join-Path $root 'preview-component/static_frame_build.json'
$revision=Join-Path $root 'preview-revision/static_frame_build.json'
$wire="OFF`n3 2 0`n0 0 0`n1 0 0`n0 1 0`n2 0 1`n2 1 2`n"
if($Caller -eq 'Client'){
    $square=New-Object Drawing.Bitmap(64,64)
    $paint=[Drawing.Graphics]::FromImage($square)
    try{$paint.Clear([Drawing.Color]::Red);$square.Save($source,[Drawing.Imaging.ImageFormat]::Png)}
    finally{$paint.Dispose();$square.Dispose()}
    Copy-Item $hull "$root/other/work/mochi_hull.off"
}
$outcomes=[ordered]@{}
$cases=[ordered]@{photo='';hull='';foreign='wrong_identity';loop='invalid_lineage';original='wrong_hull'
    component='';revision='';metadata='';unrelated='wrong_hull';replaced='wrong_hull';beams='';badindex='invalid_hull'
    badphoto='invalid_preview';badmesh='invalid_hull';profile='stale_profile';missing='missing_preview'
    receipt='stale_receipt';archive='changed_archive';project='stale_project'}
if($Caller -eq 'Client'){
    $cases.version='invalid_review'
    $cases.stale='stale_preview'
    $cases.mismatch='wrong_hull'
}else{$cases.cancel='cancelled'}
foreach($case in $cases.Keys){
    $dir=Join-Path $root "preview-$case"
    $path=Join-Path $dir 'project.json'
    $profile="$path.profile.json"
    $receipt=Join-Path $dir 'static_frame_build.json'
    $build=Get-Content "$root/A/static_frame_build.json" -Raw|ConvertFrom-Json
    $archive=Join-Path $dir $build.zip_file
    if(!(Test-Path -LiteralPath $dir)){
        $null=New-Item -ItemType Directory -Path (Split-Path $archive)
        Copy-Item (Join-Path "$root/A" $build.zip_file) $archive
        if($case -eq 'foreign'){$build.parent_receipt=$foreign}
        if($case -eq 'loop'){$build.parent_receipt=$receipt}
        if($case -eq 'original'){$build.identity_export.source_sha256='0'*64}
        if($case -in 'component','revision','metadata','unrelated'){
            $build.version=2
            $build.PSObject.Properties.Remove('identity_export')
            if($case -ne 'metadata'){$build.PSObject.Properties.Remove('customization')}
            $build.parent_receipt=switch($case){
                'component' {$frame}
                'unrelated' {Join-Path $root 'B/static_frame_build.json'}
                'revision' {$component}
                'metadata' {$revision}
            }
            $provenance=if($case -in 'component','unrelated'){
                @{'provenance/frame-receipt.json'=(Get-Digest $frame)}
            }else{@{'provenance/baseline-receipt.json'=(Get-Digest $component)}}
            $build|Add-Member -NotePropertyName component_provenance_sha256 -NotePropertyValue $provenance
        }
        if($case -eq 'replaced'){
            $build|Add-Member -NotePropertyName calibration -NotePropertyValue @{input_sha256=@{'mochi_hull.off'=(Get-Digest $hull)}}
        }
        [IO.File]::WriteAllText($receipt,($build|ConvertTo-Json -Depth 20))
        $info=Get-Content "$root/A.selection.json" -Raw|ConvertFrom-Json
        $info.LastBuildReceipt=$receipt
        [IO.File]::WriteAllText($path,($info|ConvertTo-Json -Depth 12))
    }
    $photo=$case -in 'photo','cancel','stale','version','badphoto','missing'
    $inputPath=if($photo){$source}elseif($case -eq 'mismatch'){Join-Path $root 'other/work/mochi_hull.off'}else{$hull}
    if($case -eq 'badphoto'){$inputPath=$path}
    $sourceHash=Get-Digest $inputPath
    if($case -eq 'missing'){$inputPath=Join-Path $dir 'missing.jpg'}
    if($case -eq 'stale'){$sourceHash='0'*64}
    $version=if($case -eq 'version'){2}else{1}
    $addedProfile=$false
    $form=$result=$changed=$delivery=$null
    $reason=''
    try{
        if($Caller -eq 'Client'){
            $review=[BeamNG.Cad.Preparation.SavedProjectOpening]::Open($path,$identity.id,(Get-Digest $path))
            if(!$photo){$delivery=[BeamNG.Cad.FramePipeline.PackageDeliveryInspection]::Open($receipt,'',$path)}
        }else{
            $form=New-TestManager $path $profile $dir
            if($photo){
                $picker=[Func[string]]{if($case -ne 'cancel'){return $inputPath}}
                $manager.GetProperty('ImagePicker',$flags).SetValue($form,$picker)
            }
        }
        $changed=switch($case){'receipt' {$receipt} 'archive' {$archive} 'project' {$path}}
        if($changed){
            $prior=[IO.File]::ReadAllBytes($changed)
            [IO.File]::AppendAllText($changed,' ')
        }
        if($case -in 'badmesh','beams','badindex','replaced'){
            $changed=$hull
            $prior=[IO.File]::ReadAllBytes($changed)
            $off=switch($case){
                'badmesh' {'OFF'}
                'beams' {$wire}
                'badindex' {$wire.Replace('2 1 2','2 1 3')}
                'replaced' {"OFF`n3 1 0`n0 0 0`n1 0 0`n0 1 0`n3 0 1 2`n"}
            }
            [IO.File]::WriteAllText($changed,$off)
            $sourceHash=Get-Digest $changed
        }
        if($case -eq 'profile'){[IO.File]::Copy("$root/A.profile.json",$profile);$addedProfile=$true}
        $before=Get-State
        if($form){
            $caption=if($photo){'Choose image...'}else{'Use hull image'}
            $status=$form.Controls.Find('ModStatus',$true)[0]
            $initial=$status.Text
            (Find-Action $form $caption).PerformClick()
            [Windows.Forms.Application]::DoEvents()
            [DeliveryInspectionUi]::RequireHealthy()
            $result=$manager.GetProperty('LastPreview',$flags).GetValue($form)
            if(!$result){$manager.GetMethod('OnActivated',$flags).Invoke($form,[object[]]@([EventArgs]::Empty))}
            [DeliveryInspectionUi]::RequireHealthy()
            if(!$result){$reason=if($status.Text -ceq $initial){'cancelled'}else{$status.Text.Split(':')[0]}}
            Assert-Profile (($null -ne $result) -eq ($null -ne $form.Controls.Find('ModPreview',$true)[0].Image)) 'display mismatch'
        }else{
            try{$result=[BeamNG.Cad.FramePipeline.PackagePreview]::Create($review,$inputPath,$sourceHash,$delivery,$version)}
            catch{$reason=$_.Exception.InnerException.Message.Split(':')[0]}
        }
        $after=Get-State
        if($cases[$case]){
            Assert-Profile (!$result -and $reason -ceq $cases[$case]) "expected $($cases[$case]), got $reason"
            $outcomes[$case]=$reason
        }else{
            Assert-Profile ($result -and $result.Operation -ceq 'package.createPreview' -and $result.Version -eq 1) "create failed $reason"
            $file=$result.PreviewImage
            Assert-Profile (!$before.Contains($file) -and (Split-Path $file) -eq (Join-Path $dir 'mod-images') -and
                $after[$file] -ceq $result.PreviewSha256) 'new image path or hash'
            $after.Remove($file)
            $pins=if(!$photo){
                Get-Digest $receipt
                if($case -eq 'metadata'){Get-Digest $revision}
                if($case -in 'revision','metadata'){Get-Digest $component}
                if($case -in 'component','revision','metadata'){Get-Digest $frame}
                Get-Digest $legacy
            }
            Assert-Profile ($result.ProjectSha256 -ceq $before[$path] -and $result.ProjectId -ceq $identity.id -and
                $result.VehicleNamespace -ceq $identity.namespace -and $result.SourcePath -eq $inputPath -and
                $result.SourceSha256 -ceq $sourceHash -and ($result.ReceiptHashes -join ',') -ceq ($pins -join ',')) 'unexpected provenance'
            $picture=[Drawing.Bitmap]::FromFile($file)
            try{
                Assert-Profile ($picture.Width -eq 1024 -and $picture.Height -eq 576 -and
                    $picture.Width -eq $result.WidthPixels -and $picture.Height -eq $result.HeightPixels -and
                    $picture.RawFormat.Guid -eq [Drawing.Imaging.ImageFormat]::Jpeg.Guid) 'selector dimensions or format'
                if($photo){
                    foreach($x in 200,824){Assert-Profile ($picture.GetPixel($x,288).R -lt 50) 'expected padding'}
                    foreach($x in 250,774){Assert-Profile ($picture.GetPixel($x,288).R -gt 230) 'expected red image'}
                }
            }finally{$picture.Dispose()}
            $outcomes[$case]=$result
        }
        Assert-Profile (($before|ConvertTo-Json) -ceq ($after|ConvertTo-Json)) 'unintended write'
    }finally{
        if($case -eq 'profile' -and $addedProfile){Remove-Item -LiteralPath $profile}
        if($changed){[IO.File]::WriteAllBytes($changed,$prior)}
        if($form){$form.Dispose()}
    }
}
$outcomes|ConvertTo-Json -Depth 5|Set-Content "$work/previews.json" -Encoding UTF8
if($Caller -eq 'Manager'){
    $client=Get-Content "$root/profile-Client/previews.json" -Raw|ConvertFrom-Json
    foreach($case in $cases.Keys|Where-Object {$_ -ne 'cancel'}){
        $expected=$client.$case
        if(!$cases[$case]){
            Assert-Profile ($expected.PreviewImage -ne $outcomes[$case].PreviewImage) 'reused another image'
            $expected.PreviewImage=$outcomes[$case].PreviewImage
        }
        Assert-Profile (($expected|ConvertTo-Json) -ceq ($outcomes[$case]|ConvertTo-Json)) 'preview receipts disagree'
    }
}
Write-Output "$Caller verified $($outcomes.Count) preview cases"
