param(
    [Parameter(Mandatory)][string]$WorkDirectory,
    [Parameter(Mandatory)][string]$Application,
    [Parameter(Mandatory)][string]$Checks,
    [Parameter(Mandatory)][string]$Archive
)
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell -STA.' }
$root = (New-Item -ItemType Directory -Path $WorkDirectory).FullName
$app = (Resolve-Path -LiteralPath $Application).Path
if ((Get-FileHash -LiteralPath $Archive).Hash -ne '9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759') {
    throw 'Review the changed Analytic Roadster before testing.'
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory($Archive, "$root/parent")
function Get-ParentInventory {
    Get-ChildItem -LiteralPath "$root/parent" -File -Recurse -Force | Sort-Object FullName |
        ForEach-Object { $_.FullName + ' ' + (Get-FileHash -LiteralPath $_.FullName).Hash }
}
$before = Get-ParentInventory
& "$app/runtime/python.exe" -I -B "$PSScriptRoot/check_export.py" $root --prepare-invalid
if ($LASTEXITCODE) { throw 'Desktop negative fixture preparation failed.' }
foreach ($file in 'BeamNG.Cad.Application.dll','BeamNG.Cad.Controls.dll','VehicleWorkspace.exe') {
    [void][Reflection.Assembly]::LoadFrom("$app/$file")
}
[void][Reflection.Assembly]::LoadFrom($Checks)
[DesktopChecks]::Run($root, $app)
if (Compare-Object $before (Get-ParentInventory)) { throw 'Parent capture changed.' }
& "$app/runtime/python.exe" -I -B "$PSScriptRoot/check_export.py" $root
if ($LASTEXITCODE) { throw 'Desktop export comparison failed.' }
