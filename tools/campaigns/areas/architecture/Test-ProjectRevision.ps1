param([Parameter(Mandatory)][string]$AssemblyPath,[Parameter(Mandatory)][string]$WorkDirectory)
$ErrorActionPreference='Stop'
$root=(New-Item -ItemType Directory -Path $WorkDirectory).FullName
$assembly=[Reflection.Assembly]::LoadFrom((Resolve-Path $AssemblyPath).Path)
$projectType=$assembly.GetType('BeamNG.Cad.Preparation.VehicleProject',$true)
$seed='{"Version":2,"Identity":{"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","namespace":"car_aaaaaaaa"},"SourceDocument":"car.SLDASM","Anchors":[],"Components":[{"Id":"pad","Name":"original"}],"Connections":[],"JointWorkspace":{"Mode":"legacy"}}'
function Fixture($name) {
    $file=Join-Path $root "$name.json"
    [IO.File]::WriteAllText($file,$seed)
    $file
}
function Refuses($message,[scriptblock]$action) {
    try { & $action }
    catch { if ($_.Exception.GetBaseException().Message -notlike "*$message*"){throw}; return }
    throw "Accepted $message"
}
$path=Fixture 'replace'
$stale=$projectType::Load($path)
[IO.File]::WriteAllText($path,$seed.Replace('aaaaaaaa','bbbbbbbb'))
$pin=(Get-FileHash $path).Hash
Refuses 'stale_project' { $stale.Save() }
if ((Get-FileHash $path).Hash -ne $pin -or $stale.Identity.Id -ne ('a'*32)){throw 'Replaced project changed'}
Refuses 'stale_project' { $stale.SelectBuild('from old project') }
if ((Get-FileHash $path).Hash -ne $pin){throw 'Receipt applied to replacement project'}
Write-Output 'PASS stale object cannot save or select build on replacement project'
$path=Fixture 'concurrent'
$first=$projectType::Load($path)
$second=$projectType::Load($path)
$first.Components[0].Name='first edit'; $first.Save()
$pin=(Get-FileHash $path).Hash
$second.Components[0].Name='second edit'
Refuses 'stale_project' { $second.Save() }
if ((Get-FileHash $path).Hash -ne $pin -or $second.Components[0].Name -ne 'second edit'){throw 'Conflict changed file or draft'}
Write-Output 'PASS conflict after legacy migration preserves saved bytes and pending edit'
$path=Fixture 'merge'
$first=$projectType::Load($path); $second=$projectType::Load($path)
$first.Components[0].CustomMassKg=12; $first.Save()
$second.Components[0].Name='concurrent name'; $second.Save()
$result=$projectType::Load($path)
if ($result.Components[0].Name -ne 'concurrent name' -or $result.Components[0].CustomMassKg -ne 12){throw 'Lost independent physical edit'}
Write-Output 'PASS independent physical edits still merge'
$destination=Join-Path $root 'fork.json'
[IO.File]::WriteAllText("$destination.profile.json",'existing')
Refuses 'profile' { $result.Fork($destination) }
if ([IO.File]::Exists($destination) -or [IO.File]::ReadAllText("$destination.profile.json") -ne 'existing'){throw 'Fork overwrote occupied destination'}
Write-Output 'PASS fork preserves an occupied profile'
$copy=$result.Fork((Join-Path $root 'independent.json'))
if ($copy.Identity.Id -eq $result.Identity.Id -or !(Test-Path $copy.ProfilePath)){throw 'Fork lacks its own identity or profile'}
$copy.Components[0].Name='fork edit'
$copy.Save()
if ($projectType::Load($path).Components[0].Name -ne 'concurrent name'){throw 'Fork edited the source'}
Write-Output 'PASS independent fork saves to its published destination'
$removed=Fixture 'deleted'
$draft=$projectType::Load($removed)
[IO.File]::Delete($removed)
Refuses 'stale_project' { $draft.Save() }
if ([IO.File]::Exists($removed)){throw 'Draft recreated a deleted project'}
Write-Output 'PASS deleted project stays deleted'
# Reference-bearing settings written after a draft opens must not bypass its
# component/mount deletion guards. These checks use the compiled serializer and
# save path; the saved mount references are synthetic and need no CAD host.
$configurationType=$assembly.GetType('BeamNG.Cad.Preparation.VehicleConfiguration',$true)
$path=Fixture 'seat-component-delete'
$draft=$projectType::Load($path)
$receipt=$configurationType::SetSeatCamera($path,(Get-FileHash $path).Hash.ToLowerInvariant(),'pad',0.65)
$pin=(Get-FileHash $path).Hash
$draft.Components.Clear()
Refuses 'stale_project' { $draft.Save() }
if ((Get-FileHash $path).Hash -ne $pin -or $draft.Components.Count -ne 0 -or $null -ne $draft.SeatCamera) {
    throw 'Stale component deletion changed the saved seat camera or pending draft'
}
Write-Output 'PASS stale component deletion preserves a newly saved seat camera and the pending draft'

$bindingSeed='{"Version":3,"Identity":{"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","namespace":"car_aaaaaaaa"},"SourceDocument":"car.SLDASM","Components":[{"Id":"ownerA","Name":"Left"},{"Id":"ownerB","Name":"Right"}],"Anchors":[{"Id":"pinA","ComponentId":"ownerA","CoordinateSpace":"component","Offset":[0,0,0],"Position":[0,0,0],"ComponentReference":"Aw==","References":["AQ=="],"BodyReferences":["BQ=="]},{"Id":"pinB","ComponentId":"ownerB","CoordinateSpace":"component","Offset":[0,0,0],"Position":[0.4,0,0],"ComponentReference":"BA==","References":["Ag=="],"BodyReferences":["Bg=="]}],"LimitStraps":[],"Connections":[],"JointWorkspace":{"Mode":"legacy"}}'
function BindingFixture($name) {
    $file=Join-Path $root "$name.json"
    [IO.File]::WriteAllText($file,$bindingSeed)
    $file
}
function WriteFixtureStrap($path) {
    $strap='{"Id":"stale-save-strap","AnchorA":"pinA","AnchorB":"pinB","OwnerA":"ownerA","OwnerB":"ownerB","TautLengthM":0.5,"StiffnessNPerM":20000,"ExtensionDampingNsPerM":10}'
    [IO.File]::WriteAllText($path,$bindingSeed.Replace('"LimitStraps":[]','"LimitStraps":['+$strap+']'))
    $writer=$projectType::Load($path)
    if ($writer.LimitStraps.Count -ne 1) { throw 'Fixture strap is missing' }
    $writer.Save()
}
foreach ($kind in 'mount','component') {
    $path=BindingFixture "strap-$kind-delete"
    $draft=$projectType::Load($path)
    WriteFixtureStrap $path
    $pin=(Get-FileHash $path).Hash
    $draft.Anchors.RemoveAt(0)
    if ($kind -eq 'component') { $draft.Components.RemoveAt(0) }
    $remaining=$draft.Components.Count
    Refuses 'stale_project' { $draft.Save() }
    if ((Get-FileHash $path).Hash -ne $pin -or $draft.Anchors.Count -ne 1 -or
        $draft.Components.Count -ne $remaining -or $draft.LimitStraps.Count -ne 0) {
        throw "Stale $kind deletion changed the saved strap or pending draft"
    }
    Write-Output "PASS stale $kind deletion preserves a newly saved strap and the pending draft"
}

$path=BindingFixture 'physical-merge-with-bindings'
WriteFixtureStrap $path
$receipt=$configurationType::SetSeatCamera($path,(Get-FileHash $path).Hash.ToLowerInvariant(),'ownerA',0.65)
$first=$projectType::Load($path); $second=$projectType::Load($path)
$first.Components[0].CustomMassKg=12; $first.Save()
$second.Components[1].Name='concurrent name'; $second.Save()
$result=$projectType::Load($path)
if ($result.Components[0].CustomMassKg -ne 12 -or $result.Components[1].Name -ne 'concurrent name' -or
    $result.SeatCamera.ComponentId -ne 'ownerA' -or $result.SeatCamera.HeightM -ne 0.65 -or
    $result.LimitStraps.Count -ne 1 -or $result.LimitStraps[0].AnchorA -ne 'pinA' -or
    $result.LimitStraps[0].AnchorB -ne 'pinB' -or $result.Anchors.Count -ne 2) {
    throw 'Lost independent physical edit or unchanged camera/strap bindings'
}
Write-Output 'PASS independent physical inputs merge with unchanged camera and strap bindings'

$fork=$result.Fork((Join-Path $root 'bound-fork.json'))
if ($fork.LimitStraps.Count -ne 1 -or $fork.SeatCamera.ComponentId -ne 'ownerA') { throw 'Lost fork bindings' }
$snapshot=$projectType.GetMethod('Snapshot',[Reflection.BindingFlags]'Instance,NonPublic')
$fork.SeatCamera.HeightM=0.8
$snapshot.Invoke($fork,@()).Save()
if ($projectType::Load($fork.FilePath).SeatCamera.HeightM -ne 0.8) { throw 'Snapshot discarded the seat edit' }
foreach ($case in 'negative-length','unchecked-length','same-owner','orphan-mount','short-span','duplicate',
    'visual-owner','bad-seat','orphan-seat','bad-snapshot','duplicate-component',
    'blank-reference','three-references','short-offset','infinite-offset',
    'missing-occurrence','invalid-occurrence','invalid-point','invalid-body') {
    $draft=$projectType::Load($path)
    $strap=$draft.LimitStraps[0]
    $expected=switch ($case) {
        negative-length { $strap.TautLengthM=-1; 'positive taut length' }
        unchecked-length { $strap.TautLengthM=0.6; 'unchecked_strap' }
        same-owner { $strap.OwnerA='ownerB'; 'two different physical owners' }
        orphan-mount { $draft.Anchors.RemoveAt(0); 'CAD mount' }
        blank-reference { $draft.Anchors[0].References[0]=' '; 'CAD mount' }
        missing-occurrence { $draft.Anchors[0].ComponentReference=$null; 'CAD mount' }
        invalid-occurrence { $draft.Anchors[0].ComponentReference='!'; 'CAD mount' }
        invalid-point { $draft.Anchors[0].References[0]='!'; 'CAD mount' }
        invalid-body { $draft.Anchors[0].BodyReferences[0]='!'; 'CAD mount' }
        three-references {
            foreach ($reference in 'Aw==','BA==') {
                $draft.Anchors[0].References.Add($reference)
                $draft.Anchors[0].BodyReferences.Add('BQ==')
            }
            'CAD mount'
        }
        short-offset { $draft.Anchors[0].Offset=@(0,0); 'Mount offsets' }
        infinite-offset { $draft.Anchors[0].Offset[1]=[double]::PositiveInfinity; 'Mount offsets' }
        short-span { $draft.Anchors[1].Position[0]=0.8; 'positive taut length' }
        duplicate { $draft.LimitStraps.Add($strap); 'Duplicate' }
        duplicate-component { $draft.Components.Add($draft.Components[0]); 'unique ID' }
        visual-owner { $draft.Components[1].Representation='visual_only'; 'CAD mount' }
        bad-seat { $draft.SeatCamera.HeightM=-1; 'Seat height' }
        orphan-seat { $draft.Components.RemoveAt(0); 'missing_component' }
        bad-snapshot {
            $draft.SeatCamera.HeightM=4
            $draft=$snapshot.Invoke($draft,@())
            'Seat height'
        }
    }
    $pin=(Get-FileHash $path).Hash
    $pending=$draft | ConvertTo-Json -Depth 12 -Compress
    Refuses $expected { $draft.Save() }
    if ((Get-FileHash $path).Hash -ne $pin -or ($draft | ConvertTo-Json -Depth 12 -Compress) -cne $pending) {
        throw "Refusal changed file or pending draft for $case"
    }
    Write-Output "PASS $case refused at save"
}
$datum=$projectType::Load($path)
$bodies=$datum.Anchors[0].BodyReferences
$bodies.GetType().GetProperty('Item').SetValue($bodies,$null,@(0))
$datum.Save()
if ($null -ne $projectType::Load($path).Anchors[0].BodyReferences[0]) { throw 'Lost the datum body reference' }
$legacy=Join-Path $root 'unresolved-strap.json'
[IO.File]::WriteAllText($legacy,[IO.File]::ReadAllText($path).Replace('Aw==','!'))
$draft=$projectType::Load($legacy)
if ($draft.Anchors[0].ComponentReference -ne '!') { throw 'Expected malformed historical occurrence' }
$draft.Components[0].Name='Awaiting repair'
$draft.Save()
if ($projectType::Load($legacy).Anchors[0].ComponentReference -ne '!') { throw 'Modified an unchanged historical binding' }
Write-Output 'PASS datum and unchanged historical occurrence retained'

$path=Fixture 'invalid-before-backup'
$draft=$projectType::Load($path)
$draft.SeatCamera=$result.SeatCamera
Refuses 'missing_component' { $draft.Save() }
if (Test-Path "$path.v2.bak") { throw 'Invalid edit created a migration backup' }

$path=Fixture 'failed-merge'
$initial=$projectType::Load($path)
$initial.Components[0].CustomMassKg=99
$initial.Save()
[void]$configurationType::SetSeatCamera($path,(Get-FileHash $path).Hash.ToLowerInvariant(),'pad',0.65)
$draft=$projectType::Load($path)
$writer=$projectType::Load($path)
$writer.Components[0].CustomMassKg=12
$writer.Save()
$pin=(Get-FileHash $path).Hash
$draft.SeatCamera.HeightM=-1
Refuses 'Seat height' { $draft.Save() }
if ((Get-FileHash $path).Hash -ne $pin -or $draft.Components[0].CustomMassKg -ne 99 -or $draft.SeatCamera.HeightM -ne -1) {
    throw 'A failed save adopted an unrelated edit'
}
$writer.Components[0].CustomMassKg=99
$writer.Save()
$draft.SeatCamera.HeightM=0.8
$draft.Save()
$result=$projectType::Load($path)
if ($result.Components[0].CustomMassKg -ne 99 -or $result.SeatCamera.HeightM -ne 0.8) { throw 'Retry published a stale mass' }
Write-Output 'PASS validation refusal and retry preserve concurrent mass edits'
