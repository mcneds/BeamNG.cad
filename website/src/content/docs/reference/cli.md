---
title: "Command-line tools"
description: "Command-line tools — beamng.cad documentation."
sidebar:
  order: 3
---

Run these commands from the **project root**, using the configured calibration interpreter. Paths below are examples to replace. CLI tools operate on explicit saved artifacts; they do not refresh your current SolidWorks selection unless the specific tool says so.

## Calibration worker

```powershell
$calibrationPython = 'C:\BeamNGCad\venv\Scripts\python.exe'
$generation = 'C:\BeamNGCad\builds\generation'
$game = 'D:\SteamLibrary\steamapps\common\BeamNG.drive'
$profile = 'C:\BeamNGCad\harness'

& $calibrationPython beamng.cad/FramePipeline/calibration_worker.py doctor
& $calibrationPython beamng.cad/FramePipeline/calibration_worker.py calibrate --job $generation
& $calibrationPython beamng.cad/FramePipeline/calibration_worker.py verify --job $generation --game $game --profile $profile --verification quick
```

Actions include `doctor`, `prepare`, `calibrate`, `package`, `verify` and `fixed-preview`. Read `--help` before composing non-UI jobs. Verification defaults to Full; `--resume` requires unchanged compatible inputs and `--save-report` keeps full successful-run diagnostics.

## Offline inventory

```powershell
& $calibrationPython beamng.cad/FramePipeline/component_worker.py inventory --project 'C:\CAD\vehicle.beamng-project.json' --output 'C:\BeamNGCad\inventory.json'
```

This regenerates inventory from saved exports. Use **Refresh tagged CAD** inside SolidWorks after changing CAD.

## Vehicle pilot

```powershell
& $calibrationPython tools/test-synthetic-vehicle.py 'C:\BeamNGCad\builds\vehicle\manifest.json' --scenario settle supported articulation --game $game --profile $profile
```

This tool also tests vehicles generated from real CAD. See [Verification](/guides/verification/) for pilot scope.

## Focused diagnostics

| Tool | Purpose |
| --- | --- |
| `tools/verify-dual-rate-spring.py` | Isolated two-stage spring response |
| `tools/verify-coilover-visuals.py` | Split shock rendering and motion |
| `tools/publish-reference-skeleton.py` | Build local illustration assets from verified source meshes |
| `tools/probe-drive-execution.py` | Controlled alternate execution-mode experiments |
| `tools/prune-diagnostics.py` | Audited retention of local development recordings |

These are specialist tools, not prerequisites for normal CAD use. Some retain workstation-specific defaults and require existing jobs, profiles or policies; inspect their help and source first. Benchmark outputs never create driving acceptance or installation receipts.

Multi-car experiments remain disabled by default after memory-growth and equivalence issues. Use normal independent recordings for acceptance.

## Build a final-drive variant and record it

In the SolidWorks **Build** page, open the intended assembly and configuration and choose **Publish vehicle capture**. Keep the returned snapshot SHA-256 with the capture directory. SolidWorks can close once publication finishes. Applications can await the same publisher through `SolidWorksCaptureApi.PublishAsync` on the SolidWorks owning STA thread with an active message loop. Supply the bound project, assembly path, expected configuration and a fresh output directory.

The following PowerShell example uses the calibration and CGAL interpreters selected in the add-in settings. Set `$snapshot` to the hash returned by the publisher, `$device` to the captured reduction device ID, and `$game` to the BeamNG.drive installation. Use a fresh package directory, recording directory and isolated game profile.

If the captured `project.json` has a `Driveline`, use the `id` of a
`type: "reduction"` entry in `Driveline.devices`. If the driveline instead comes
from a reviewed definition, use its reduction ID from `driveline.devices` in
`definition.json`. The reviewed CVT template without an explicit driveline uses
`rearReduction`. Supply the saved ID without adding the runtime `drive_` prefix.

```powershell
$worker = 'beamng.cad/FramePipeline'
$manifest = 'capture/capture.json'
& $calibrationPython "$worker/vehicle_capture.py" describe
& $calibrationPython "$worker/capture_manifest.py" verify $manifest --snapshot $snapshot
if ($LASTEXITCODE) { throw 'Capture verification failed.' }
& $calibrationPython "$worker/vehicle_capture.py" build $manifest --snapshot $snapshot --device $device --ratio 7 --cgal $cgalPython --output ratio-7
if ($LASTEXITCODE) { throw 'Variant build failed.' }
$revision = (Get-Content ratio-7/capture-build.json -Raw | ConvertFrom-Json).revision
& $calibrationPython "$worker/runtime_record.py" ratio-7 --revision $revision --scenario acceleration --game $game --profile $profile --output run-7
if ($LASTEXITCODE) { throw 'Recording failed.' }
Get-Content run-7/run-receipt.json -Raw | ConvertFrom-Json | Select-Object recordingCompleted, scenarioStatus, qualificationStatus
```

For a sweep, repeat the build and recording with the same snapshot hash and scenario, choosing a distinct ratio and fresh output directories each time. The runtime verifies the revision and effective reduction ratio on the spawned vehicle. Its receipt links the observed values to telemetry with units, coordinate conventions and simulation time. Scenario scores and physical qualification have their own statuses.

Capture publication checks each geometry index against the requested assembly configuration. If an index is missing its configuration or names another configuration, export that geometry again in SolidWorks. After an appearance edit, read the new `api_variant.revision` from the edited package's `manifest.json` before recording it.
