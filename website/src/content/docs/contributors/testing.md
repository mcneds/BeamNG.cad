---
title: "Testing the application"
description: "Testing the application — beamng.cad documentation."
sidebar:
  order: 2
---

Application tests and native physics qualification serve different purposes. A unit-test pass is not acceptance of a new generated vehicle.

## Standard local regression

From the project root:

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-All.ps1
```

This builds an isolated GUI-check output, runs Python tests, checks command resources/cancellation and exercises real WinForms controls against isolated fixtures. Pass `-PythonExecutable 'C:\path\to\python.exe'` if automatic discovery is unsuitable.

The WinForms checks open on an inactive Windows desktop and still produce their screenshots. Pass `-ShowTestWindows` to watch the checks. To run a standalone automated WinForms test without bringing up its windows, use the same launcher from the repository root.

```powershell
python -B 'dependencies/cad-calibration/Test Harness/frame_harness/background_desktop.py' powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-HullControls.ps1 -OutputDirectory beamng.cad/bin/gui-check
```

The runner uses a fresh scratch directory under `artifacts/test-scratch` in the checkout. Pass `-ScratchRoot` to place it on another drive. The override applies to the test run and its child processes.

## Numerical integration

```powershell
& $calibrationPython tools/run_calibration_tests.py
```

Set `$calibrationPython` to your configured interpreter first. The runner puts the checked-in harness/wizard ahead of editable packages from other checkouts.

The calibration runner uses the same scratch root by default and accepts `--scratch-root`. For a standalone test or probe, point `TEMP`, `TMP` and `TMPDIR` at a fresh directory in a dedicated shell, and pass output and harness profile paths on the test drive where the command exposes those options.

Focused tests cover geometry selection, component mass, coilover assignments, joints, calibration controls and cancellation. Select the existing test associated with the changed subsystem instead of treating historical test totals as a current baseline.

## Native CAD tests

### Steering rack

Run `tools/Test-NativeJoints.ps1` with `-Kind rack_points`, an isolated add-in
build and a fresh fixture directory. It captures assembly sketch points in
Suspension Setup, checks them after reopening, and exports the classified
housing and rack from the unmated assembly. The `rack` fixture checks native
mate capture and ownership. Run `tests/test_translating_rack.py` with the
Python unittest runner for template compilation and generated rack behavior.

### Driveline graphs

Run `python -m unittest discover -s tests -p test_driveline.py` for graph topology,
template halfshaft slots, fixed-axis section ownership and alignment, and earlier
floating-centre and axial-rail behavior. The fake CAD fixture is analytic test data.
Run `tools/Test-Driveline.ps1` with Windows PowerShell `-STA`, an isolated
add-in build as `-OutputDirectory`, and a fresh `-Destination`. This WinForms
fixture exercises the graph canvas, draft edits, shaft assignments, the 4WD
sample and saved project compatibility. CAD datum capture in SolidWorks and
motion recording in BeamNG require their native fixtures.

`python tools/probe-driveline.py --output NEW_DIRECTORY` creates an explicitly
synthetic floating-shaft vehicle. Add `--native --profile OWNED_PROFILE` for
isolated settle, supported-drive and articulation pilots. The null renderer omits
visual capture; missing rendered evidence does not become a qualification pass.
This mechanical fixture omits optional panels/accessories, declares its synthetic
chassis mass/stiffness and reference axes, and uses production support-mass
conditioning. Full-vehicle attachment acceptance is a separate test.
Its bent floating shaft starts at the gravity minimum; ideal spherical joints
have no rotational damping, so a sideways release is an undamped-pendulum test
and is not expected to establish settling. Preserve earlier recordings when
changing the fixture's initial pose and keep the acceptance limits unchanged.
For a matched halfshaft comparison, generate a mechanical baseline and pass
its manifest to each run with `--match-suspension BASELINE/manifest.json`.
Use `--shaft-model legacy`, `ideal`, and `slider` in fresh output directories
and dedicated profiles. These variants use straight propshafts, the same
halfshaft mass inputs, and the same four sets of spring, damping and preload
values. Compare the explicit node and rail counts, numerical mass, wheel
travel and tail relative node speed. Telescopic links are checked against their
declared travel, and their spherical attachments are checked independently.

The probe preserves raw scenario results separately from diagnostic interpretation
and never creates a build qualification receipt. It does not test a real CAD
assembly, physical shaft rupture or rendered spin.

### Frame preview checks

See [Test the frame preview](/contributors/frame-preview/) for separate GPU
compute and forced-software checks, saved-mesh timing and coverage limits.

### CAD fixtures

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-Cad.ps1
```

This requires SolidWorks and creates owned fixture documents under build output. It checks nested/overlapping selections, transforms, identity and deleted-reference behaviour. `Test-LiveAddin.ps1` additionally requires IDs from the intended live session.

Native fixture scripts can create documents, change owned fixture state and launch processes. Read each script's parameters and ownership contract before use.

## BeamNG acceptance

Use the generated manifest and dedicated profile described in [Verification](/guides/verification/). Preserve the exact build and recorder identities. Rendered review, functional driving acceptance and physical qualification remain separately reported.

Automated harness runs on Windows open BeamNG on an inactive desktop. The game can still render capture evidence with the harness profile's windowed settings. Set `BEAMNG_CAD_SHOW_TEST_WINDOWS=1` in the test shell to use the regular desktop for diagnosis. The manual vehicle review tool opens on the regular desktop by default.

The website implementation was checked independently. No fresh SolidWorks or BeamNG acceptance is implied by a documentation build.

## Speed, bump steer and recovery diagnostics

Use the sealed vehicle manifest with `tools/probe-drive-execution.py --scenario steady_speed --target-speed 5` (or `10`, `15`, in m/s). Supply `--mode null --physics-only --deterministic`, an owned `--profile`, a new `--output` directory and `--test-timeout 300`. The 55-second diagnostic ramps the target at 0.75 m/s² and controls throttle/brakes only; steering stays at zero. Each invocation starts a fresh owned vehicle session. The installed mod and exported physical properties are unchanged.

Run two recordings at each target. `tools/analyze-steady-speed.py RUN... --output REPORT.json` checks recording identities and telemetry, and compares actual toe/camber with the CAD-derived rigid-link prediction at measured travel and recorded actuator targets. Eligible windows start after 30 seconds, remain within 0.25 m/s of target and 0.15 m/s² longitudinal acceleration, and last at least five uninterrupted seconds. Missing holds are reported as `unsettled_speed`, not accepted measurements. The output separates expected toe, toe residual, chassis roll, tie loads, body deformation and path curvature. It also generates level-bump and opposite-wheel-travel reference plots. Positive toe denotes left steering; path curvature is reported positive to the right.

The reference uses the sealed CAD hardpoints and checks side labels and constant zero-input steering targets. It is not a fresh SolidWorks mate capture. Predicted toe uses observed suspension travel, so agreement alone cannot establish which force initiated a turn. A completed speed hold is not a handling or material qualification, and eliminating drift is not the acceptance criterion.

For controlled travel-stop recovery, use `tools/probe-suspension-rate.py MANIFEST --recovery-force 250 --corner FR --profile PROFILE --output RUN`, followed by 500 and 1000 N only if the preceding recording is valid. A zero-force control is also supported. This owned fixture pins the chassis, removes gravity, keeps the gearbox neutral and applies the declared preload bias. The additional hub force rises smoothly over two seconds, holds for two, and releases over two; recording continues through 24 seconds. Geometry, node masses, springs, dampers and stops stay unchanged. `tools/analyze-suspension-recovery.py RUN... --output REPORT.json` checks the native spring law, stop engagement and recovery. Provisional recovery screening requires final shock-speed RMS ≤0.01 m/s, length within 2 mm of the pre-load state, and remaining elastic stop force ≤1 N. This bounded vertical fixture does not establish safety under arbitrary node dragging or tire-ground impacts.

The focused regression commands are `python -m unittest discover -s tests -p test_steady_speed.py` and `python -m unittest discover -s tests -p test_suspension_rate.py`. Actual shock specifications and numerical mass/inertia differences remain separate qualification limitations.

After changing per-body coilover mass handling, run
`python -m unittest discover -s tests -p test_coilover_springs.py` and
`tools/Test-CoiloverMassMaterials.ps1 -OutputDirectory ADDIN_BUILD`.
The PowerShell check exercises the compiled native-moment reader against
simulated SolidWorks COM data with a rotated and translated body. It also
checks that component and moving-member physical exports call that reader.
Use an isolated project copy for a live export comparison.

The powered-turn probe reproduces a full-throttle launch followed by full
steering lock. It checks turn-in speed, applied steering, throttle and damage.
Both axial beams and torsion bars must survive. The completion record supplies
the native broken torsion-bar IDs, including bars that can fail independently
of their supporting beams.
Use a fresh output directory for each direction and repeat on the comparison
vehicle with the same inputs.

```powershell
python tools/probe-drive-execution.py MANIFEST --mode null --deterministic --scenario right_turn --powered-turn --profile PROFILE --output RIGHT_RUN
python tools/probe-drive-execution.py MANIFEST --mode null --deterministic --scenario left_turn --powered-turn --profile PROFILE --output LEFT_RUN
```

For front double wishbones with a translating rack, the following diagnostic
cross-checks the CAD wheel path using four wishbone lengths, one tie-rod
length and the measured hub height. At every sampled steering position it
checks that this solution agrees with the hinged-arm reference. It then
substitutes the measured rack endpoint, the four measured inboard pickups,
and both together. Compare the resulting toe and camber errors in both turns.
These substitutions help locate compliance. The original CAD path remains
the acceptance reference.

```powershell
python tools/diagnose-wishbone-pickups.py RIGHT_RUN --output right-pickups.json
```

### Steering compliance under a known wheel load

For a vehicle with front double wishbones and a translating rack, use the
suspended spindle fixture to measure the rack endpoint, outer tie joint, upper
and lower ball joints, and wheel axis under load. Select four chassis nodes in
front-left, front-right, rear-left, rear-right order. The paired supports must
share fore-aft and vertical coordinates. The suspension pickups remain free.

```powershell
python tools/probe-steering-load.py MANIFEST --profile PROFILE --output LOAD_RUN --supports FL_FRAME FR_FRAME RL_FRAME RR_FRAME --corner FR --steering 1 --travel-mm FL_MM FR_MM RL_MM RR_MM
python tools/analyze-steering-load.py LOAD_RUN --output load-metrics.json
```

`--travel-mm` gives each hub's vertical offset from its own CAD position.
Use offsets from the same baseline for both vehicles. Omitting this argument
holds the applied vertical forces constant and allows suspension travel.
The fixture applies signed lateral force at the CAD hub and a separate
force couple at the axle nodes. The measured forces determine all three
components of the applied moment. Each plateau records signed toe, camber,
tie tension, marker positions and settling drift. Use `--reverse-order` for
a fresh-session repeat and `--control` for a zero lateral-force and zero
steering-moment run at the same vertical condition.

To test whether responses to separate inputs add, record each individual
sweep first. At each pair of loads, predict toe as the sum of the two
single-input angles minus the common zero-load angle. Use `--combined` in a
fresh run at the same steering and hub heights to measure the prediction error.
For prescribed heights, the analysis also calculates a reference from the
suspension template and compiled tie-rod stiffness. It allows the rigid upright
to move as the tie rod stretches while preserving the four wishbone lengths
and hub height. It gives the toe change attributable to an elastic tie rod
with the other links idealized as rigid.

### Rough-ground response

To compare rough-ground response, drive both builds over the same eight rounded
crests in Small Grid. Each crest is 120 mm high and the spacing is 3 m.
The probe checks the collision surface with a raycast, controls only the pedals
and records the actual entry speed, maximum body tilt, broken beams and RMS
vertical speed over the recovery section. Use the same target on both builds.

```powershell
python tools/probe-drive-execution.py MANIFEST --mode null --physics-only --deterministic --whoops-speed 6 --profile PROFILE --output WHOOPS_RUN
```

The 9 m/s setting provides a longer run-up for the higher-speed comparison.
Speed control can move the chassis as the probe adds throttle or brakes.
For a passive comparison, add `--whoops-coast`. The probe selects neutral 3 m
before the course and verifies that the vehicle clears it with both pedals
released. Compare the measured entry and exit speeds in each run.
To drive the course under steady power, use `--whoops-throttle 0.25` to hold
quarter throttle in gear after the approach. Repeat with `--flat-control` to
use the same approach, inputs and distances on the original Small Grid surface.
Oscillation that persists on this flat control can be investigated separately
from the suspension response to a crest.

## Physics-rate vibration and single-node disturbances

A suspension settle leaves independently fastened panels largely unloaded.
Use the panel pull probe to apply a known force perpendicular to one exposed
collision vertex. Each panel gets a fresh vehicle. The recording includes
displacement relative to the chassis, recovery after release, internal beam
strain and the number of broken fastener beams. The applied force is specified
in newtons. The mouse grabber uses its own adjustable control law.

```powershell
python tools/probe-panel-pull.py BASELINE_MANIFEST --output BASELINE_RUN --force 10
python tools/probe-panel-pull.py CANDIDATE_MANIFEST --output CANDIDATE_RUN --match BASELINE_RUN/sites.json --force 10
```

For a slow drag and abrupt release, give both builds the same `--drag-m`.
A negative value reverses the direction. The virtual cursor moves relative
to the chassis for 2.25 s and holds for 0.25 s. Three native BeamNG springs
connect the selected node to fixed, noncolliding anchors in the private test
vehicle. The recorder sets the spring rest lengths from the cursor position.
BeamNG integrates the spring and damper loads, then the recorder disables all
three connections on release. The production package retains its original
nodes, mass and fasteners.

`--force` sets the limit on measured resultant load, in newtons. The test
stops if a physics step exceeds the limit. `native-grip.csv` records every
loaded and released step, including the individual axis loads, resultant,
cursor position and actual node position. The report records the measured
peak, the first observed bolt failures, rebound speed in the first 200 ms,
and the time verified at zero load after release. The node can move less
than the prescribed cursor travel. In the November 22, 2026 hood recording
(vehicle JBeam SHA-256 prefix `39a8098913e1`), a 0.45 m cursor movement
displaced the selected vertex 0.131 m under a peak 457 N.
It finished 1.1 mm from its starting chassis-relative position with every
panel and mount beam intact. This fixture exercises a repeatable drag. The
interactive mouse grabber has its own controls.

```powershell
python tools/probe-panel-pull.py BASELINE_MANIFEST --output DRAG_BASE --drag-m 0.45
python tools/probe-panel-pull.py CANDIDATE_MANIFEST --output DRAG_TEST --match DRAG_BASE/sites.json --drag-m 0.45
```

Add `--component "FR Toebox Pane"` to test one named part, or `--sites-only`
to inspect the chosen nodes without launching BeamNG. A matched comparison
chooses the nearest exposed vertex to the original location on each regenerated
mesh. Inspect the recorded location difference, peak displacement, residual
motion and fastener state. The recorder also tracks all vertices of the selected
collision surface. A best-fit rotation and translation remove motion of the
whole panel. The report gives the largest remaining shape error against the
compiled surface, the change from the shape immediately before loading, and
the residual change after release. These measurements distinguish a flexible
mount from a distortion of the panel itself. Checking the stiffness of a
particular laminate requires a separate physical reference.

For a formed panel, the probe also compares the collision surface with its
mirror image and tracks the signed volume of four widely spaced vertices.
If the volume reverses and the surface fits the reflected CAD geometry more
closely, the report gives the time of the first observed reversal and the
command fails. A panel can reverse and recover between the first and last
samples. A flat sheet has no measurable geometric handedness.

For a sudden release, capture individual physics steps with `--trace-window START END`
and run `python tools/analyze-panel-pull-trace.py RUN` on that panel's recording
directory. `panel_motion` reports the largest change in shape and the speed
at which the shape changed between consecutive steps. It also compares each
recorded node velocity with the panel's instantaneous translation and spin. At a recorded
beam-strain event, point fasteners report their endpoint separation in metres.
Axial fasteners report their change in length as a fraction of their original length.

Use `--most-compliant` to test each panel at the exposed vertex with the
largest predicted deflection under a normal load with its bolt centers held
fixed. The subsequent BeamNG test uses the actual mounts on the vehicle.
To retest another point from an earlier recording, pass
`--additional-sites FILE` with a sites JSON containing the relevant panel.
Each file adds another pull and release in the same game session. Inspect
`additional_pulls` in the results for the site match and shape recovery.

Add `--frequency-window 40 2 --frequency-targets --frequency-loads --frequency-velocities --frequency-wheels --frequency-carriers` to a steady-speed probe for a bounded 2 kHz capture. Run `tools/analyze-suspension-frequency.py RUN` to compare every recorded position with the CAD mechanism at measured travel and actuator target. This checks timestamp continuity, fresh physics positions, reference convergence and an intact speed hold. Ordinary driving spectra are not a measured force-input frequency response. Coherence uses at least three overlapping segments; a single segment would misleadingly report unity even for unrelated signals.

`tools/audit-node-force-balance.py RUN` checks recorded native force against mass times velocity increments with the separately established one-step timing convention. `tools/audit-upper-arm-force-response.py RUN` then decomposes sparse upper-arm deformation into transmitted force, inertia, gravity and moving-pivot contributions over the captured window. This explains an existing recording; it does not predict how tire contact forces will change after tuning. The carrier witness audit requires internally isolated witness nodes and is inapplicable when the generated upright has none.

For an unpinned disturbance on the ground:

```powershell
python tools/probe-node-perturbation.py MANIFEST --force 250 --corner FR --profile PROFILE --output RUN
python tools/analyze-node-perturbation.py RUN
```

Start with a zero-force control, then 250, 500 and 1000 N only while preceding recordings remain valid. This 18-second fixture keeps gravity, puts the gearbox in neutral and applies an alternating world-X force at 2 Hz to one outer axle node between seconds 6 and 10, fading in and out over 0.25 seconds. It preserves passive physics and geometry. The analysis rejects altered waveforms, missing/nonfinite telemetry and job identity mismatches. Recovery screening requires zero broken beams, no native instability message, upright orientation (`up_z > 0.5`) and peak relative node speed below 0.5 m/s after second 16. These are bounded numerical recovery checks, not physical suspension qualification or an emulation of the interactive grabber's displacement controller.

Run `python -m unittest discover -s tests -p test_suspension_frequency.py` and `python -m unittest discover -s tests -p test_node_perturbation.py` after changing these tools. Preserve reports and source hashes with each capture. Manufacturer spring/preload/stroke data, damper force-velocity curves and tire measurements remain necessary to judge physical accuracy; an explicit saved coefficient is not evidence that it was measured.
