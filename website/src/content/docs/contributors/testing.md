---
title: "Testing the application"
description: "Testing the application — beamng.cad documentation."
sidebar:
  order: 2
---

Start with the [first portable checks](/contributors/development/#first-portable-check) on a public checkout. The checks below cover broader software regression, execution in native applications and qualified engineering claims. Record which evidence supports each claim.

For complete vehicle generation without SolidWorks, BeamNG or private vehicle
inputs, start with the [portable synthetic benchmark](/reference/vehicle-benchmarks/).
Its capture, analytic expectations and recorded baseline support an independent
offline comparison.

For vehicle-specific checks, the [Mochi reference](/reference/mochi/) explains the configurations, evidence and fixture access needed to reproduce the project's development tests.

## Standard local regression

Use Windows with the [add-in build prerequisites](https://github.com/mcneds/BeamNG.cad/blob/main/CONTRIBUTING.md#windows-add-in) and install the [development Python environment](/contributors/development/#python-environment). From the project root, activate it with `.\.venv\Scripts\Activate.ps1` so the build can find Python, then use that same interpreter for the tests:

```powershell
$pythonExe = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $pythonExe -m pip install -r tools/requirements-project-map.txt -r tools/requirements-offline-experiments.txt pillow
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-All.ps1 -PythonExecutable $pythonExe
```

This builds an isolated GUI-check output, runs Python tests, checks command resources and cancellation, and exercises WinForms controls against isolated fixtures. The script's automatic Python discovery looks under the user-local Python installation directory. Passing the interpreter explicitly supports virtual environments and other installation layouts.

When `BEAMNG_CAD_DEV_ROOT` is configured, initialize development storage and run the suite in the same PowerShell invocation:

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName local-regression
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-All.ps1 -PythonExecutable $pythonExe -ScratchRoot $env:TEMP
```

Each new `HarnessProject` reads the current development paths. It defaults to `profile` and `results` under the launcher's `BEAMNG_CAD_RUN_ROOT`. With only a development root configured, it uses `profiles/drive` and `runs` under that root. Explicit constructor paths and paths saved in `project.local.json` take precedence; omitted saved paths use the current defaults. Choosing defaults creates no directories. Vehicle and component jobs retain their caller's evidence destination and validate storage before creating output directories or staging files.

## Numerical integration

```powershell
& .\.venv\Scripts\python.exe tools/run_calibration_tests.py
```

Use the environment from the [development setup](/contributors/development/#python-environment). The runner puts the checked-in harness and wizard ahead of editable packages from other checkouts.

Focused tests cover geometry selection, component mass, coilover assignments, joints, calibration controls and cancellation. Select the existing test associated with the changed subsystem instead of treating historical test totals as a current baseline.

## Native CAD tests

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-Cad.ps1
```

This requires SolidWorks and creates owned fixture documents under build output. It checks nested/overlapping selections, transforms, identity and deleted-reference behaviour. `Test-LiveAddin.ps1` additionally requires IDs from the intended live session.

Native fixture scripts can create documents, change owned fixture state and launch processes. Read each script's parameters and ownership contract before use.

Follow the [SolidWorks session procedure](https://github.com/mcneds/BeamNG.cad/blob/main/tools/solidworks-sessions.md) before launching or attaching to a shared host or changing registration.

For limit straps and seat/brake configuration, build an isolated add-in bundle with COM registration and push-on-build disabled, then run `tools/Test-LimitStrap.ps1 -Bundle <absolute-bundle-directory>` from an STA PowerShell process. The script starts and closes its own SolidWorks process and creates a disposable two-occurrence assembly. Coordinate with other native work before starting it. It checks persisted mount ownership, strap edits and refusal rollback, invokes the bundled strap compiler, and compares seat/brake controls with their configuration APIs. Retain the native log, generated `strap.jbeam` and `vehicle-configuration-result.json` with the exact source revision and bundle hashes. Use the final saved project for the separate Drive check.

### Limit strap response

Run the [two-pin Drive fixture](https://github.com/mcneds/BeamNG.cad/tree/main/tools/limit_strap) against the same bundle. Keep the generated JBeam, job, completion record, telemetry and score together. The fixture uses the saved strap and a second copy with extension damping enabled. It measures the distance between the pins independently of the actuator target.

On December 14, 2026, BeamNG.drive 0.40.6.0 recorded two pulls and releases at 2 kHz. The first spring force above 1 N occurred within 0.1 mm of the 450 mm taut length. The undamped strap carried 363.63 N at 468.18 mm and 727.27 N at 486.36 mm. The spring carried no load in slack. These results cover the isolated fixture at 20,000 N/m with extension damping of 0 and 200 N·s/m. Both no-UI recordings completed before Drive reported a shutdown crash. See [issue #59](https://github.com/mcneds/BeamNG.cad/issues/59) for the revision and limits.

`tools/campaigns/areas/architecture/Test-SavedBrakeContact.ps1` exercises coherent and malformed saved face records against the compiled add-in without SolidWorks. CI and `Test-All.ps1` run this check. It verifies saved-data consistency; native remeasurement resolves the faces against the live CAD occurrence.

For each additional SolidWorks major version or service pack, complete the [host compatibility verification suite](/reference/solidworks-compatibility/#minimum-verification-suite) and record the exact running host and add-in artifact. The CAD smoke test covers only part of that suite. SolidWorks 2023 is the only reported tested major version; its exact service pack is unrecorded.

## BeamNG acceptance

Use the generated manifest and dedicated profile described in [Verification](/guides/verification/). Preserve the exact build and recorder identities. Rendered review, functional driving acceptance and physical qualification remain separately reported.

For a physical accuracy claim, use measurements from a comparable hardware configuration with recorded conditions, instrumentation and uncertainty. The [math handbook](/math/) describes the independent reference models. The [Mochi evidence summary](/reference/mochi/) identifies which inputs are CAD-derived, simulation results or measured on hardware.

A request already cancelled when acceptance starts creates no evidence directory or native session. Cancellation between recordings preserves completed results.

## Speed, bump steer and recovery diagnostics

Use the sealed vehicle manifest with `tools/probe-drive-execution.py --scenario steady_speed --target-speed 5` (or `10`, `15`, in m/s). Supply `--mode null --physics-only --deterministic`, an owned `--profile`, a new `--output` directory and `--test-timeout 300`. The 55-second diagnostic ramps the target at 0.75 m/s² and controls throttle/brakes only; steering stays at zero. Each invocation starts a fresh owned vehicle session. The installed mod and exported physical properties are unchanged.

Run two recordings at each target. `tools/analyze-steady-speed.py RUN... --output REPORT.json` checks recording identities and telemetry, and compares actual toe/camber with the CAD-derived rigid-link prediction at measured travel and recorded actuator targets. Eligible windows start after 30 seconds, remain within 0.25 m/s of target and 0.15 m/s² longitudinal acceleration, and last at least five uninterrupted seconds. Missing holds are reported as `unsettled_speed`, not accepted measurements. The output separates expected toe, toe residual, chassis roll, tie loads, body deformation and path curvature. It also generates level-bump and opposite-wheel-travel reference plots. Positive toe denotes left steering; path curvature is reported positive to the right.

The reference uses the sealed CAD hardpoints and checks side labels and constant zero-input steering targets. It is not a fresh SolidWorks mate capture. Predicted toe uses observed suspension travel, so agreement alone cannot establish which force initiated a turn. A completed speed hold is not a handling or material qualification, and eliminating drift is not the acceptance criterion.

For controlled travel-stop recovery, use `tools/probe-suspension-rate.py MANIFEST --recovery-force 250 --corner FR --profile PROFILE --output RUN`, followed by 500 and 1000 N only if the preceding recording is valid. A zero-force control is also supported. This owned fixture pins the chassis, removes gravity, keeps the gearbox neutral and applies the declared preload bias. The additional hub force rises smoothly over two seconds, holds for two, and releases over two; recording continues through 24 seconds. Geometry, node masses, springs, dampers and stops stay unchanged. `tools/analyze-suspension-recovery.py RUN... --output REPORT.json` checks the native spring law, stop engagement and recovery. Provisional recovery screening requires final shock-speed RMS ≤0.01 m/s, length within 2 mm of the pre-load state, and remaining elastic stop force ≤1 N. This bounded vertical fixture does not establish safety under arbitrary node dragging or tire-ground impacts.

The focused regression commands are `python -m unittest discover -s tests -p test_steady_speed.py` and `python -m unittest discover -s tests -p test_suspension_rate.py`. Actual shock specifications and numerical mass/inertia differences remain separate qualification limitations.

## Physics-rate vibration and single-node disturbances

Add `--frequency-window 40 2 --frequency-targets --frequency-loads --frequency-velocities --frequency-wheels --frequency-carriers` to a steady-speed probe for a bounded 2 kHz capture. Run `tools/analyze-suspension-frequency.py RUN` to compare every recorded position with the CAD mechanism at measured travel and actuator target. This checks timestamp continuity, fresh physics positions, reference convergence and an intact speed hold. Ordinary driving spectra are not a measured force-input frequency response. Coherence uses at least three overlapping segments; a single segment would misleadingly report unity even for unrelated signals.

`tools/audit-node-force-balance.py RUN` checks recorded native force against mass times velocity increments with the separately established one-step timing convention. `tools/audit-upper-arm-force-response.py RUN` then decomposes sparse upper-arm deformation into transmitted force, inertia, gravity and moving-pivot contributions over the captured window. This explains an existing recording; it does not predict how tire contact forces will change after tuning. The carrier witness audit requires internally isolated witness nodes and is inapplicable when the generated upright has none.

For an unpinned disturbance on the ground:

```powershell
python tools/probe-node-perturbation.py MANIFEST --force 250 --corner FR --profile PROFILE --output RUN
python tools/analyze-node-perturbation.py RUN
```

Start with a zero-force control, then 250, 500 and 1000 N only while preceding recordings remain valid. This 18-second fixture keeps gravity, puts the gearbox in neutral and applies an alternating world-X force at 2 Hz to one outer axle node between seconds 6 and 10, fading in and out over 0.25 seconds. It preserves passive physics and geometry. The analysis rejects altered waveforms, missing/nonfinite telemetry and job identity mismatches. Recovery screening requires zero broken beams, no native instability message, upright orientation (`up_z > 0.5`) and peak relative node speed below 0.5 m/s after second 16. These are bounded numerical recovery checks, not physical suspension qualification or an emulation of the interactive grabber's displacement controller.

Run `python -m unittest discover -s tests -p test_suspension_frequency.py` and `python -m unittest discover -s tests -p test_node_perturbation.py` after changing these tools. Preserve reports and source hashes with each capture. Manufacturer spring/preload/stroke data, damper force-velocity curves and tire measurements remain necessary to judge physical accuracy; an explicit saved coefficient is not evidence that it was measured.
