# Reproduce a portable vehicle benchmark

**Analytic Roadster v1** is a complete synthetic vehicle capture for offline
generation. It uses the existing capture contract, calibrated frame and normal
whole-vehicle worker. It needs no SolidWorks, BeamNG, private CAD or team data.

The [fixture directory](../../tests/fixtures/benchmarks/analytic-roadster-v1/)
contains the procedural recipe, analytic expectations, portable capture,
generated baseline and numerical receipt. The [input audit](AUDIT.md) records
which existing assets were reused and their distribution terms.

## Reproduce the straight-line driving studies

Use `--wheel-setup` to keep the original Roadster CAD, frame calibration and
support masses. The new capture changes only two reviewed template parameters.
`tire_pressure_psi` is 24 on all four pressure wheels. The alignment solver
uses `front_alignment_toe_in_deg` of 0.50 per side to set symmetric tie-rod
lengths at the design height. It never commands steering. The exported
`exports/definition.json` is the reviewed definition for this specific
synthetic project. These are simulation inputs for this fixture only.

Without that flag, [prepare_balanced_roadster.py](prepare_balanced_roadster.py)
creates a separate engine housing study. The v1 engine sits on
the centerline while the CVT and its shaft sit to one side. The study offsets
the housing by the negative lateral first moment of the assembly divided by
engine mass. The 320 mm wide housing keeps its volume and contains the three
original mounting points. Its inertia changes. The tool checks the analytical
mass, lateral center and frame mounting plan before publishing a new local
capture. The loaded node floor is 1.5 kg and the wheel support floor is 2 kg.
These are numerical support settings, separate from the CAD mass. The
simulated center of mass can still differ from the analytic center.

Use the benchmark environment below and a fresh output directory. On a
configured Windows workstation, run these commands together from the root.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName roadster-study
$run = $env:BEAMNG_CAD_RUN_ROOT
python -B tools/benchmarks/prepare_balanced_roadster.py "$run/design" --wheel-setup
if ($LASTEXITCODE) { throw "Design preparation failed" }
$capture = "$run/design/capture/capture.json"
$snapshot = (Get-FileHash $capture -Algorithm SHA256).Hash.ToLowerInvariant()
python -B beamng.cad/FramePipeline/vehicle_capture.py build $capture --snapshot $snapshot --device rearReduction --ratio 8 --output "$run/vehicle"
```

Keep the capture and its machine-specific paths local. Use the revision from
`vehicle/capture-build.json` for separate settle, acceleration and braking
recordings in owned Drive profiles. Compare against the unchanged v1 vehicle
on the same runtime with the same 0.50 m acceleration drift limit. Record
the result against the exact setup driven. Both studies retain the original
benchmark and golden hashes. Passing with one setup cannot qualify the
unchanged v1 settings, another vehicle or a real assembly.

## Verify a fresh checkout

Use CPython 3.12.16 and the versions in [requirements.txt](requirements.txt).
The saved capture route does not need Blender. Regenerating its frame
calibration does.

From a fresh checkout of the revision under review:

```bash
python -m venv .venv-benchmark
source .venv-benchmark/bin/activate
python -m pip install -r tools/requirements-project-map.txt -r tools/benchmarks/requirements.txt
python -B tools/benchmarks/check_vehicle_workflow.py ../beamng-benchmark-runs/current-001
```

In Windows PowerShell, activate `.venv-benchmark/Scripts/Activate.ps1` instead.
Choose a fresh output directory outside the checkout for each run; the staged
worker's source-read guard also rejects output nested under the checkout.
No local CAD files, native applications, Blender or CGAL installation are needed
for this fixture.

The maintained check runs the analytic and refusal tests with **zero skips**,
then performs eight complete production builds. It inspects and validates the
capture through `vehicle_capture.py`, relocates it, removes its original input
directories, builds three distinct ratios, repeats a variant through the
registered add-in Python sidecars and compiles a reproducible derived capture.
Foreign owners, foreign projects, wrong pins, invalid ratios, foreign edit
contexts and undeclared edits must be rejected without publishing an output.
The staged-worker guard also denies access to the source checkout.

An explicit `--device rearReduction --ratio 8` request creates a revision-marked
variant even though the baseline already compiles an 8:1 reduction. The recorded
override and revision observer change its build identity; the compiled ratio
stays the same. The check requires matching physics and package entry bytes
among ordinary source, relocated and staged baselines. Repeated explicit 8:1
variants must match their revision, physics, package entries and raw ZIP bytes.

`result.json` records every required check, exact identities and the remaining
qualification limits. Per-operation receipts and logs are retained beside it.
Full verification requires both the Linux and Windows vehicle benchmark jobs.
Use CPython 3.12.16 with the pinned packages. Windows CI uses the managed
x64 interpreter installed by uv 0.13.15 and selects the Haswell kernel on
AVX2-capable runners for this benchmark only. Production dispatch is unchanged.
To reproduce that environment in PowerShell from the repository root:

```powershell
uv venv --managed-python --python 3.12.16 .venv-benchmark
uv pip install --python .venv-benchmark/Scripts/python.exe -r tools/requirements-project-map.txt -r tools/benchmarks/requirements.txt
$env:OPENBLAS_CORETYPE = 'Haswell'
.venv-benchmark/Scripts/python.exe -B tools/benchmarks/check_vehicle_workflow.py ../beamng-benchmark-runs/windows-001
```

Before generation, the check matches the interpreter, platform, dependencies,
native library hashes and BLAS dispatch in `receipts/producer.json` against
[reviewed references](producer-references.json). Unknown or ambiguous
environments fail. The check never chooses a reference by inspecting output.

Linux SkylakeX retains the [original integration reference](current-baseline.json)
and all 41 historical package hashes. Linux Haswell and both Windows Haswell environments retain
40 of those hashes and each pins its own exact main JBeam, payload hash,
generated and support masses, and full physics digest. Each also pins a second
digest computed with only the source-mass sum restored to its historical
value. This second digest is specific to that producer. Only the original
SkylakeX comparison reproduces the historical physics seal. No numeric
tolerance or output rounding is used. The original capture, calibration and
golden receipt are unchanged. These checks establish repeatability within
each recorded environment and do not qualify physical behavior.

## Numerical producer and mismatch evidence

The [recorded Ubuntu 24.04 run](https://github.com/mcneds/BeamNG.cad/actions/runs/47962123468/job/147126972488)
passed the complete workflow with the unchanged exact seals. An earlier
[`ubuntu-latest` run](https://github.com/mcneds/BeamNG.cad/actions/runs/47960341073/job/147120846659)
on Ubuntu 26.04.1 used the same Python patch and numerical package versions,
but changed spring and damping floats in the main JBeam. Its source and
relocated builds matched each other while failing the historical package and
current physics seals. NumPy/SciPy native binaries and BLAS dispatch also
matched; the specific platform or CPU arithmetic cause remains unresolved.

A later [Ubuntu 24.04 EPYC 7763 / Haswell-dispatch run](https://github.com/mcneds/BeamNG.cad/pull/102#issuecomment-7504114949)
also failed the unchanged seals. One of 41 package entries differed, including
12 discrete entries among 4,110 changed JBeam values. A near-tied engine
reaction-node score selected a different node, moving the existing numerical
support-mass floor. At that point the earliest arithmetic cause and complete
downstream explanation remained unresolved.
The [unchanged-head Xeon 6975P-C / SkylakeX retry](https://github.com/mcneds/BeamNG.cad/pull/102#issuecomment-7504359633)
passed all eight builds and exact seals. CPU features, dispatch and kernel
changed together, while recorded interpreter/compiler/library versions and
native-library hashes matched. Both attempts remain evidence; the retry does
not establish hardware-independent determinism.

The December 11, 2026 controlled reproduction isolates BLAS dispatch as a sufficient
cause on one Intel Xeon Platinum 8573C host, using CPython 3.12.16 and the recorded
packages. Identical engine mass-fit inputs first diverge in the SVD inside
`frame_harness.mass_balance.balance`. The subsequent fitted masses reproduce
the historical SkylakeX and Haswell values. Three discrete amplifications are
repaired: engine reaction-score ties, fixed-support shortlist cutoff ties and
equivalent spherical-constraint axes. The
[recorded-choice regression](../../tests/test_numerical_selection.py) replays
every observed choice with perturbed values and reversed insertion order; its
three tests fail against the original selectors and pass with these repairs.

Reproduce the ordinary workflow and the controlled dispatch diagnostic with
separate fresh directories:

```bash
python -B tools/benchmarks/check_vehicle_workflow.py ../beamng-benchmark-runs/default-001
OPENBLAS_CORETYPE=Haswell python -B tools/benchmarks/check_vehicle_workflow.py ../beamng-benchmark-runs/haswell-001
```

The ordinary SkylakeX run passes all eight builds, 32 benchmark tests without
skips, 182 registered sidecars and unchanged exact seals. The Haswell diagnostic
still fails the exact historical-entry gate after its two baseline builds.
All 41 ordinary package entries retain their original bytes; Haswell differs
only in the main JBeam. Its 4,095 remaining differing values are numeric, with
no changed node identities, endpoints, field sets or list lengths:

| Field | Maximum absolute difference | Maximum relative difference |
| --- | --- | --- |
| Node mass | 1.3501e-13 kg | 1.2870e-13 |
| Beam spring | 1.2363e-4 N/m | 1.2073e-10 |
| Torsion spring | 1.0059e-5 N·m/rad | 2.2810e-8 |

Both producers retain the accepted component mass fits and the assembled
step bound below 3.2 at 0.0005 s. These are offline numerical checks; simulation
and physical qualification remain unexecuted. Source, relocated and registered
sidecar output parity passes on the ordinary producer. A compiled add-in check
requires the Windows/.NET build environment and remains a separate check.

These measurements used the original single-reference check. The separate
exact references above retain the observed differences. They do not establish
hardware-independent floating-point results. New numerical environments
require a separate review of the inputs, changes and repeated outputs.

The Python patch pin identifies the tested interpreter version. Compiler,
system math libraries and CPU features remain part of the numerical producer.
Use `python -VV` and each build's `capture-build.json` to identify its Python
and package versions. The hosted artifact's `analytic-roadster-runtime.json`
also records compiler, libc, CPU features, BLAS dispatch and native-library
hashes without changing runtime settings.

On a mismatch, retain that runtime report and both baseline builds'
`physics.snapshot.json`, `manifest.json`, `capture-build.json` and main JBeam,
alongside `baseline/result.json` and the failing log. Report the observed and
expected hashes. Keep the original fixture and golden data unchanged while
investigating; agreement between two builds still requires agreement with the
published exact seals.

### Windows build identity

The Windows 10 workstation (build 19045) and the [Windows Server 2025
runner](https://github.com/mcneds/BeamNG.cad/actions/runs/49216833675/job/151409171896)
(build 26100) loaded identical numerical libraries and reported Haswell.
Their baseline JBeams differed in 1,463 beam and torsion spring and damping
values. Within each environment the two builds agreed exactly. The Windows
build number separates these measurements without attributing the difference
to a specific OS function or CPU instruction. A new Windows build needs a
review before admission.

### Windows reproduction

The portable capture reader checks the original ZIP member names. A Windows
reader can translate a backslash into a slash before exposing the filename.
The regression writes the same raw member name on each host and requires a
refusal before the destination is created.

On Windows x64 with CPython 3.12.16, the recorded packages and Haswell OpenBLAS
dispatch, the XML writer previously added a carriage return after the declaration
in 32 component meshes. Writing COLLADA through a binary stream preserves the
historical LF. The source and compiled add-in workers then agreed on all 41
entries. Against the historical reference, 40 entries matched exactly. Only
the main JBeam differed, with 4,098 numeric differences across nodes, beams,
torsion bars and pressure wheels. The original single-reference comparison failed. The Linux
measurements above belong to a different numerical environment.

## Reproduce the historical pinned result

The original receipt uses the public capture implementation introduced for
[#79](https://github.com/mcneds/BeamNG.cad/pull/79). Keep the benchmark checkout
and the pinned generator checkout separate to reproduce those exact bytes:

```bash
git fetch origin 3d966f406beee793965c9d2ee6cfcfe72e97dfe5
git worktree add --detach ../beamng-benchmark-engine 3d966f406beee793965c9d2ee6cfcfe72e97dfe5
```

Use the environment installed above. Run the following from the benchmark
checkout with fresh output directories:

```bash
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine run tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip artifacts/benchmarks/run-001 --golden tests/fixtures/benchmarks/analytic-roadster-v1/golden.json
BEAMNG_CAD_BENCHMARK_PIPELINE_ROOT=../beamng-benchmark-engine python -m unittest discover -s tests -p test_vehicle_benchmark.py -v
```

In PowerShell, set `$env:BEAMNG_CAD_BENCHMARK_PIPELINE_ROOT` to the pinned
checkout before the `python -m unittest` command. The portable-capture tests
are mandatory; an unavailable capture implementation fails the suite.

The `run` command extracts the archive into its own output directory and
audits the capture before building. To inspect an unpacked dataset separately,
use `audit PATH/capture.json` with the same `--pipeline-root`.

The run writes `input-audit.json`, two complete generated vehicle directories,
a relocated input copy, a relocation proof and `result.json`. It removes only
its own temporary input stage. The submitted capture and its byte identity
remain unchanged.

The second build runs in a separate process with the original stage removed,
historical locators absent and reads under the original capture roots rejected.
The proof includes deliberate rejected reads to verify that guard. Each build
uses the unchanged `vehicle_capture.build_vehicle` path.

`--golden` checks the pinned numerical baseline and package payload bytes. Omit
it when evaluating a different generator revision, retain the two-build
consistency checks, and compare the resulting receipt explicitly. A changed
environment or generator may change byte hashes; record that change before
reviewing numerical differences. Never replace the baseline solely to make a
changed implementation pass.

## Expected result and scope

| Check | Pinned result |
| --- | --- |
| Captured components | 33 |
| Analytic input mass | 227.315026 kg |
| Added numerical support mass | 90.821057 kg |
| Generated dry mass | 318.136083 kg |
| Explicit graph | 239 nodes, 2,876 beams |
| Vehicle definition | 4 wheels, 62 joints |
| Original and relocated builds | Identical physics and every packaged file's bytes |
| Simulator recording | Not run |
| Package qualification | Diagnostic |
| Local mount reference qualification | Not established by the saved fit |

The added support mass is an existing generator result, not an input mass
measurement. **The analytic axle loads apply to the 227.315026 kg source
assembly, not the heavier generated package.** Any investigation of dynamic
response must account for the added mass and its distribution.

The source checks cover closed-form primitive mass, centre of mass and inertia;
the parallel-axis sum; level-ground axle balance; an isolated elastic tube;
and an ideal bicycle/Ackermann reference. Primitive bodies are additive at
intersections. The ideal steering calculation does not assert that the
finite-link suspension realizes perfect Ackermann. Neither it nor frame
calibration validates tire forces, damper response or vehicle dynamics.

Recomputed analytic floats use a relative tolerance of `1e-12` and an absolute
floor of `1e-15` in each field's units to accommodate floating-point roundoff.
Input identities, discrete metadata, assigned materials and output payload
comparisons remain exact. These arithmetic tolerances are separate from
physical accuracy criteria.

The saved frame fit passes its ordinary offline numerical acceptance. Its
local mount reference remains unqualified; the receipt preserves that result
separately from accepted global flex and torsion fits.

The ordinary full-vehicle builder writes time-dependent ZIP headers. Raw ZIP
hashes therefore differ between runs even when all entry bytes match. The
receipt preserves both raw hashes and compares physics plus entry contents.
The checked-in generated baseline is the original scored ZIP, with its exact
hash in `golden.json`.

The same capture passed the production preflight from the portable
workflow in [#86](https://github.com/mcneds/BeamNG.cad/pull/86), at commit
`df4468da9958cf20a7beff20e89304fcbf802255`. The fixture's `preflight.json`
records its ownership, input and frame-compatibility result against the exact
capture digest. That check validates inputs without running generation or a
simulator. The current workflow reruns those checks through the integrated
[portable operations](../api_campaign/portable-development.md).

## What is inside the capture?

`capture.json` inventories the project, geometry, material snapshots, resolved
template hardpoints and joints, settings, calibrated frame receipt and its
inputs. It also inventories the original recipe, explicit synthetic material,
analytic expectations, provenance and licenses. All files are verified by the
owning capture reader before generation.

The existing transport uses names such as `NativeUnitDensityProperties`,
`MaterialSource: solidworks` and `MassPolicy: cad`. Here those fields contain
analytic fixture values; `benchmark-provenance.json` and the geometry records
identify their synthetic origin. They were not measured by SolidWorks.

Publication replaces only the fixture's source-location strings with logical
relative locators and normalizes the frame ZIP container metadata. It preserves
geometry, material values, calibrated response and physics, updates affected
inventory/receipt hashes and verifies the result. This is a dataset preparation
step; the capture schema and production code remain unchanged.

## Change the fixture or rebuild its calibration

Use a new fixture version when changing dimensions, materials or hardpoints.
Keep the previous recipe and receipt. Preserve the recipe's canonical checksum
and recompute expectations deliberately; the audit rejects inconsistent recipe
or material identities.

To rebuild the supplied version, use the same generator checkout and numerical
environment. Blender 4.3.2 produced the saved preparation:

```bash
python -m pip install -r tools/benchmarks/requirements-rebuild.txt
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine export artifacts/benchmarks/rebuild/source
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine calibrate artifacts/benchmarks/rebuild/source artifacts/benchmarks/rebuild/calibrated --blender /path/to/blender
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine capture artifacts/benchmarks/rebuild/calibrated/project.json artifacts/benchmarks/rebuilt-input --source-root artifacts/benchmarks/rebuild
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine run artifacts/benchmarks/rebuilt-input/capture.json artifacts/benchmarks/rebuilt-run
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine pack artifacts/benchmarks/rebuilt-input/capture.json artifacts/benchmarks/rebuilt-capture.zip
```

The fixture's deterministic support/load selections are approved by this tool
only for its own synthetic frame. Calibration still runs every ordinary
numerical acceptance check and emits no accepted package if it fails. A new
fixture must pass those checks; do not lower acceptance limits or fabricate a
receipt. The saved version uses the reviewed coarse hull selection, retaining
the original primitive geometry and material properties.

## Contribute a comparison

Include the generator commit, capture digest, dependency versions, result
receipt and the changed numerical quantities. Separate input properties,
added numerical mass, simulated responses and physical observations. Preserve
regressions on the old baseline and state which outputs are expected to change.

For physical data, identify the vehicle configuration, date, payload,
drivetrain, suspension, steering, tires and test conditions. Classify each value
as a measurement, reported result, target, CAD-derived value, fitted parameter
or assumption. Record exact source cells/pages or recording intervals, units,
processing and uncertainty. Unknown values stay unknown. Keep fit and
validation conditions separate.

The private Mochi evidence candidate remains separate: no complete calibrated
Mochi capture or full July recording was supplied, and permission to publish
team records was not established. Continue physical qualification through
[#52](https://github.com/mcneds/BeamNG.cad/issues/52). This synthetic benchmark
supplies the offline contribution route for
[#51](https://github.com/mcneds/BeamNG.cad/issues/51); it has no new physical or
native-simulation qualification.
