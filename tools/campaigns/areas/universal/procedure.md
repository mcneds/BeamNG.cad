# Universal vehicle authoring

[Architecture #26](https://github.com/mcneds/BeamNG.cad/issues/26) covers both hosts. [Offline editors #105](https://github.com/mcneds/BeamNG.cad/issues/105) establish the shared controls. [Universal import #111](https://github.com/mcneds/BeamNG.cad/issues/111) adds raw authoring and cross-host verification.

Resume from the [checkpoint](checkpoint.md). Use the [campaign workflow](../../README.md) for each independently reviewable decision. Record the revision, fixture identity, commands, observed results, failures and next discriminating check in the checkpoint with each decision. Keep run files outside Git. Work on copies in isolated development storage. Offline checks must leave the public fixture unchanged and run without launching SolidWorks or BeamNG.

## Delivery and acceptance

1. **Offline editor.** Trace the production control, saved project, validators, capture reader and worker. List which actions require live selection, retrieval or COM. Use a Windows STA test on a writable Roadster copy to drive the real editor through the [offline camera cases](#offline-seat-camera). Compare the generated camera displacement with the requested height difference after unit conversion. Check refused edits leave the saved bytes unchanged. Document a clean-checkout command and remaining native checks for contributors.
2. **Shared 3D workspace.** Reuse the offline executable for the standalone host. Separate the imported selection provider from SolidWorks selection and associative refresh. Evaluate the frame preview and reference skeleton for rendering and picking. Demonstrate selecting, hiding and highlighting components and picking named points with stable IDs in the tree and viewport. Exercise the same engineering panels and worker calls with both providers. Keep native commands explicitly unavailable when unsupported.
3. **Neutral import.** Start with one STL per body in assembly coordinates plus a CSV with columns `name,x,y,z`. Require explicit units, origin and oriented vehicle axes. Store the transform and stable occurrence and body identities in the project. Support axes from two ordered points and reject degenerate pairs. Record reviewed body grouping and physical properties with sources, including mass, density and inertia where required. A display mesh supplies neither joint ownership nor missing physical data.
4. **Point assignment.** Derive a fillable list from the selected templates, component tags, driveline and attachment requirements. Use the catalog and existing binding operations. Keep imported locations separate from engineering assignments. Offer exact-name proposals, arbitrary-name picking, explicit reuse and reviewed mirroring about a declared plane. Show the next unresolved request with its owner highlighted. Test an asymmetric corner, ambiguous names, missing points and foreign owners. Never merge coincident locations automatically.
5. **Reimport.** Save and reopen, reorder unchanged files, then replace a body and move a referenced point. Retain unambiguous unchanged bindings, flag stale or ambiguous owners for repair and invalidate dependent calibration. Check failed imports preserve the last valid project. Reject generation while required inputs remain unresolved.
6. **Production equivalence.** Build a redistributable raw example independently from the Roadster recipe. Keep prepared projects, bindings, frame receipts and calibration out of the raw inputs. Prepare and calibrate through the supported operations. Generate with the production worker. Pin producer versions, normalization rules and justified per-field tolerances before comparing resolved owners, reference coordinates, mass properties and generated vehicle physics with the independent benchmark. Report the first difference and its limit. Record native integration and physical qualification separately.
7. **Two-host regression.** Build shared and standalone code without SolidWorks interop, build the add-in with COM registration disabled and verify one shared engineering change in both hosts. Enforce the dependency boundary in CI. Maintain one handbook workflow with host-specific import, selection and refresh steps. Defer optional CAD exporters until the neutral route works.

## Offline seat camera

Use Windows PowerShell 5.1 (STA) and the [Roadster Python environment](../../../benchmarks/README.md#verify-a-fresh-checkout). The following commands assume the pinned environment is on PATH. In a fresh checkout install its requirements first. Run from the repository root. Choose a fresh output directory on machines without development storage.

```powershell
if ($env:BEAMNG_CAD_DEV_ROOT) {
    . .\tools\Enter-DevelopmentStorage.ps1 -RunName roadster-camera
    $work = Join-Path $env:BEAMNG_CAD_RUN_ROOT 'camera'
} else {
    $work = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
}
$env:OPENBLAS_NUM_THREADS = '1'
$env:OPENBLAS_CORETYPE = 'Haswell'
$env:PYTHONHASHSEED = '0'
$area = 'tools/campaigns/areas/universal'
python -B "$area/check_seat_camera.py" $work
if ($LASTEXITCODE) { throw 'Roadster camera check failed' }
python -B -m unittest discover -s tests -p test_capture_edits.py
```

The [check](check_seat_camera.py) unpacks a verified copy, runs the [STA test](Test-SeatCamera.ps1) without showing a window and writes two builds and `result.json` under the fresh directory. The synthetic `accessory` component provides a geometry owner for this test. Select it at 400 mm, reopen the derived capture, change to 650 mm and reopen again. Switching **Off** must remove the saved setting. The test requires the generated view to move 0.25 m vertically within 0.000001 m, with no horizontal motion beyond the same tolerance. It checks the packaged camera expression and reference nodes. Actual in-game rendering remains a separate check.

To try an edit interactively after the check, use a fresh destination for each save. Reopen by passing the new manifest and its returned snapshot. Cancel leaves the destination absent.

```powershell
$manifest = Join-Path $work 'original/capture.json'
$pin = (Get-Content (Join-Path $work 'result.json') -Raw | ConvertFrom-Json).parent_snapshot
powershell.exe -NoProfile -STA -File "$area/Edit-SeatCamera.ps1" -Manifest $manifest -Snapshot $pin -Destination (Join-Path $work 'manual')
```

| Boundary | Offline | SolidWorks add-in |
| --- | --- | --- |
| Controls | [SeatCameraEditor](../../../../beamng.cad/Shared/Controls/SeatCameraEditor.cs) works from saved IDs and display names, disambiguates repeated names and converts millimetres to metres. | [ProjectWorkspace](../../../../beamng.cad/UI/ProjectWorkspace.SeatCamera.cs) hosts the same controls with its registered button and handbook. |
| Read and save | [The adapter](SeatCamera.ps1) uses pinned `capture.inspect` queries for component types and camera settings. [Derivation](../../../../beamng.cad/FramePipeline/capture_variant.py) publishes an immutable child, rejects a changed parent and replays the edit history. | [VehicleConfiguration.SetSeatCamera](../../../../beamng.cad/Preparation/VehicleConfiguration.cs) rechecks the saved project pin and owner before saving. The workspace refreshes its session. |
| Geometry and generation | The production [vehicle worker](../../../../beamng.cad/FramePipeline/full_vehicle_worker.py) checks the selected owner, reads exported geometry and emits the camera. No selection, mate scan, companion operation or CAD refresh is available. | Live selection, associative references, export and refresh still require native verification. A camera edit alone needs no new geometry or frame calibration. |

## Cross-host seat regression

Use the Windows environment from the offline seat check and a fresh output directory under the development run. Build without registering the add-in.

```powershell
if ($env:BEAMNG_CAD_DEV_ROOT) {
    . .\tools\Enter-DevelopmentStorage.ps1 -RunName roadster-hosts
    $run = $env:BEAMNG_CAD_RUN_ROOT
} else {
    $run = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
}
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$bin = Join-Path $run 'addin'
dotnet build beamng.cad/beamng.cad.csproj -c Debug -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:ActionGeneratorPython=$python" "-p:OutputPath=$bin"
if ($LASTEXITCODE) { throw 'Add-in build failed' }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/campaigns/areas/universal/Test-HostCamera.ps1 -AddinDirectory $bin -WorkDirectory "$run/hosts" -Python $python
```

[The harness](Test-HostCamera.ps1) verifies the archive, stages its two relative dependencies and checks the synthetic nose panel's mass acknowledgement. In the working copy alone it makes the unused custom mass explicit at zero to match the add-in serializer and updates that acknowledgement before either host starts. The compiled add-in editor saves project copies through the production configuration service. The standalone adapter saves child captures. Each starts at 400 mm and reopens at 650 mm.

Inspect `hosts/parity.json`. Require identical file names and bytes inside both packages at each height, unchanged definition bytes across children and the same displacement limits as above. Between heights only the seat variable default may change in the main JBeam. All other entries must retain their hashes. ZIP container timestamps are irrelevant. The test runs without SolidWorks or BeamNG and does not qualify native refresh or vehicle dynamics.

## Standalone viewport

Use Windows, the .NET SDK with .NET Framework 4.7.2 targeting support and the same Python environment as the offline seat check. From the repository root, run the following in PowerShell.

```powershell
if ($env:BEAMNG_CAD_DEV_ROOT) {
    . .\tools\Enter-DevelopmentStorage.ps1 -RunName roadster-viewport
    $run = $env:BEAMNG_CAD_RUN_ROOT
} else {
    $run = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
}
$area = 'tools/campaigns/areas/universal'
$bin = Join-Path $run 'workspace'
$work = Join-Path $run 'roadster'
dotnet build "$area/WorkspaceChecks.csproj" -p:XCadRegDll=false -o $bin
if ($LASTEXITCODE) { throw 'Workspace build failed' }
python -B "$area/check_workspace.py" $work "$bin/WorkspaceChecks.exe"
if ($LASTEXITCODE) { throw 'Roadster workspace check failed' }
```

The [STA check](WorkspaceChecks.cs) references the [standalone executable](../../../../beamng.cad/Standalone/Workspace.csproj). It arranges the production viewport off screen, checks the 33 component groups, 62 bodies and 28,224 triangles, then selects the frame and picks the floor at the center. Hiding the floor must remove the hit. Restoring it must highlight the same owner even with duplicate labels. The [runner](check_workspace.py) checks a stale snapshot and missing geometry binding, derives a camera edit and reopens it. It checks the original files and the absence of a destination after cancellation.

For interactive inspection, use a new output directory for each edit.

```powershell
$pin = (Get-Content "$work/result.json" -Raw | ConvertFrom-Json).parent_snapshot
python -B beamng.cad/Standalone/workspace.py "$work/original/capture.json" --snapshot $pin --output "$work/manual" --executable "$bin/VehicleWorkspace.exe"
```

Click a body or select its component in the tree. Checkboxes control visibility. Press **H** with the viewport focused to hide or restore the selected group. Drag or use the arrow keys to orbit, scroll to zoom and press **Home** to fit. Open **Seat camera** to choose an owner and height. Click **Use selected component** to transfer the active selection into the editor. You can still pick another body while editing. **Save copy and close** returns the edit to the launcher, which publishes a child through `derive_capture` and prints the receipt. Closing the window discards the session.

The [frame preview](../../../../beamng.cad/UI/FramePreviewWindow.cs) supplies shared WPF navigation. The [reference skeleton](../../../../beamng.cad/UI/ReferenceSkeleton.cs) links example markers to requests and remains a guide for point selection. The standalone host draws the actual verified mesh inventory with the production STL reader, using assembly metres converted to vehicle coordinates by `X-ZY`. It accepts up to 200,000 triangles and requires geometry for every component. A viewport pick changes display selection only. The saved camera owner comes from the editor. Native selection, associative refresh and physical qualification require separate checks.

### Named points

Turn on **Named points** to see the verified template locations over the vehicle. The list and the viewport refer to the same IDs. Select a row to highlight its owner and show the coordinates in vehicle metres. Click a marker to select it in the list. Markers remain visible through surfaces. When markers overlap, choose the intended ID above the point list. Orbiting, zooming or changing visibility clears a pending choice. A point checkbox hides just that marker. Hiding a component also hides its points.

The [point browser](../../../../beamng.cad/Standalone/PointBrowser.cs) displays the [worker's resolved definition](../../../../beamng.cad/FramePipeline/full_vehicle_worker.py). Suspension IDs come from the selected catalog requests. Shaft ends use the shaft owner and joint name. The worker identifies reviewed fixed mounts by owner and ordered slot within a snapshot. Those slots cannot establish identity across new imports. The overlay never writes a binding or merges locations. If a required location or unique physical owner is missing, inspection of verified bodies remains available with a warning and no markers.

The same check above exercises every Roadster location from the tree and at its projected pixel. It requires a choice at all four hub and outer shaft pairs, samples highlighted pixels, checks visibility and repeats selection after camera changes. Separate re-pinned copies lack a front hub or required halfshaft endpoints, or have an invalid fastener parent. Each must show a warning and no points while retaining all 33 components and 62 bodies.

## Point-entry comparison

Use the same configuration for both runs. First supply every coordinate explicitly. Then supply one suspension side and confirm mirrors, retaining explicit exceptions. Count supplied coordinate rows, manual assignment actions, reviewed proposals, unresolved requests and wrong owners separately. Require fewer supplied rows with identical resolved assignments and geometry, zero unresolved requirements and zero wrong owners. Include fixed mounts and driveline endpoints in the full-vehicle comparison. A smaller suspension list alone cannot establish whole-vehicle parity.

## Roadster inventory

Run this read-only check in Python from the repository root. The counts describe the prepared reference. They are not minimum input requirements for other vehicles.

```python
import hashlib, json, zipfile
from pathlib import Path

path = Path("tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip")
print(hashlib.sha256(path.read_bytes()).hexdigest())
with zipfile.ZipFile(path) as z:
    d = json.loads(z.read("definition.json"))
    print(len(json.loads(z.read("project.json"))["Components"]),
          sum(name.endswith(".stl") for name in z.namelist()))
catalog = json.loads(Path("beamng.cad/FramePipeline/template_catalog.json").read_bytes())
requests = [r["id"] for group in catalog["mvp_template_sets"] for option in group["options"]
            if option["id"] == d["templates"][group["id"]] for r in option.get("joint_requests", [])]
points = {f"{corner}.{key}": p for corner, group in d["hardpoints"].items() for key, p in group.items()}
assert sorted(requests) == sorted(points)
left = {k: p for k, p in points.items() if k.startswith(("FL.", "RL."))}
assert all(points[k[0] + "R" + k[2:]] == [-x, y, z] for k, (x, y, z) in left.items())
mounts = [p for group in d["fixed_mounts"].values() for p in group]
ends = [v[end] for group in ("halfshafts", "shafts") for v in d[group].values() for end in ("inner", "outer")]
rows = list(points.values()) + mounts + ends
print(len(points), len(left), len(mounts), len(ends), len(rows), len(set(map(tuple, rows))))
print(sum(v["outer"] == points[v["corner"] + ".hub"] for v in d["halfshafts"].values()))
```

## Neutral import

Build the [standalone workspace](#standalone-viewport) and use the Roadster Python environment. Export one binary STL per body in a common assembly coordinate system. The [importer](../../../../beamng.cad/Standalone/neutral.py) accepts a single-body occurrence as a top-level STL or a multibody occurrence as a directory of STLs. Use stable names for occurrences and bodies. Names must be unique ignoring case within their scope.

Put a UTF-8 `points.csv` with header `name,x,y,z` alongside the occurrences. Use the same units and coordinate system as the STLs. Distinct names retain coincident locations separately. Choose m, mm, cm or in, the vehicle origin in source units, and right-handed unit directions for vehicle +X, +Y and +Z expressed in source coordinates. The example maps the usual SolidWorks assembly axes. An optional `--axis "Front axle" "FR.hub" "FL.hub"` records a direction from the first named point to the second.

Run the [neutral check](check_neutral.py) to create an example. It compares all vertices and points to the sealed Roadster, opens the controls, tests rotated millimetres, and exercises replacement and rejection. The example uses a fresh destination outside the source folder on a filesystem supporting hard links.

```powershell
python -B "$area/check_neutral.py" "$run/neutral" "$bin/WorkspaceChecks.exe"
if ($LASTEXITCODE) { throw 'Neutral check failed' }
$source = Join-Path $run 'neutral/source-relocated'
$project = Join-Path $run 'inspection.json'
$cli = 'beamng.cad/Standalone/neutral.py'
$receipt = python -B $cli import $source $project --units m --origin 0 0 0 --vehicle-x 1 0 0 --vehicle-y 0 0 -1 --vehicle-z 0 1 0 --axis 'Front axle' FR.hub FL.hub | ConvertFrom-Json
python -B $cli open $project --snapshot $receipt.snapshot --executable "$bin/VehicleWorkspace.exe"
```

The saved project contains the meshes, point list and coordinate choices. A raw marker shows **Unassigned** until an engineering role is reviewed. Choose an ID when markers overlap. The viewer supports up to 200,000 triangles and a 16 MiB serialized scene. The CSV limit is 1 MiB.

To compare another export, keep the coordinate basis and stable names. The receipt lists added, removed and changed bodies and points. A successful reimport writes a new snapshot under the same project identity.

```powershell
$replacement = $source  # Substitute the directory of the new export.
$nextProject = Join-Path $run 'replacement.json'
python -B $cli reimport $project $replacement $nextProject --snapshot $receipt.snapshot
```

## Guided point assignments

Give each nonrepeatable role to a single occurrence, including visual parts in this check. If a replacement CSV introduces an exact-name measurement for a mirrored or reused request, select and confirm the new point. To keep a mirror, omit the conflicting row from the CSV and review the mirror again.

Build the Windows checker as in [Standalone viewport](#standalone-viewport). The [assignment check](check_assignments.py) produces sample setup files, projects and the measured counts in a fresh folder. Use the same Python environment as for the neutral check.

```powershell
$example = Join-Path $run 'assignments'
python -B "$area/check_assignments.py" $example "$bin/WorkspaceChecks.exe"
if ($LASTEXITCODE) { throw 'Assignment check failed' }
$inputProject = Join-Path $example 'reduced.json'
$pin = (Get-FileHash $inputProject).Hash.ToLowerInvariant()
python -B $cli assign $inputProject "$example/reduced-setup.json" "$example/reviewed.json" --snapshot $pin --executable "$bin/VehicleWorkspace.exe"
```

Choose each template category and give every occurrence a group with a catalog role and a physical or visual-only representation. Use `componentOrder` to specify the order of all occurrences if worker numbering matters. Otherwise the worker uses sorted IDs. Each fixed mount needs an ID and two physical owners, parent and child. The worker supplies suspension requests and the tagged shafts supply their ends. The example [setup](check_assignments.py) declares these decisions without storing any coordinates.

Review the proposed sources in the list. Accept exact names or select a request and pick a point by name or in the viewport. The next unresolved request highlights its owner. With `mirrorPlane` set to `vehicle-x=0`, review the matching opposite references before accepting reflection. Supply a separate row for any asymmetric point. For an outer halfshaft end at a hub, review the hub reuse proposal. For another shared position, select the resolved request in the reuse list. Identical coordinates alone never create a binding.

Clearing or replacing a source also clears dependent choices. Save becomes available once every request has a choice. The worker validates the full set before writing a new project. Close without saving to cancel. After reimport, inspect `changes.assignmentReview` and reopen with the same setup to review affected requests. Update the group list if the set of occurrences changed. No mass properties or calibration are granted by this step.

## Reviewed body properties and vehicle intake

A mesh describes shape. Review mass and inertia separately, even for two occurrences using the same mesh. The [property check](check_properties.py) produces an example `properties.json` using the analytic design, and compares the worker's mass, center and central inertia with the sealed capture.

| Property input | Meaning |
| --- | --- |
| `project_snapshot` | SHA-256 of the saved neutral project reviewed for this import |
| `occurrence`, `body`, `mesh_sha256`, `provenance` | The selected body, hash of the original STL bytes and source of the measurements |
| `center_source` | Center of mass in original source coordinates and source length units |
| `central_specific_inertia_source_m2` | Symmetric central inertia tensor divided by mass, in the source axes, in square metres. Include signed off-diagonal entries. |
| `density_kg_m3` | Uniform material density in kilograms per cubic metre |
| `kind` of `solid` | Provide `mass_kg`, `volume_m3` and `area_m2`. Density times volume must agree with mass to one part per million. |
| `kind` of `surface` | Provide `area_m2` and `perimeter_m`. For each occurrence with sheets, declare a `sheet_policy` of `thickness` with `thickness_m`, or explicitly choose `ignore`. |

Use a fresh directory and the Windows Roadster Python environment described above.

```powershell
$props = Join-Path $run 'properties'
$intake = Join-Path $run 'intake'
python -B "$area/check_properties.py" $props
if ($LASTEXITCODE) { throw 'Property check failed' }
python -B "$area/check_intake.py" $props $intake
if ($LASTEXITCODE) { throw 'Worker intake failed' }
python -B "$area/check_frame_reference.py" $props "$run/frame-reference"
if ($LASTEXITCODE) { throw 'Static reference failed' }
```

To repeat the property import with the sample measurements, use the original snapshot. A new project needs its own reviewed property file. A replacement mesh loses its previous measurements, even when the filename stays the same.

```powershell
$cli = 'beamng.cad/Standalone/neutral.py'
$pin = (Get-FileHash "$props/neutral.json").Hash.ToLowerInvariant()
python -B $cli properties "$props/neutral.json" "$props/properties.json" "$run/confirmed.json" --snapshot $pin
```

Use the guided assignment command on a measured project, or attach properties to an assigned one. The [intake example](check_intake.py) supplies `reviewed.json` with both reviews and an `engineering.json` pinned to that revision. The latter declares the configuration and namespace, physical methods, visual parents, shaft housing roles and plunge, steering arrangement and vehicle parameters. The current adapter supports a frame-fixed rack and fixed mounts whose parent is the frame. It uses the production reviewed-template reader and its mount planner.

```powershell
$pin = (Get-FileHash "$intake/reviewed.json").Hash.ToLowerInvariant()
python -B $cli check-intake "$intake/reviewed.json" "$intake/engineering.json" --snapshot $pin
```

Review at least three separated, non-collinear frame mounts for each fixed physical component, including the rack and engine. Keep moving shafts and suspension parts out of the fixed mount list. The supported shafts need at least 1 mm between endpoints and positive plunge below half that span. Intermediate carriers and separate brake mounting contracts are outside this adapter. Use a rigid parent for positive visual mass. An endpoint-only approximation cannot carry the additional inertia tensor.

The [static reference check](check_frame_reference.py) uses the benchmark's synthetic material, the recorded load cases and the original frame node positions. It extracts member sections from the new neutral geometry. The relative limit of one part per million allows exporter and solver rounding for the same discretization. This comparison measures compliance and first-yield force. It cannot establish in-game failure behavior.

## Calibrated neutral generation

Use the assigned project from [Guided point assignments](#guided-point-assignments) and the [body review](#reviewed-body-properties-and-vehicle-intake). The [generator](../../../../beamng.cad/Standalone/neutral_generation.py) prepares the production tube-frame reference, graph and mount fixtures. This operation also needs Blender and a CGAL Python executable. Inspecting files, editing a saved camera and comparing the sealed package need neither.

### Review a vehicle

Include a `material` object in each measured body record before attaching properties. Specify a name, provenance, `model` of `linear_isotropic`, density in `density_kg_m3`, elastic and shear moduli in `young_pa` and `shear_pa`, `poisson`, `yield_pa` and `ultimate_pa`. Density must match the reviewed body. The [material adapter](../../../../beamng.cad/Standalone/neutral_materials.py) records the body, configuration and source hashes as reviewed neutral inputs. The add-in's native material editor still requires a SolidWorks assignment.

Supply engineering settings for the reviewed project, including `project_snapshot`, the vehicle identity and the `hull`, `profile` and `vehicle_info` records shown in [the example](produce_roadster.py). The importer uses your declared source axes and origin. The worker maps normalized assembly coordinates `(x, y, z)` to vehicle coordinates `(x, -z, y)`. Set `$project`, `$settings`, `$blender` and `$cgal` to the respective file paths. Use a new output folder for each stage.

```powershell
$generator = 'beamng.cad/Standalone/neutral_generation.py'
$pin = (Get-FileHash $project).Hash.ToLowerInvariant()
$stage = Join-Path $run 'staged'
python -B $generator prepare $project $stage --snapshot $pin --settings $settings --blender $blender --cgal $cgal
if ($LASTEXITCODE) { throw 'Preparation failed' }
```

Keep the returned preparation hash. Review `generation/review.json` against the intended graph, support and load nodes, directions and cut. If any are unsuitable, stop and correct the inputs. After review set `$approval` to the SHA-256 of the file you reviewed and `$preparation` to the preparation hash. Leave the staged files in place. They include absolute references used by the production worker.

```powershell
python -B $generator generate $project "$run/output" --snapshot $pin --prepared $stage --preparation $preparation --approve-review $approval --cgal $cgal
if ($LASTEXITCODE) { throw 'Calibration or generation failed' }
Get-Content "$run/output/result.json"
```

Inspect `output/generation/study/calibration-study.json` for individual responses. `output/calibrated.json` points to the completed frame. The vehicle receipt in `output/vehicle/static_frame_build.json` identifies the package. The offline fit checks numerical limits. Optimizer termination, local reference agreement and in-game qualification have separate results. A changed mass, material or resolved pickup needs a fresh preparation. For order-only reimports use the new project hash with the original preparation and review.

### Reproduce the comparison

Use Windows x64 with the [benchmark environment](../../../benchmarks/README.md#verify-a-fresh-checkout), one Haswell OpenBLAS thread, Python hash seed zero and Blender 4.3.2. Set `$blender` and `$cgal` as above. Use `$area`, `$run` and `$example` from the assignment check. The test's approval applies only to the exact reviewed synthetic graph and fixtures. It stops if their hash changes.

```powershell
$build = Join-Path $run 'neutral-build'
python -B "$area/produce_roadster.py" "$example/reduced-assigned.json" $build --blender $blender --cgal $cgal
if ($LASTEXITCODE) { throw 'Check the generation log and fixture review' }
python -B "$area/check_generation.py" "$build/measured.json" "$build/staged" "$run/guards"
if ($LASTEXITCODE) { throw 'Calibration invalidation failed' }
$benchmark = 'tools/benchmarks/vehicle_benchmark.py'
python -B $benchmark export "$run/control-input"
if ($LASTEXITCODE) { throw 'Analytic export failed' }
python -B $benchmark calibrate "$run/control-input" "$run/control-frame" --blender $blender --cgal $cgal
if ($LASTEXITCODE) { throw 'Analytic calibration failed' }
$control = "$run/control-frame/project.json"
python -B beamng.cad/FramePipeline/component_worker.py vehicle --project $control --source-project $control --output "$run/control" --cgal $cgal
if ($LASTEXITCODE) { throw 'Control generation failed' }
python -B "$area/compare_vehicle.py" "$build/result/vehicle" "$run/control" "$run/fresh.json"
```

The analytic control exports directly from the public recipe without the neutral importer. The [comparison](compare_vehicle.py) reports both physical hashes and requires identical payload names and file bytes. For physical snapshots it ignores only declaration provenance and template category ordering. Discrete fields and template coordinates must match exactly. For other floating-point arithmetic it allows the larger of `1e-15` in field units and `1e-12` times the reference magnitude to cover numerical roundoff. This tolerance cannot excuse a changed package entry. ZIP timestamps are outside the comparison.

Repeat the comparison with a separately rebuilt [historical benchmark](../../../benchmarks/README.md) vehicle directory containing `static_frame_build.json`, using a fresh report path. Keep its producer check and result distinct. A difference in even one support beam fails the historical comparison.

### Compare the packaged workers

Build the add-in in an isolated directory with registration disabled. Use the benchmark interpreter for build-time actions.

```powershell
$addin = Join-Path $run 'addin'
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$addin" "-p:ActionGeneratorPython=$python"
if ($LASTEXITCODE) { throw 'Add-in build failed' }
```

The [bundle check](check_bundle.py) compares seven source hashes, removes inherited Python module paths for subprocesses and replays the reviewed preparation with the deployed calibration, customization and vehicle workers. It requires identical physical hashes before normalization and identical package contents. It does not open SolidWorks or edit CAD assignments.

```powershell
python -B "$area/check_bundle.py" $build $addin "$run/bundle" $cgal
if ($LASTEXITCODE) { throw 'Packaged worker comparison failed' }
```

Run the [cross-host seat regression](#cross-host-seat-regression) on this new calibration. Supply the project explicitly so that the test starts from the imported Roadster. Inspect `neutral-hosts/parity.json` against the same displacement and package limits as the prepared example.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$area/Test-HostCamera.ps1" -AddinDirectory $addin -WorkDirectory "$run/neutral-hosts" -Project "$build/result/calibrated.json" -Python $python -Cgal $cgal
if ($LASTEXITCODE) { throw 'Cross-host comparison failed' }
```

To isolate a historical graph discrepancy, compare each raw frame with the sealed graph. Run this separately from package comparison. A nonzero exit and a completed report identify differing node positions, beam endpoints or ordered torsion constraints. Reversing an axis leaves the theoretical lever length unchanged. The report includes the two computed minimum lever lengths and their local floating-point spacing.

For a reversed axis with identical points, the report also shows how the two scores change if each three-coordinate squared norm uses a fused multiply-add per coordinate. The diagnostic evaluates each product plus the running sum as an exact fraction before rounding to binary64. The cross products and candidate endpoints stay fixed. This sensitivity check cannot identify the historical processor or relax the topology comparison.

```powershell
python -B "$area/compare_bracing.py" "$build/staged/generation/source/mochi_raw.jbeam" "$run/neutral-graph.json"
python -B "$area/compare_bracing.py" "$run/control-frame/generation/source/mochi_raw.jbeam" "$run/control-graph.json"
```

The Windows CI [material check](check_materials.py) exercises body coverage, missing properties, invalid names, provenance, inconsistent density, invalid stiffness and tensile strength before mesh preparation. Keep the full generation, bundle and historical graph checks in a development environment with Blender and CGAL.
