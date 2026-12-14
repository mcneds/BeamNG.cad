# Exercise worker Path.resolve() with real NTFS directory junctions.
# Accept only a new subdirectory of the disposable prepared fixture.
param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$Fixture,
      [Parameter(Mandatory)][string]$PythonExecutable)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Fixture).Path
$folder=(New-Item -ItemType Directory -Path (Join-Path $root 'junction-check')).FullName
[void][Reflection.Assembly]::LoadFrom((Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path)
function Get-FileDigest([string]$path){(Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant()}
$links=(New-Item -ItemType Directory -Path "$folder/aliases").FullName
$output=(New-Item -ItemType Directory -Path "$folder/builds").FullName
$game=(New-Item -ItemType Directory -Path "$folder/game").FullName
$mods=(New-Item -ItemType Directory -Path "$folder/mods").FullName
$project=Join-Path $folder 'project.json'
$profile=$project+'.profile.json'
$build=Join-Path $root 'B'
$parent=Join-Path $build 'static_frame_build.json'
[IO.File]::WriteAllText((Join-Path $game 'BeamNG.drive.exe'),'Inert game marker')
Copy-Item -LiteralPath "$root/B.selection.json" -Destination $project
Copy-Item -LiteralPath "$root/B.profile.json" -Destination $profile
$metadata=Get-Content -LiteralPath $profile -Raw|ConvertFrom-Json
$preview=[NullString]::Value
if($metadata.PreviewImage){$preview=Get-FileDigest $metadata.PreviewImage}
$vehicle=Get-Content -LiteralPath $project -Raw|ConvertFrom-Json
$name=$vehicle.Identity.namespace+'.zip'
Copy-Item -LiteralPath (Join-Path "$root/mods" $name) -Destination $mods
$old=Get-FileDigest (Join-Path $mods $name)
$aliases=@{parent=$build;output=$output;installation=$game;destination=$mods}
foreach($entry in $aliases.GetEnumerator()){
    $null=New-Item -ItemType Junction -Path (Join-Path $links $entry.Key) -Target $entry.Value
}
$inspection=[BeamNG.Cad.FramePipeline.PackageDeliveryInspection]
$review=$inspection::Open("$links/parent/static_frame_build.json","$links/destination",$project)
if($review.ReceiptPath -ne $parent -or $review.InstalledPath -ne (Join-Path $mods $name)){
    throw 'The inspection must identify the resolved build and destination before publication.'
}
$child=[BeamNG.Cad.FramePipeline.PackageRevision]::ApplyAsync($review,$PythonExecutable,"$links/output",
    (Get-FileDigest $profile),$preview).GetAwaiter().GetResult().Child
if((Split-Path (Split-Path $child.ReceiptPath)) -ne $output -or
    (Get-Content $child.ReceiptPath -Raw|ConvertFrom-Json).parent_receipt -ne $parent){
    throw 'Junction-backed child lost the physical output or parent receipt.'
}
$installed=[BeamNG.Cad.FramePipeline.PackageInstallation]::InstallAsync($child,$PythonExecutable,
    "$links/installation").GetAwaiter().GetResult()
$worker=Get-Content -LiteralPath $installed.ReceiptPath -Raw|ConvertFrom-Json
if($installed.Action -ne 'replaced' -or $installed.GameDirectory -ne $game -or $worker.game_directory -ne $game -or
    $installed.InstalledPath -ne (Join-Path $mods $name) -or $worker.installed_file -ne $installed.InstalledPath -or
    (Get-FileDigest $installed.InstalledPath) -ne $child.ArchiveSha256 -or
    (Split-Path $installed.BackupPath) -ne (Join-Path $folder 'TrueMeshExporter-backups') -or
    (Get-FileDigest $installed.BackupPath) -ne $old -or (Get-FileDigest $installed.ReceiptPath) -ne $installed.ReceiptSha256){
    throw 'Installation did not verify the physical mods, backup, game and receipt paths.'
}
$installed|ConvertTo-Json -Depth 5|Set-Content -LiteralPath "$folder/verified.json" -Encoding UTF8
Write-Output 'PASS resolved parent, child, game, mods and backup across four NTFS junctions.'
