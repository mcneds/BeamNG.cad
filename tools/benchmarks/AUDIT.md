# Benchmark input audit

## Reused implementation

| Existing input or tool | Disposition | Reason |
| --- | --- | --- |
| `FramePipeline/synthetic_vehicle.py`, recipe version 4, primary variant | Reuse its saved procedural recipe | Original primitive geometry, component roles, hardpoints and template declarations; the source explicitly excludes Mochi measurements and artifacts. |
| `tools/prepare-synthetic-mvp.py` | Reuse the preparation sequence, not its workstation paths | It expects a prior native capture and hardcodes Blender and Python locations. The benchmark supplies analytic captured properties at the existing boundary. |
| `tools/prepare-synthetic-balance.py`, synthetic mount, clearance and revision tools | Retain as related diagnostics | They address different fixture revisions or previously generated packages; none is a complete portable vehicle dataset. |
| `tests/fixtures/capture-v1` in the automation history | Keep as a contract regression | Its three-file panel example checks inventory and relocation, not full vehicle generation. |
| `tests/fixtures/native-joints` and synthetic mechanism tests | Retain as focused mechanism coverage | They do not include a complete calibrated frame, driveline and vehicle package. |
| `FramePipeline/vehicle_capture.py` and `capture_manifest.py` | Consume unchanged | They own publication, byte verification, portable binding and headless vehicle builds. |
| `FramePipeline/prepare_frame.py` and `calibration_worker.py` | Run unchanged | Frame preparation and numerical calibration must produce a real accepted receipt. |
| Existing Mochi frame, material and vehicle archives | Exclude from the synthetic benchmark | Their source geometry, configurations and asset rights are separate. A public file is not a license grant for a new benchmark. |

The audit included the supplied repository bundle, its working-tree snapshot,
the automation and architecture branches, campaign sources, historical agent
sessions and the Mochi engineering notes. The public benchmark contains none
of those private sessions or team records.

## Two benchmark routes

**Analytic Roadster v1** is an independent mathematical fixture. Its primitive
dimensions and assigned properties define the reference. Primitive bodies are
additive, including intersecting bodies at joints; their overlaps are not
subtracted as a Boolean union. All components use the stated synthetic material
assignment. The engine block, tires and dampers therefore have fixture
properties, not validated characteristics of production hardware.

The **private Mochi evidence candidate** keeps dated physical configurations,
primary source extracts, secondary reference notes and simulation records
separate. It is not an alternate vehicle capture format. A physical comparison
needs a matching approved capture, package and recording identity. Missing
geometry or measurements remain missing in that candidate.

## Publication boundary

| Material | Distribution disposition |
| --- | --- |
| Original benchmark tool and tests | Project software license. |
| Analytic Roadster recipe, geometry, calibration inputs and numerical baseline | Separate GPL-3.0-or-later asset grant in the fixture's `LICENSE.txt`. |
| Project Lua copied into a generated vehicle | Preserve the software license and host-linking exception. |
| External Blender, CGAL, NumPy and SciPy installations | Not bundled; retain their own licenses. |
| Original team SolidWorks files | Excluded. |
| Private team documents, chats, raw recordings and unapproved derived geometry | Excluded; retain privately until the rights holder approves a defined release. |
| Existing handbook images | Reuse only their existing published scope and provenance. No additional team media are introduced here. |

## Infrastructure handoff

The benchmark must retain capture version 1 and use the owning publisher and
builder. Record contract gaps beside a failing or limited operation; do not
add a second vehicle interchange schema in the fixture tooling.

The capture implementation recovered through
[#79](https://github.com/mcneds/BeamNG.cad/pull/79) and the portable workflow in
[#86](https://github.com/mcneds/BeamNG.cad/pull/86) own the shared input contract.
The maintained workflow check calls their inspection, validation, relocation,
derivation and build commands. Its staged copy uses the project-map owner's
registered runtime inventory. Source-location, archive-identity and
producer-provenance observations remain in [contract-gaps.json](contract-gaps.json).

The original receipt and all fixture files retain their exact reviewed bytes.
[current-baseline.json](current-baseline.json) records the integrated generator's
sole one-ULP source-mass summation difference, with its source commit and both
physics seals. The current gate requires that exact difference and unchanged
package entries; the historical command still checks the original seal.
Source and staged-worker checks remain offline Python evidence, separate from
compiled add-in execution, native capture and physical qualification.

The asset audit supports [#51](https://github.com/mcneds/BeamNG.cad/issues/51).
Physical dataset qualification remains tracked in
[#52](https://github.com/mcneds/BeamNG.cad/issues/52), and the offline steering
evidence supports [#64](https://github.com/mcneds/BeamNG.cad/issues/64).
