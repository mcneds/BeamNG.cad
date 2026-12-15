# Develop from a portable vehicle capture

Inspect, validate, relocate and derive vehicle inputs through the existing `vehicle_capture.py` CLI. Build those inputs with the same `full_vehicle_worker.build` implementation used by the add-in. SolidWorks and BeamNG can remain closed throughout this workflow.

## Start with a complete capture

A capture is a directory containing `capture.json` and the files it inventories. The existing `beamng.cad.capture` version 1 format remains supported. Its snapshot ID is SHA-256 over the exact manifest bytes; each inventoried file has its own SHA-256. Preserve both the manifest and its files when moving it.

The small [capture-v1 fixture](../../tests/fixtures/capture-v1/) exercises the shared C#/Python inventory contract. A build also needs the saved project, component geometry, resolved engineering inputs, calibrated frame package and referenced sidecars. An inventory-only fixture is not a complete vehicle.

Use the snapshot supplied by the capture publisher or benchmark release. Computing a new hash after editing an input does not preserve the old verification. Make supported engineering changes through `derive` and keep the returned child snapshot.

Run the commands below from the repository root. Replace uppercase arguments with actual paths, pins and IDs. Discover the shipped operations and their required hosts with:

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py describe
```

Publishing from an existing saved project remains available when its resolved exports and frame build are present:

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py capture PROJECT --configuration CONFIGURATION --output NEW_CAPTURE
```

This publication step reads the saved project's existing files. Missing exports, changed CAD geometry or unresolved native references require the owning capture operation before publication. A downloaded complete capture starts at inspection below.

## Inspect and validate

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py inspect CAPTURE/capture.json --snapshot SNAPSHOT
python -B beamng.cad/FramePipeline/vehicle_capture.py validate CAPTURE/capture.json --snapshot SNAPSHOT
```

Inspection identifies the project, assembly configuration, component and body inventory, engineering inputs and recorded provenance. Its report distinguishes verified inventory/structure from engineering, native capture and runtime checks that have not run. Validation checks the pinned bytes and relationships, then uses the production worker's input checks without generating a package. Read the returned blocker before selecting a build.

The same CLI exposes specific attributes and exact captured meshes through the existing query owner:

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py inspect CAPTURE/capture.json --snapshot SNAPSHOT --attribute joints
python -B beamng.cad/FramePipeline/vehicle_capture.py inspect CAPTURE/capture.json --snapshot SNAPSHOT --attribute driveline
python -B beamng.cad/FramePipeline/vehicle_capture.py inspect CAPTURE/capture.json --snapshot SNAPSHOT --component COMPONENT_ID --body BODY_ID --output NEW_SELECTION
```

Body queries select the captured body ID within its owning component. They do not search native CAD or infer engineering ownership from a visible mesh. Attribute queries also cover templates, component types and attachments; use `--help` for the supported selectors.

## Relocate without the workstation

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py relocate CAPTURE/capture.json --snapshot SNAPSHOT --output MOVED_CAPTURE
python -B beamng.cad/FramePipeline/vehicle_capture.py validate MOVED_CAPTURE/capture.json --snapshot SNAPSHOT
```

Relocation copies only inventoried files into a fresh directory, verifies the copied bytes and publishes the completed directory. The snapshot stays the same. Unlisted neighboring files cannot silently become generation inputs.

Historical source paths and CAD references may remain inside the saved records. During generation, `vehicleBindings` resolves geometry and external sidecars to the staged capture. These paths preserve provenance; the original workstation is unnecessary once all required inputs are captured. A missing binding is an error, rather than a request to search the old machine.

Use a new destination for every relocation, derived capture and build. An occupied destination is rejected so prior inputs and results remain available for comparison.

## Build through the production worker

Use the repository's calibration Python environment. Generation needs its numerical and image dependencies, plus the CGAL Python worker for component representations that require wrapping. Set `PYTHONHASHSEED=0` and `OPENBLAS_NUM_THREADS=1` before starting Python when comparing repeated builds, and use matching dependency and CGAL versions.

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py build MOVED_CAPTURE/capture.json --snapshot SNAPSHOT --output NEW_BUILD --cgal CGAL_PYTHON
```

The build privately stages the pinned inventory, resolves its bindings and invokes `full_vehicle_worker.build`. It publishes the completed package and `capture-build.json`, which records the input snapshot, package and physics hashes, and producer environment. It preserves the authored project snapshot alongside the output.

The existing direct final-drive variant request remains supported:

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py build MOVED_CAPTURE/capture.json --snapshot SNAPSHOT --device REDUCTION_ID --ratio 8 --output RATIO_BUILD --cgal CGAL_PYTHON
```

The reduction ID must identify a supported authored reduction or the reviewed template's reduction. The normal driveline compiler computes the package; the receipt records the requested ratio and the compiled signed effective ratio. A source-capture snapshot identifies inputs, a package revision identifies generated content, and a ZIP hash identifies the exact archive.

Generation success does not establish that the package drives correctly. Runtime recordings and physical comparisons use their separate verification procedures.

## Make a reproducible engineering edit

`derive` creates another captured input set. It preserves the parent, applies an explicit edit request and validates the child before publishing it. The [edit schema](../../beamng.cad/FramePipeline/capture_edits.schema.json) defines `beamng.cad.capture-edits`, integer `version: 1`, the `parentSnapshot`, `projectId`, `configuration` and a `changes` list. The parent manifest, original project/definition bytes and edit request are inventoried with the child so the edit can be replayed after relocation.

```sh
python -B beamng.cad/FramePipeline/vehicle_capture.py derive CAPTURE/capture.json --snapshot SNAPSHOT --edits EDIT_REQUEST.json --edits-sha256 REQUEST_SHA256 --output CHILD_CAPTURE
python -B beamng.cad/FramePipeline/vehicle_capture.py validate CHILD_CAPTURE/capture.json --snapshot CHILD_SNAPSHOT
python -B beamng.cad/FramePipeline/vehicle_capture.py build CHILD_CAPTURE/capture.json --snapshot CHILD_SNAPSHOT --output CHILD_BUILD --cgal CGAL_PYTHON
```

For example, this request changes a reduction ratio and a non-frame component's mass. Replace the identity placeholders with values from inspection and use the exact source configuration:

```json
{
  "format": "beamng.cad.capture-edits",
  "version": 1,
  "parentSnapshot": "PARENT_SNAPSHOT",
  "projectId": "PROJECT_ID",
  "configuration": "Default",
  "changes": [
    {"parameter": "finalDriveRatio", "deviceId": "REDUCTION_ID", "value": 8},
    {"parameter": "component.mass", "componentId": "COMPONENT_ID", "policy": "custom", "massKg": 2.5},
    {"parameter": "calibration.clear"}
  ]
}
```

`--edits-sha256` is optional; supply it when the caller has already reviewed and pinned the request bytes. The child retains the edit-request digest either way. Its optional `development` metadata names `beamng.cad.capture-derivation` version 1 and records `parentSnapshot`, `parentManifest`, `parentFiles`, `edits` and `editsSha256`. `parentFiles` maps `project.json` and any `definition.json` to their originals under `history/PARENT_SNAPSHOT/`. These fields extend the existing capture envelope; original version 1 captures remain readable.

Verification replays the declared edits through every ancestor and compares each resulting project and definition. Histories must be acyclic and contain at most 128 derivative generations. Attribute and body inspection apply the same lineage checks before returning selected data. Undeclared semantic changes are rejected even if the child file hashes have been updated. The parent artifact inventory and geometry/external bindings remain fixed.

| Edit | Supported values and owner |
| --- | --- |
| `finalDriveRatio` | `deviceId` and a positive finite `value`; uses `capture_variant.override_ratio` and the production driveline compiler. |
| `component.mass` | A physical non-frame `componentId`, `policy: "cad"` or `"custom"`, and positive finite `massKg` for custom mass only. Existing bodies and geometry remain assigned to the same component. |
| `component.surface` | A physical non-frame `componentId` with captured surface bodies, `mode: "thickness"` or `"ignore"`, and positive finite `thicknessM` for thickness mode only. The component worker owns the resulting mass calculation. |
| `seatCamera` | Set `componentId` to a saved component ID and `heightM` to a height from 0 to 3 metres above the centre of its exported bounds. To switch off, pass a null component ID and omit the height. Camera edits alone preserve vehicle calibration. The worker checks geometry when building. |
| `calibration.clear` | No additional fields. Explicitly remove the selected vehicle calibration from the child without creating replacement calibration evidence. |

Unknown fields, parameters and duplicate edits of the same target parameter are rejected. An edit request cannot change frame mass or frame sheet settings, replace bodies, change their owners, move hardpoints, change mate topology or resolve native references. Those changes require the owning capture or frame-calibration operation. When a physical edit affects a capture with selected vehicle calibration, include `calibration.clear` in the same request; a new approved matching calibration record is a separate operation. Existing frame and calibration compatibility checks remain enabled.

These operations edit captured inputs. They do not write changes back to a live SolidWorks document or the original saved native project.

## Representation coverage

| Engineering input | Captured representation | Remaining boundary |
| --- | --- | --- |
| Geometry | Per-group `geometry.json`, body IDs and inventoried meshes; units and assembly coordinate convention travel with the index. | The capture does not contain editable B-rep, feature history or a native CAD solver. New geometry needs a compatible adapter. |
| Assembly relationships | Component groups, body-to-component assignments, occurrence references and geometry already placed in assembly coordinates. | Native hierarchy and assembly constraints are not reconstructed from display meshes. Persistent references are historical outside their CAD adapter. |
| Joints | The saved joint workspace, authored joint/member records and resolved inputs used by the current joint compiler; reviewed template definitions remain supported. | Unresolved selections and changes to native mate topology need recapture. Presence of a record does not prove that the mechanism is physically correct. |
| Hardpoints and attachments | Saved owner-bound anchors, connections, resolved positions, frame mounts and supported weld/fastener records. | A missing or foreign owner is rejected. Moving a mount can invalidate the calibrated frame; visible geometry cannot supply a missing mount implicitly. |
| Materials and physical properties | Material snapshots, captured body mass and density, available native moments, sheet-property provenance and component mass/representation settings. | Native moments and density are only as complete as the source export. Provisional sheet properties remain identified as provisional. |
| Appearances | Separate physical/appearance assignments, visible meshes, finish metadata, textures, alignment and coilover appearance/fit inputs. | Appearance geometry does not establish physical ownership or mass. Captured texture content can have separate distribution rights. |
| Calibration | The completed calibrated frame, its receipt and input/evidence hashes; an optional selected vehicle-calibration file and digest. | This workflow reuses a compatible calibrated frame. It does not rerun native calibration or manufacture new qualification evidence. |
| Configuration | Project identity, one source configuration, engineering selections, reviewed template or authored driveline, and supported derived parameter changes. | Another assembly configuration is another capture. Native seat, brake and strap edits use their existing saved-project and CAD authoring operations; capture derivation supports only the parameters listed above. |
| Artifact provenance | Exact manifest/file hashes, portable bindings, source metadata, parent/edit lineage and generated build receipts. | Hashes establish content identity, not redistribution permission or experimental validity. Historical host paths can still identify private source data. |

The [capture reader](../../beamng.cad/FramePipeline/capture_manifest.py), [managed reader](../../beamng.cad/Preparation/CaptureManifest.cs), [structural validator](../../beamng.cad/FramePipeline/capture_validation.py), [query owner](../../beamng.cad/FramePipeline/capture_query.py), [vehicle publisher/builder](../../beamng.cad/FramePipeline/vehicle_capture.py) and [variant/derivation owner](../../beamng.cad/FramePipeline/capture_variant.py) enforce these boundaries. Additional CAD adapters should publish the same contract and satisfy its refusal cases.

## Verification records

### Offline verification on December 7, 2026

The [portable development receipt](evidence/portable-development.json) records the focused refusal tests and five production builds from the complete [synthetic vehicle fixture](../../tests/portable_vehicle_fixture.py). That fixture contains 31 components and 76 captured artifacts; its baseline output has 219 nodes and 40 packaged assets. Its calibration artifact is a package-integrity fixture, with no native or physical qualification.

The generation test records unavailable original Windows paths, relocates the capture, deletes the original input directory and guards against reads from it. The relocated 8:1 build matches the control's asset hashes, physics hash and variant revision. The same moved capture produces distinct 7:1 and 9:1 variants. Repeating the same edit request produces the same derived snapshot, which also builds through the production worker. Raw ZIP byte determinism is not part of this comparison.

Reproduce the focused checks with the calibration Python environment:

```sh
python -m unittest discover -s tests -p 'test_capture_validation.py'
python -m unittest discover -s tests -p 'test_capture_edits.py'
python -m unittest discover -s tests -p 'test_rigid_bracing.py'
python -m unittest discover -s tests -p 'test_portable_generation.py'
```

The refusal cases cover missing artifacts, unsupported versions, wrong pins, modified bytes, foreign project/component ownership, incompatible frame inputs and undeclared edits after rehashing. Refused requests preserve their inputs and publish no accepted child capture or package. No SolidWorks, BeamNG or .NET verification was executed for these results.

### Offline recovery on December 8, 2026

The [recovery receipt](evidence/portable-recovery.json) records the current-main reconciliation of the reviewed portable implementation. It separates the focused regressions, six-build production regression and explicit CLI derivation from the original December 7 results. The capture-v1 envelope and C# reader remain unchanged. The compiled add-in, native CAD and runtime checks still require their own current-head evidence.

Run `python -B -m unittest discover -s tests -p test_portable_generation.py` from a fresh checkout for the maintained source/staged comparison. The normal hosted Python suite runs this check too. It verifies the registered sidecar inventory, removes `PYTHONPATH`, blocks original and repository reads in the staged worker, and compares its package assets, physics hash and revision with the relocated source build.

### Historical capture and runtime evidence

The [API checkpoint](checkpoint.json) pins the original evidence by SHA-256. Preserve those files and their measurement dates.

| Existing evidence | Recorded result |
| --- | --- |
| [Portable contract](evidence/portable-contract.json), December 1, 2026 | The C# and Python readers accepted relocation and rejected changed, missing, unsupported and incorrectly pinned inputs using `capture-v1`. |
| [Complete vehicle inputs](evidence/vehicle-inputs.json), December 1, 2026 | A saved 68-component calibrated vehicle rebuilt from 1,248 moved files. All 77 vehicle asset hashes matched the control; original-input access was blocked in the generator and its 21 geometry workers. |
| [Native capture](evidence/native-capture.json) | Historical SolidWorks publisher/context verification. |
| [Recorded sweep](evidence/recorded-sweep.json), December 2, 2026 | Three revision-linked recordings completed. The driving scores failed lateral drift and heading. |

The historical relocated-vehicle snapshot is `e3a486817bcf509f662ae1c77e7843f9ffae5b57a55c8d90f82450f7b769e1e9`. Its evidence file remains pinned in the checkpoint as `76c4c5bd99ea554bb04a3a975e9e21cf1ebab605201ee17b4af07b1639e5fbaa`.

The existing [relocation checker](check_relocation.py) installs an access guard in the generator and its child geometry workers. It requires the complete saved capture and the original source-project locator; the archived native vehicle itself is not included in the small contract fixture.

## Integration and benchmark handoff

The reviewed implementation from [PR #86](https://github.com/mcneds/BeamNG.cad/pull/86) landed at `62ca3a1ef77242a99691ec4eebb78124502c1fe2`. Its historical head `df4468da9958cf20a7beff20e89304fcbf802255` was originally stacked on API recovery `17b964561e88daaeb862c493f03d0091c8228993`; [PR #97](https://github.com/mcneds/BeamNG.cad/pull/97) landed that prerequisite. The recovery receipt preserves the original review corrections for ancestor replay and selected inspection. Subsequent integration changes require successful current-head CI and a fresh independent review. Changes to accepted vehicle inputs remain with the [engineering contract owner](https://github.com/mcneds/BeamNG.cad/issues/58); native session and runtime identity ownership remain unchanged.

The [#51 benchmark owner](https://github.com/mcneds/BeamNG.cad/issues/51) selects the vehicle, approves exported geometry and physical evidence for redistribution, and publishes the dataset. This infrastructure defines the capture contract and reproduction commands. A benchmark release should supply the complete manifest inventory, snapshot, supported configuration, build environment, baseline package/physics identities, reference evidence and asset terms. Native team assemblies remain excluded. Review historical CAD references and workstation paths before distribution; any approved transformation creates a new snapshot.

The [#26 adapter work](https://github.com/mcneds/BeamNG.cad/issues/26) can reuse the same versioned inventory and generation workers. New adapters must provide the engineering facts they own, including units, coordinates, body ownership and resolved joints, rather than relabelling a display mesh as a complete vehicle capture.
