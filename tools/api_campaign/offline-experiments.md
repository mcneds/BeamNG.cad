# Offline recordings and experiments

Import external recordings, compare saved responses, and prepare replay controls or parameter studies with the existing automation API. These operations need Python and saved files. They do not submit jobs or start SolidWorks or BeamNG.

## Run the complete example

From the repository root, using Python 3.11 or newer:

```sh
python -m pip install -r tools/requirements-offline-experiments.txt
python tools/api_campaign/offline_example.py --output artifacts/offline-example
python tools/api_campaign/offline_example.py --output artifacts/offline-mcp-example --mcp
```

Choose fresh output directories. Both commands use the [checked-in synthetic inputs](../../examples/offline-experiments/). The second exercises a real stdio MCP session and the same four operation owners.

The example imports equivalent CSV and JSON MCAP data, compares a saved analytic reference, prepares five control samples, and prepares final-drive ratios `[6, 7, 8]`. Expected results are **0.2 m/s bias, RMS and peak error** after adding **0.5 s** to the reference clock. Without that shift, bias is **−0.8 m/s**. CSV and MCAP imports have zero difference. The capture is an authoring fixture, not a complete vehicle benchmark.

### Use the complete synthetic vehicle benchmark

The optional vehicle route verifies a completed package through `experiment.prepare`
and associates the same analytic signals with its actual capture and API revision.
The signals remain an arithmetic fixture; they are not measured or simulated
responses of that vehicle.

Use the redistribution-safe `analytic-roadster-v1` capture from
[the benchmark candidate](https://github.com/mcneds/BeamNG.cad/pull/88), pinned at
`db4a054d02d26d35c29c5b34a10a029c647185b5`. Keep this dependency in a separate
checkout while its integration is pending:

```sh
git clone https://github.com/mcneds/BeamNG.cad.git benchmark-source
git -C benchmark-source fetch origin fix/vehicle-benchmarks
git -C benchmark-source checkout --detach db4a054d02d26d35c29c5b34a10a029c647185b5
python -m zipfile -e benchmark-source/tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip artifacts/roadster-capture
python -B beamng.cad/FramePipeline/vehicle_capture.py build artifacts/roadster-capture/capture.json --snapshot 5f28f78c141517cad646f0b8d9cc9c3e5bd5e62c39bf7943000139add3728e29 --device rearReduction --ratio 8 --output artifacts/roadster-revision
python tools/api_campaign/offline_example.py --capture artifacts/roadster-capture/capture.json --package artifacts/roadster-revision --output artifacts/roadster-experiment --mcp
```

The build additionally needs the normal worker dependencies, including SciPy and
Pillow; use the configured calibration interpreter and pass `--cgal PYTHON` when
your worker setup requires it. This consumes the benchmark's completed frame
calibration and does not regenerate or fit it. Use fresh output directories.
The capture archive SHA-256 is
`9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`.

The additional `vehicle/plan.json` pins the generated revision, capture snapshot
and package ZIP for later `test.run`; `summary.json` retains those identities.
The example also prepares the final-drive sweep. No job is submitted. The package
is diagnostic and the imported signals and numerical comparison remain unqualified.

| Output | Contents |
| --- | --- |
| `candidate-csv/`, `candidate-mcap/`, `reference/` | Existing `channels.npz`, `reduction.json`, and `receipt.sha256` recording artifacts |
| `candidate.mcap` | Synthetic JSON-schema MCAP suitable for inspecting in Foxglove |
| `comparison/` | `comparison.json`, aligned `overlay.csv`, and `overlay.svg` |
| `replay/` | `replay.json` with normalized timestamped controls and source pins |
| `experiment/` | `experiment.json` and the existing job owner's `plan.json` |
| `summary.json` | Independently known errors and prepared sample/point counts |

## Public operations

The [operation catalog](../../beamng.cad/FramePipeline/api_operations.json) lists these with `liveContext: []`. Use the shared JSON adapter:

```sh
python tools/api_campaign/offline_experiments.py recording.importTelemetry --source examples/offline-experiments/candidate.csv --spec examples/offline-experiments/candidate-mapping.json --output artifacts/imported
python tools/api_campaign/offline_experiments.py experiment.prepare --spec examples/offline-experiments/experiment.json
python tools/api_campaign/offline_experiments.py recording.compare --spec artifacts/offline-example/comparison-spec.json
python tools/api_campaign/offline_experiments.py recording.prepareReplay --spec artifacts/offline-example/replay-spec.json
```

Paths inside a spec resolve relative to that JSON file, or to `--base-dir`. Omit `--output` for read-only comparison and preparation. Publishing requires a fresh directory; comparison and preparation also require its parent to exist. Errors return JSON and exit code 2. Numerical disagreement is a valid comparison result with `numericalAgreement: false`, not a CLI failure.

All four adapters are repository-scoped. The add-in package also ships the
`telemetry_import.py` and `experiment_authoring.py` owner modules; it does not
ship the repository MCP server, comparison adapter or MATLAB script. The staged
worker regression checks those owners without access to the repository.

### MCP and MATLAB

Start the existing server in offline mode:

```sh
python tools/api_campaign/harness_mcp.py --offline
```

It exposes `beamng_import_telemetry`, `beamng_compare_recordings`, `beamng_prepare_experiment`, and `beamng_prepare_replay`. Offline mode has no job store, executor or native tools. The [example client](offline_example.py) shows initialization and tool calls using the MCP Python SDK v1. The existing `--store` server also exposes the offline tools.

The existing MATLAB adapter accepts the same operation names:

```matlab
addpath('tools/api_campaign/matlab');
result = beamngJob('python', 'recording.compare', '--spec', ...
    'artifacts/offline-example/comparison-spec.json');
disp(result.errors.speed_m_s.rms);
```

The MCP path is exercised by the regression suite. MATLAB consumes the same JSON CLI through `ProcessBuilder`; this change does not add a Simulink block or claim a MATLAB runtime test.

## Map recorded signals explicitly

Start from [candidate-mapping.json](../../examples/offline-experiments/candidate-mapping.json). A mapping declares the source format, clock, canonical channel names, input units, scalar axis signs, provenance and exact target association:

- `projectId`: the capture's 32-character ID.
- `configuration`: its exact configuration name.
- `snapshot`: SHA-256 of the capture manifest bytes.
- `revision`: the intended generated revision's SHA-256. Synthetic examples use an explicitly labelled fixture marker.

Imported associations have `associationKind: "declared_target"`. A physical log cannot prove which generated vehicle was loaded. Keep its source locator and unresolved facts in `provenance.locator` and `provenance.limitations`. Source bytes, mapping, importer implementation and dependencies are pinned in the receipt.

CSV fields are header names. MCAP fields are dotted JSON paths; `topic` selects the anchor stream and each channel may override its topic. Select `log_time` or `publish_time` with unit `ns`, or explicitly name a scalar payload timestamp and its unit. Multiple topics require `maxInterpolationGap_s`; channels are interpolated onto anchor samples only within their recorded support. The importer preserves source order, refuses duplicate/decreasing clocks, and subtracts the epoch before converting elapsed time to floating point.

The MCAP route supports numeric fields in `message_encoding="json"` channels, using the official reader with CRC checking. It does not decode ROS messages, protobuf, CAN payloads, or image streams. The generated fixture uses JSON-schema metadata following the [MCAP JSON guide](https://mcap.dev/guides/python/json); reader behavior is documented in the [MCAP Python API](https://mcap.dev/docs/python/mcap-apidoc/mcap.reader).

Coordinates must already use the initial vehicle frame. The importer converts declared scalar signs and compatible units, such as km/h to m/s, rad/s to deg/s, metres to millimetres, and percent to normalized controls. It does not infer a sensor mounting transform, gravity correction, steering calibration or rolling circumference. In particular, raw Mochi IMU components cannot be mapped to vehicle yaw without the missing calibration.

| Canonical quantity | Convention |
| --- | --- |
| `forward_m`, `lateral_m`, `heave_m` | Forward, left and up in the initial vehicle frame |
| `yaw_rate_deg_s`, `roll_deg`, `pitch_deg` | Left turn, left side up, nose up positive |
| `steer` | **Right positive**, matching existing recorded input commands; range `[-1, 1]` |
| `throttle`, `brake`, `clutch` | Normalized `[0, 1]` controls |
| `speed_m_s` | Signed speed along the current vehicle forward axis |
| `velocity_magnitude_m_s` | Velocity magnitude |
| `spawn_forward_speed_m_s` | Signed speed along the fixed spawn-forward axis |
| `FL_wheel_travel_mm` and other corners | Chassis-local wheel travel |
| `FL_world_z_travel_mm` and other corners | World-Z hub-to-mount travel |

Use the quantity actually measured. Speed magnitude, signed longitudinal speed and fixed-direction projection are separate channels, as are the two suspension travel definitions.

## Compare saved responses

The example writes `comparison-spec.json`. Each input pins its recording path, receipt SHA-256 and exact association. Channel rules name canonical units and separate RMS/peak tolerances. Alignment adds `referenceOffset_s` to reference timestamps, interpolates onto candidate sample times, and refuses excessive interpolation gaps. An optional `window_s: [start, end]` must be covered by both recordings. There is no fitted lag, extrapolation or automatic filtering.

The report uses the existing Mochi comparison arithmetic for bias, RMS, peak error and peak time. It records the sample count, actual overlap, source hashes and implementation. Overlay CSV values use the same aligned samples as the metrics.

Repeat runs in the same recorded Python/dependency environment reproduce the
normalized data and comparison artifacts. Published comparisons record NumPy
and Matplotlib versions. Use the same versions when comparing artifact hashes;
cross-version SVG or compression byte identity is not promised.

For saved native recordings, select `kind: "runtime"`, point `recording` to `run-receipt.json` or its directory, and include the original `test.plan` as `plan`. The adapter verifies revision, snapshot, package, device, vehicle/session identity and telemetry hash through the existing receipt owner. It preserves any failed scenario score. Historical receipts need their recorded units and coordinate conventions; a missing or incomplete recording is refused.

Existing Mochi reductions remain readable with `load_recording` and an explicit receipt hash. Their older receipts lack the associations needed by this general comparison route. Import saved reference CSV with declared provenance when those associations must be supplied; do not rewrite archived campaign receipts.

`numericalAgreement` evaluates only the selected tolerances. Every report keeps `physicalValidation: "not_assessed"` and `qualificationStatus: "not_qualified"`. Campaign scoring and frozen Mochi acceptance criteria are separate owners.

## Prepare scenarios, sweeps and replay

[experiment.json](../../examples/offline-experiments/experiment.json) selects a pinned capture, one existing `acceleration` or `settle` protocol, and either a verified package revision or a final-drive sweep. Sweeps accept explicit `values` or an inclusive `{start, stop, step}` range, unit `"1"`, and a stable reduction device ID. Preparation checks that the capture owns the device and preserves its authored direction. It bounds points/repeats and refuses duplicate, nonfinite or nonpositive ratios. It does not determine physical plausibility; choose bounds from the vehicle's engineering constraints.

Prepared `plan.json` is consumed by the existing `test.run --plan` or `sweep.run --plan` operation when execution is arranged separately. The sweep owner revalidates the saved pins before opening its job store. Changed source bytes, implementation, values, configuration or scorer environment are refused. MCP's existing `beamng_sweep_run` accepts the same optional `plan` dictionary. Omit the pin only for the existing unpinned submission behavior.

Replay preparation pins an imported recording, exact target association, selected controls and units. Its optional window must end on existing samples; preparation neither interpolates nor clips invalid controls. `replay.json` retains source provenance and timestamps. **No registered native executor consumes imported control schedules yet**; the artifact records `nativeReplay.status: "unsupported"`.

## Regression checks and integration boundaries

Run the focused checks from the repository root:

```sh
python -m unittest discover -s tests -p test_telemetry_import.py
python -m unittest discover -s tests -p test_experiment_authoring.py
python -m unittest discover -s tests -p test_offline_analysis.py
python -m unittest discover -s tests -p test_offline_clients.py
python -m unittest discover -s tests -p test_offline_packaging.py
```

The fixtures cover known errors and clock offsets, genuine MCAP files, unit/sign conversion, malformed inputs, wrong configurations/revisions, changed hashes, failed runtime scores, retained historical signed ratios, and refusal without output/store changes.

For #58, imported receipts and editable experiment JSON carry no scoring authority. Production admission stays with `VerifiedVehiclePlan`, `PreparedSweep`, and `checked_receipt`; the refusal fixtures exercise those boundaries. For benchmark work, keep physical source locators, configuration evidence and calibration gaps in provenance; synthetic and reference outputs use their distinct provenance kinds. The recovered implementation at `3bdcd2ba53dd81ba0e36230776bfa258a86b3014` is reconciled with public main `8456124123a2a0797aeb001e2598236a7f84e1bd`, including #97/#99. The later #58 scoring repairs and #86 portable extensions retain their own integration and review. This slice changes no capture envelope, sealed Mochi model, frozen protocol or native recorder.

| Issue | Delivered offline portion | Remaining work |
| --- | --- | --- |
| #28 | CSV and numeric JSON MCAP import; explicit mappings, units, scalar signs, clock origins/offsets; revision-associated comparisons, overlays and error metrics | Other MCAP encodings; sensor-frame transforms and calibration; configuration-matched physical evidence and its qualification |
| #29 | Pinned normalized replay schedules, comparison and bounded final-drive sweep preparation | Native executor for imported controls; equivalent physical test conditions; broader parameter calibration and validated physical bounds |
| #40 | Declarative acceleration/settle experiments, sweeps and transient response comparison | Interactive authoring UI, arbitrary scenario protocols and native execution of new scenario types |
| #41 | Four discoverable JSON/MCP operations, real offline stdio client, existing MATLAB adapter routing | MATLAB runtime acceptance, official MATLAB/Simulink integration and timed stepping; HIL is outside this increment |

Run the examples from a fresh clone with only the declared dependencies. Retain
`reduction.json`, `receipt.sha256`, the source/mapping bytes and the comparison or
preparation receipts with each study. Changing an input requires a new output;
never repair an archived receipt to make a pin pass. Publish only synthetic inputs
or separately approved source data. The example and test fixture provenance is
recorded in [their notice](../../examples/offline-experiments/README.md).
