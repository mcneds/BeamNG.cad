# Reproduce a portable vehicle benchmark

**Analytic Roadster v1** is a complete synthetic vehicle capture for offline
generation. It uses the existing capture contract, calibrated frame and normal
whole-vehicle worker. It needs no SolidWorks, BeamNG, private CAD or team data.

The [fixture directory](../../tests/fixtures/benchmarks/analytic-roadster-v1/)
contains the procedural recipe, analytic expectations, portable capture,
generated baseline and numerical receipt. The [input audit](AUDIT.md) records
which existing assets were reused and their distribution terms.

## Reproduce the pinned result

Use Python 3.12. The receipt was produced with Python 3.12.16 and the versions
in [requirements.txt](requirements.txt). The saved capture route does not need
Blender. Regenerating its frame calibration does.

The receipt uses the public capture implementation introduced for
[#79](https://github.com/mcneds/BeamNG.cad/pull/79). Keep the benchmark checkout
and the pinned generator checkout separate to reproduce those exact bytes:

```bash
git fetch origin 3d966f406beee793965c9d2ee6cfcfe72e97dfe5
git worktree add --detach ../beamng-benchmark-engine 3d966f406beee793965c9d2ee6cfcfe72e97dfe5
python -m venv .venv-benchmark
.venv-benchmark/bin/python -m pip install -r tools/benchmarks/requirements.txt
```

On Windows, use `.venv-benchmark/Scripts/python.exe` for the Python commands.
Activate the environment (`source .venv-benchmark/bin/activate` on POSIX or
`.venv-benchmark/Scripts/Activate.ps1` in PowerShell) before continuing.
Run the following from the benchmark checkout with that environment active.
Use fresh output directories for each experiment:

```bash
python tools/benchmarks/vehicle_benchmark.py --pipeline-root ../beamng-benchmark-engine run tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip artifacts/benchmarks/run-001 --golden tests/fixtures/benchmarks/analytic-roadster-v1/golden.json
BEAMNG_CAD_BENCHMARK_PIPELINE_ROOT=../beamng-benchmark-engine python -m unittest discover -s tests -p test_vehicle_benchmark.py -v
```

In PowerShell, set `$env:BEAMNG_CAD_BENCHMARK_PIPELINE_ROOT` to the pinned
checkout before the `python -m unittest` command. The source-only tests run
without the API checkout, but portable-capture tests skip unless those modules
are available. With the variable set, all benchmark tests must run.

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

The same capture also passes the production preflight from the portable
workflow in [#86](https://github.com/mcneds/BeamNG.cad/pull/86), at commit
`df4468da9958cf20a7beff20e89304fcbf802255`. The fixture's `preflight.json`
records its ownership, input and frame-compatibility result against the exact
capture digest. That check validates inputs without running generation or a
simulator.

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
