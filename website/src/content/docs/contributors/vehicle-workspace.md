---
title: "Open a vehicle in the offline workspace"
description: "Inspect a Roadster, assign named points to engineering requests and compare seat-camera edits with the SolidWorks add-in."
sidebar:
  order: 2
---

Use the Windows workspace to inspect an assembly and review the points that each component needs. A **raw import** starts with mesh files and named measurements. A **prepared capture** already has component IDs, physical assignments and a calibrated frame. The seat editor uses the prepared capture.

For a prepared vehicle, [install the Windows desktop](/start/install/#open-a-prepared-vehicle-without-solidworks) to view, edit and export a capture with the bundled workers. The source workflow below also supports raw inputs.

## Try the shorter point list

Run these commands from the repository root in Windows PowerShell. Use a .NET SDK with .NET Framework 4.7.2 build support and the [Roadster Python environment](https://github.com/mcneds/BeamNG.cad/blob/main/tools/benchmarks/README.md#verify-a-fresh-checkout) on PATH. The checks run without SolidWorks or BeamNG.

```powershell
if ($env:BEAMNG_CAD_DEV_ROOT) {
    . .\tools\Enter-DevelopmentStorage.ps1 -RunName workspace-example
    $run = $env:BEAMNG_CAD_RUN_ROOT
} else {
    $run = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $run | Out-Null
}
$area = 'tools/campaigns/areas/universal'
$bin = Join-Path $run 'controls'
$example = Join-Path $run 'points'
$cli = 'beamng.cad/Standalone/neutral.py'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OPENBLAS_CORETYPE = 'Haswell'
$env:PYTHONHASHSEED = '0'
dotnet build "$area/WorkspaceChecks.csproj" -p:XCadRegDll=false -o $bin
if ($LASTEXITCODE) { throw 'Workspace build failed' }
python -B "$area/check_assignments.py" $example "$bin/WorkspaceChecks.exe"
if ($LASTEXITCODE) { throw 'Assignment check failed' }
$project = Join-Path $example 'reduced.json'
$pin = (Get-FileHash $project).Hash.ToLowerInvariant()
python -B $cli assign $project "$example/reduced-setup.json" "$example/reviewed.json" --snapshot $pin --executable "$bin/VehicleWorkspace.exe"
```

The list shows the request, its physical owner and the proposed source. Selecting an unresolved row highlights the owner. Hover over an assignment action for help or read its accessible description. Check the proposed sources and the count on each button before accepting a batch.

| Action | Roadster result |
| --- | --- |
| **Accept name matches** | 46 supplied positions |
| **Mirror across vehicle X = 0** | 20 opposite positions |
| **Reuse hubs for shaft ends** | 4 additional assignments at existing positions |

**Save reviewed assignments** writes a new revision once all 70 requests have a source. The example saves 24 CSV rows at the cost of two extra batch actions. It assumes a symmetric vehicle with the mirror plane declared in the setup. A hub and an outer shaft joint still have different owners.

For an asymmetric corner, include its own measurement. In the example, a 47th row moves the right front upper ball joint by 2 mm. Adding that row on reimport puts the old mirror on hold. Select the row in the tree or viewport and choose **Use selected point**. Clearing the source of a mirror or reuse also clears its dependents.

## Import your own assembly

Place one binary STL per body and a UTF-8 `points.csv` in a clean folder. A top-level STL names one occurrence. For a multibody occurrence, put its body STLs in a subfolder named for the occurrence. Export every body and point in the same assembly coordinates. Keep names stable across revisions.

An illustrative point list in millimetres might contain two hub centers.

```csv
name,x,y,z
FL.hub,630,280,1200
FR.hub,-630,280,1200
```

Set `$source` to the input folder. The following example assumes the assembly origin is the vehicle origin, vehicle +X follows source +X, vehicle +Y follows source −Z and vehicle +Z follows source +Y. Check these directions for your assembly before importing.

```powershell
$raw = Join-Path $run 'inspection.json'
$receipt = python -B $cli import $source $raw --units mm --origin 0 0 0 --vehicle-x 1 0 0 --vehicle-y 0 0 -1 --vehicle-z 0 1 0 --axis 'Front axle' FR.hub FL.hub | ConvertFrom-Json
python -B $cli open $raw --snapshot $receipt.snapshot --executable "$bin/VehicleWorkspace.exe"
```

The axis points from the first named point to the second. If two names share a position, choose the intended name when picking. The mesh supplies shape. You still need to identify the physical components and supply their mass properties.

Use the [assignment procedure](https://github.com/mcneds/BeamNG.cad/blob/main/tools/campaigns/areas/universal/procedure.md#guided-point-assignments) to prepare your own setup. Select the template categories, tag each occurrence and declare each fixed mount's parent and child. Keep saved revisions outside the export folder. Run `reimport` against the most recent reviewed project to inspect changed bodies and points before repairing held assignments.

## Generate from a reviewed import

After assigning the points, check the mass, center of mass, inertia and [material properties](/concepts/calibration/#where-material-properties-come-from) for each body. Keep the measurements tied to the body ID and mesh hash. Review the component methods, joints and fixed mounts before preparing the frame.

Use the [standalone generation commands](https://github.com/mcneds/BeamNG.cad/blob/main/tools/campaigns/areas/universal/procedure.md#calibrated-neutral-generation) to prepare the graph, inspect its supports and loads, approve the review and generate the package. A changed pickup, mass or material requires fresh preparation. In the result, check the optimizer status and individual load cases separately from the numerical limit. A generated package can still be diagnostic.

## Edit the same seat setting in both hosts

Use a fresh prepared example to open the seat editor. The following commands reuse the variables from the first example.

```powershell
$work = Join-Path $run 'camera'
python -B "$area/check_seat_camera.py" $work
if ($LASTEXITCODE) { throw 'Camera check failed' }
$pin = (Get-Content "$work/result.json" -Raw | ConvertFrom-Json).parent_snapshot
python -B beamng.cad/Standalone/workspace.py "$work/original/capture.json" --snapshot $pin --output "$work/manual" --executable "$bin/VehicleWorkspace.exe"
```

| Step | Offline workspace | SolidWorks add-in |
| --- | --- | --- |
| Open | Load the capture with its snapshot hash. | Open the assembly and its saved project. |
| Select | Pick the component in the tree or viewport. In **Seat camera**, choose **Use selected component**. | In the project workspace, open **Seat camera** and choose the saved component. |
| Save | Enter the height in millimetres and choose **Save copy and close**. Reopen the child capture with its new hash. | Enter the same height and save. The add-in checks the saved project and refreshes the session. |
| Refresh geometry | Export and reimport the source, then review changed references. | Use the add-in to refresh the CAD geometry and inspect live selections and mates. |

The Windows regression uses the synthetic accessory as the seat owner and changes the height from 400 to 650 mm. It compares every file inside the two hosts' packages at each height and checks for a vertical displacement of 0.25 m within one micrometre per axis. It exercises the compiled editor and production workers offline. Live CAD refresh, camera rendering in the game and physical qualification require separate checks.
