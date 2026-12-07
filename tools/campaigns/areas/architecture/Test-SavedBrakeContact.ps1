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
}
