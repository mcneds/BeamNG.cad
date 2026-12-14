param([Parameter(Mandatory)][string]$AssemblyPath, [Parameter(Mandatory)][string]$WorkDirectory)
$ErrorActionPreference='Stop'
[void][Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $AssemblyPath).Path)
$dir=New-Item -ItemType Directory -Path $WorkDirectory -ErrorAction Stop
$path=Join-Path $dir.FullName 'vehicle.beamng-project.json'
$face=@{FaceReference='AQ==';ComponentReference='Ag==';BodyId='pad';AreaM2=0.01}
$patch=@{Configuration='Default';Document='saved.SLDASM';AreaM2=0.01;Faces=@($face)}
$brake=@{Type='caliper';Mount='hub';Station='FL';Contact=$patch}
$project=@{Version=3;Identity=@{id='c5e7276df92b428abe81d76ca0728721';namespace='frame_cal_v3_c5e7276d'};Components=@(@{Id='pad';Name='Pad';Brake=$brake})}
function WriteFixture {
    [IO.File]::WriteAllText($path,($project | ConvertTo-Json -Depth 10),[Text.UTF8Encoding]::new($false))
}
function Submit {
    $pin=(Get-FileHash $path).Hash.ToLowerInvariant()
    [BeamNG.Cad.Preparation.VehicleConfiguration]::SetBrakeComponent($path,$pin,'pad','caliper','hub','FL')
}
WriteFixture
$valid=Submit
if ($valid.FaceCount -ne 1 -or $valid.ContactAreaM2 -ne 0.01) {throw 'Expected the saved positive face measurement.'}
$projectType=[BeamNG.Cad.Preparation.VehicleConfiguration].Assembly.GetType('BeamNG.Cad.Preparation.VehicleProject',$true)
foreach ($case in 'negative-area','fabricated','wrong-type','wrong-mount','wrong-station','moved') {
    $draft=$projectType::Load($path)
    $settings=$draft.Components[0].Brake
    $expected=switch ($case) {
        negative-area { $settings.Contact.AreaM2=-1; 'invalid_contact' }
        fabricated { $settings.Contact.AreaM2=0.02; $settings.Contact.Faces[0].AreaM2=0.02; 'unmeasured_contact' }
        wrong-type { $settings.Type='shoe'; 'Choose rotor or caliper' }
        wrong-mount { $settings.Mount='wheel'; 'Choose hub or axle' }
        wrong-station { $settings.Station='front'; 'Choose a corner' }
        moved { $settings.Station='FR'; 'unmeasured_contact' }
    }
    $before=(Get-FileHash $path).Hash
    try { $draft.Save(); throw "Accepted $case" }
    catch { if ($_.Exception.GetBaseException().Message -notlike "$expected*") {throw} }
    if ((Get-FileHash $path).Hash -ne $before) {throw "Saved bytes changed after $case"}
    Write-Output "PASS $case refused at save"
}
$changed=[BeamNG.Cad.Preparation.VehicleConfiguration]::SetBrakeComponent($path,$valid.SavedProjectSha256,'pad','rotor','axle','front')
if ($changed.FaceCount -ne 0 -or $null -ne $projectType::Load($path).Components[0].Brake.Contact) { throw 'Rotor kept a contact' }
foreach ($case in 'negative','inconsistent','duplicate','missing-faces','missing-owner') {
    $patch.Faces=@($face); $patch.AreaM2=0.01; $face.BodyId='pad'
    switch ($case) {
        negative { $patch.AreaM2=-1 }
        inconsistent { $patch.AreaM2=0.03 }
        duplicate { $patch.Faces=@($face,$face); $patch.AreaM2=0.02 }
        missing-faces { $patch.Faces=$null }
        missing-owner { $face.BodyId='' }
    }
    WriteFixture
    $before=(Get-FileHash $path).Hash
    try { Submit; throw "Unexpected receipt for $case" }
    catch { if ($_.Exception.GetBaseException().Message -notlike 'invalid_contact:*') {throw} }
    if ((Get-FileHash $path).Hash -ne $before) {throw "Saved bytes changed after $case"}
    Write-Output "PASS $case refused before save"
    $draft=$projectType::Load($path)
    $draft.Components[0].Name='Awaiting repair'
    $draft.Save()
    if ($projectType::Load($path).Components[0].Name -ne 'Awaiting repair') {throw 'Could not edit unrelated field'}
}
