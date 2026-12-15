param(
    [Parameter(Mandatory)][string]$OutputDirectory,
    [ValidateRange(0, 65535)][int]$BuildNumber = 0
)
$ErrorActionPreference = 'Stop'
$root = (New-Item -ItemType Directory -Path $OutputDirectory).FullName
$payload = Join-Path $root 'app'
$repo = Split-Path $PSScriptRoot
& dotnet build "$repo/beamng.cad/Standalone/Workspace.csproj" -c Release -p:XCadRegDll=false -p:DebugType=None -o $payload
if ($LASTEXITCODE) { throw 'Desktop compilation failed.' }
$python = & uv python find --managed-python 3.12.16
if ($LASTEXITCODE) { throw 'Install the managed CPython 3.12.16 runtime first.' }
& $python -I -B "$PSScriptRoot/stage_desktop.py" $payload
if ($LASTEXITCODE) { throw 'Desktop staging failed.' }
& uv pip install --python $python --target "$payload/runtime/Lib/site-packages" --only-binary :all: --link-mode copy -r "$repo/tools/benchmarks/requirements.txt"
if ($LASTEXITCODE) { throw 'Desktop dependencies failed.' }
& wix build "$PSScriptRoot/Desktop.wxs" -arch x64 -pdbtype none -d "Payload=$payload" -d "Version=0.1.$BuildNumber" -intermediateFolder "$root/wix" -o "$root/BeamNG.cad.Desktop.msi"
if ($LASTEXITCODE) { throw 'Desktop MSI failed.' }
