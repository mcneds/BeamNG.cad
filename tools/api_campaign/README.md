# Automation API campaign

Start each continuation with [the goal prompt](GOAL.md), the active milestone, and the [decision-changing insights](key-insights.md).

The six milestones in [checkpoint.json](checkpoint.json) cover one engineering workflow, from CAD capture through three revision-linked driving recordings. Each row has an acceptance criterion. The dashboard counts each verified row once. The fraction measures milestone completion. Milestones can take different amounts of engineering time.

Read the shipped `FramePipeline/api_operations.json` or run `python -B vehicle_capture.py describe` to discover execution hosts, live context, required inputs and accepted provenance before starting SolidWorks or BeamNG.

## Capture contract v1

The capture directory contains a UTF-8 `capture.json`. Its format is `beamng.cad.capture`, its integer version is 1, and its identity is SHA-256 over the **exact manifest bytes**, including whitespace. The manifest identifies the existing 32-character project ID and source configuration. Each file has a case-sensitive artifact ID, a kind, a portable relative path, and the SHA-256 of its raw bytes. Paths resolve from the manifest directory. The inventory includes each file separately, including sidecars. Keep schema changes to the saved vehicle project independent of the capture envelope.

The [fixture](../../tests/fixtures/capture-v1/capture.json) contains a version 3 project, a geometry index, and a binary triangular mesh. The C# and Python readers verify the declared files. Build readiness also requires a vehicle-specific dependency inventory and the existing frame, joint and driveline checks. One example is the calibration record's generation path. The current frame compatibility check reopens both `cad_source.dae` and `material-snapshot.json` there. Other inputs include reviewed definitions, member and coilover geometry, texture files and any referenced numerical mass plan. A relocatable build needs explicit bindings for each applicable dependency while preserving original receipt bytes.

`python -B beamng.cad/FramePipeline/capture_manifest.py publish INVENTORY NEW_DIRECTORY` copies the declared inputs, verifies the staged bytes, and publishes the complete directory. `verify NEW_DIRECTORY/capture.json --snapshot SHA256` checks the pinned manifest and every listed input. Both commands return JSON and a nonzero exit on failure. This low-level command accepts a prepared inventory. In SolidWorks, the Build page and the native automation entry point prepare the inputs from the active document and publish the verified capture.

When refreshing a component that records native CAD moments, the add-in reads its live geometry and material assignments. An unassigned solid can use its current part-document density and native volume. For a sheet with no CAD density, a saved provisional density applies only to its listed body IDs. The geometry record identifies the source. The calibrated frame uses its existing geometry and material compatibility checks.

## Reproduce the portable contract check

From the API worktree in PowerShell, run:

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName api-capture-contract
$output = Join-Path $env:BEAMNG_CAD_RUN_ROOT bin
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$output/"
if ($LASTEXITCODE) { throw 'Add-in build failed.' }
& .\tools\Test-PortableCapture.ps1 -AssemblyPath "$output/beamng.cad.dll"
```

## Record a decision

For a full saved vehicle, use `python -B beamng.cad/FramePipeline/vehicle_capture.py capture PROJECT --configuration CONFIG --output CAPTURE`. For an offline build, use `build CAPTURE/capture.json --snapshot SHA256 --output REVISION --cgal CGAL_PYTHON` on the same entry point. The build privately stages the pinned files, binds frame, material, geometry and texture references, and calls the normal vehicle worker. The private capture can contain historical CAD provenance and machine paths. Each geometry index must identify the requested assembly configuration. Recapture a missing or mismatched index in SolidWorks before publishing or building.

The add-in Build page exposes **Publish vehicle capture**. Automation hosts use `SolidWorksCaptureApi.PublishAsync` on their SolidWorks STA with a running message loop, the specific project and assembly paths, expected configuration, fresh output directory and cancellation token. Native validation uses an owned read-only SolidWorks session and a copied project. To exercise the publisher on its owning STA, initialize development storage and run `Test-NativeCapture.ps1 -InProcess -BuildDirectory BIN -ProjectPath PROJECT -Configuration CONFIG` in Windows PowerShell STA. The harness launches a read-only assembly in an owned SolidWorks process and verifies the branch DLL path, native PID and wrong-context outcomes. It removes its temporary per-user test class when the operation returns. The checkpoint records current verification coverage.

Resume from the checkpoint's next check. Use an isolated output directory and profile. Save the full log locally. When the evidence satisfies a milestone's acceptance criterion, add a compact decision under `evidence/` with the gate ID, fixture, runtime, checks and run or receipt identity. Reference it from that milestone and advance the checkpoint time and next check. On a blocker or regression, update the next check and retain historical evidence. Remove the active evidence reference if the current result no longer meets the criterion.

Preview the projected report with `python -B tools/api_campaign/report.py`. Publish a reviewed change with `.\tools\api_campaign\Publish-Checkpoint.ps1`. The branch sends labels, verified states, checkpoint time and next check to the existing owner-authenticated dashboard. The Worker acknowledges the digest read back from its architecture record. Driving reports use a separate record and publisher. Anyone with the owner's dashboard session sees the new checkpoint on the next 30-second refresh. Updating a milestone requires publishing a checkpoint. Only changes to the dashboard code require a Worker deployment.

Maintain the dashboard Worker and assets on the branch that includes the architecture route when deploying UI changes. Before integrating with the driving branch, reconcile any later edits to its dashboard against the shared dashboard source baseline.

The Build page also offers **Build final-drive variant from capture**. Select the manifest and enter the stable reduction device ID and ratio. The managed entry point is `CapturedVariantApi.BuildAsync`. The equivalent CLI operation is `vehicle_capture.py build CAPTURE/capture.json --snapshot SHA256 --device DEVICE_ID --ratio RATIO --output REVISION --cgal CGAL_PYTHON`. Each successful request publishes `capture-build.json` in its revision directory. For reproducible packages, invoke the CLI with the calibration Python interpreter selected in the add-in settings, the same CGAL worker, and matching solver environment. The receipt includes Python and dependency versions.

For a runtime recording, use `runtime_record.py REVISION --revision REVISION_ID --scenario acceleration --game DRIVE_ROOT --profile OWNED_PROFILE --output NEW_RUN`. The recording API verifies the ZIP and extracts its listed assets into a private staging directory. The run receipt records the revision and ratio observed in the spawned vehicle. The checkpoint records current live coverage. A package editor such as appearance replacement writes the resulting revision to `manifest.json` under `api_variant.revision`. Read that value before recording the edited package. Historical API packages with version 1 physics snapshots require their original `capture-build.json` to identify the ZIP. Rebuild a historical derivative whose archive has no matching receipt.

For the complete acceptance run, close SolidWorks after publishing the capture. In a development storage session, run `Test-RecordedSweep.ps1` with the capture path and SHA-256, stable reduction device, three ratios, calibration and CGAL Python executables, game directory, and the shipped `FramePipeline` directory. It builds all three packages, runs the same scenario for each in its own recordings directory and checks their receipts against the immutable capture. It writes the results to `sweep/sweep.json` in the run directory. To retry recordings in a fresh run, pass `-PackageRoot` with the directory containing the three completed `ratio-*` packages. Each receipt must match the requested pin, stable device ID and ratio. The runtime verifies the exact ZIP before loading it.

### How the dashboard scores evidence

The progress bar counts completed milestones. Portable capture, runtime identity and the recorded sweep require pinned checker receipts in `receipts/`. The runtime identity receipt contains the two recording receipts, the mismatch check and its completion. Its workstation path is omitted. For recording milestones the checkpoint also pins the original build receipts in `receipts/builds/`. The publisher checks the revision, ZIP, capture, authored device ID, runtime device name and signed effective ratio against the build. The sweep checker compares the requested ratio with the positive build input and the compiled and observed ratios with the signed build output. A failed driving score is retained independently of recording completion.

Offline vehicle inputs, native capture and the headless variant sweep combine multiple experiments and engineering review. The dashboard labels those decisions manually reviewed. Missing or contradictory machine evidence displays as failed, and milestones awaiting evidence display as pending.
