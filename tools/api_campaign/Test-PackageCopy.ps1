param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Run in Windows PowerShell STA.'}
if(Test-Path -LiteralPath $Destination){throw 'Use an unused directory for package copy fixtures.'}
$root=(New-Item -ItemType Directory -Path $Destination).FullName
$dll=(Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')).Path
$interop=(Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($dll,$interop,'System.Core','System.Windows.Forms','System.Drawing','System.Web.Extensions','System.Runtime.Serialization')
Add-Type -Path @((Join-Path $PSScriptRoot 'MaterialAssemblyFixture.cs'),(Join-Path $PSScriptRoot 'PackageCopyCheck.cs')) -ReferencedAssemblies $refs
try {[PackageCopyCheck]::Run($root)}
catch {throw $_.Exception.GetBaseException().ToString()}
$python=Join-Path $env:BEAMNG_CAD_DEV_ROOT 'venv/Scripts/python.exe'
$pipeline=(Resolve-Path "$PSScriptRoot/../../beamng.cad/FramePipeline").Path
@'
import json, sys
from pathlib import Path
harness = Path(sys.argv[1]).parents[1] / 'dependencies' / 'cad-calibration' / 'Test Harness'
sys.path[:0] = [sys.argv[1], str(harness)]
from vehicle_calibration import load

root = Path(sys.argv[2]) / 'calibrated'
for receipt in json.loads((root / 'copies.json').read_bytes()):
    target = Path(receipt['Copy']['ProjectPath'])
    profile, raw, sidecar = load(json.loads(target.read_bytes()), target)
    if (target.parent == root or sidecar != Path(receipt['CalibrationPath'])
            or profile['name'] != 'Fixture' or raw != (root / 'record.json').read_bytes()):
        raise ValueError('The relocated project did not load its own calibration')
print('PASS production calibration loader reopened both independent copies')
'@ | & $python -B - $pipeline $root
if($LASTEXITCODE){throw 'Calibration readback failed.'}
