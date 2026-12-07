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
