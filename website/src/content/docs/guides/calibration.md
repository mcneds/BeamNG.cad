---
title: "Calibrate a CAD frame"
description: "Calibrate a CAD frame — beamng.cad documentation."
sidebar:
  order: 10
---

Calibration fits a generated graph to **that generation's** independent CAD-derived frame reference. Start with a saved frame assignment, supported solid members, captured materials and reviewed mounting plan.

## Capture material inputs

1. Open **Materials** and choose **Frame and welded panels**. Review the
   assignment and status for each body. Body assignments take precedence over
   inherited part materials.
2. Correct missing density, elastic/shear moduli, Poisson ratio and required
   strength properties in the SolidWorks material library.
3. Select the relevant body rows and click **Assign material…**. Review the
   assignment scope, choose a material and click **Apply**. For welded sheets,
   resolve any thickness issue through **Set sheet thickness…**. See
   [SolidWorks materials](/guides/components/#solidworks-materials).
4. Save changed CAD normally. Assignment operates on shared part/configuration definitions, so other instances of that definition share the change.
5. Refresh and prepare again after changes. Export reads material data; it does not silently assign a fallback material.

Cancellation reports confirmed and remaining bodies. An in-flight native SolidWorks call cannot be interrupted safely.

## Review the generation

Prepare the frame and inspect its orange hull. Choose **Accept hull for
vehicle** to include the reviewed mounting plan or **Accept hull for frame
only** to calibrate the frame on its own. Review the orientation arrows, fixed
nodes, load nodes and load fractions, then click **Approve orientation and
fixtures**.

The current workflow uses SolidWorks-to-BeamNG mapping `(x, y, z) → (x, -z, y)`.
Approve the fixtures for each generation. For a vehicle generation, include
suspension pivots, carriers and release mounts before calibration.

When carrying fixtures forward, check the flex, torsion and cut selections in
the new preview. Matching frame nodes retain their load fractions. The
generator rebuilds local mount loads at the current mounting points, so adding
or removing a bolt preserves the reviewed global loads when those frame nodes
still match.

## Fit and package

Choose **Calibrate CAD frame**. New native exports use the **solidworks-assigned** case, preserving per-body materials. Inspect geometry/reference audit failures and fit residuals rather than substituting archived Mochi targets.

The Frame status shows the current phase, time spent in that phase and time
since its last update. Open **Task details** for timestamped milestones and
fit checkpoints. Stiffness fit counters show iterations used and the
iteration limit. The solver can finish before reaching that limit.

Use **Package calibrated mod** after offline checks pass. The generation retains its source snapshot, review, study and test folders. Packaging checks the unchanged graph and provenance and excludes test fixture pins.

A change to geometry, materials, fixtures, mounting topology or sealed implementation requires a fresh generation. **Open generation...** resumes an unchanged saved study.

## Verify separately

Run **Verify in BeamNG** against an isolated harness profile. [Quick and Full](/guides/verification/) test different scopes. Numerical calibration, completed recordings and rendered physical qualification remain separate statuses.

Generations with welded panels use Quick verification and are packaged with
an elastic-only qualification. The reference covers elastic deflection and
the panel mass and inertia. Weld fracture, panel yield, and buckling are outside
that qualification. The standard JBeam still contains finite yield and break
forces for frame beams, including the braces that carry loads from mounting
points. The generator estimates these forces from the material and the volume
assigned to each beam. For internal supports, it also checks how much force
each suspension joint fixture transfers through the fitted graph when the CAD
tube model reaches its estimated first yield. This sets a lower bound on the
support capacity and preserves its yield-to-ultimate ratio. The calibration
report lists the fixture cases and the number of elements raised. Earlier
frame receipts retain their original capacities. Use the [fastener verification recording](/guides/verification/#check-detachable-fasteners)
to identify which connection failed first. Use fresh frame preparation when
changing a welded panel.

An assembled vehicle can use a reviewed vehicle calibration record with a
frame tear extension ratio. Its normal, breakable chassis links retain their
fitted spring, damping and onset of permanent deformation. A compressed
link can shorten plastically. During a slow pull, the link's rest length
can grow by up to the reviewed ratio. Its additional travel before tearing
is the larger of that ratio and its original elastic extension at the tensile
force estimate. Limiting both prevents a yielding link from stretching
indefinitely. A separate force limit still applies. The
vehicle manifest records the ratio and how many links use it. Fasteners retain
their own release settings. The ratio describes the generated frame graph.
Establishing the rupture behaviour of a real tube or weld requires physical
measurements.

A reviewed vehicle calibration with frame tearing can declare
`frame_fracture_paths`. Each entry names an `id`, a source frame `body_id`,
one `trigger` node pair, the `followers` node pairs and the affected
`torsionbars` as ordered sets of four nodes. Use frame-local node names.
The trigger can release the native break group. A follower can fail on its
own without releasing the group. Breaking a consecutive support edge also
releases its torsion bar. The builder checks the declared angular dependencies
against the assembled graph before writing the group.

Select the paths using physical ownership and a damaged-state load case.
Apply the same supports and load vectors to the intact and cut CAD references,
then compare the change in compliance with the corresponding JBeam cut.
The reference configuration accepts a `frame_member_cuts` map. Give each cut
a `body_id`, the two reference element endpoints in `endpoints_m`, and a
`fixtures` list of intact reference case names. The calibration study records
intact and cut compliance and the fractional stiffness loss for each case.
The cut removes that span's elastic contribution with the original weld and
panel load transfers in place.

With `study_member_stiffness` enabled, the study also fits positive axial and
angular springs to the elastic response of each CAD span. It records the number
of spring rows released for each requested cut and predicts the change in
fixture stiffness with rigid weld cross sections. The reported values describe
a small-displacement calculation. Predicting failure force and vehicle behavior
after a break requires separate measurements.

A line crossing the tube section or a flexbody bound to a tube does not by
itself establish which member supplied a numerical brace's stiffness.

A vehicle calibration can also list individual angular braces and supply
rotations for yielding and breaking. For each listed brace, the worker
multiplies its fitted angular stiffness by the respective rotation to obtain
the two native torque limits. This lets a highly distorted mechanism shed
its numerical reinforcement during impact. The two rotations describe a
simulation setting. Measuring the real part's failure torque requires a
separate test.

A version 4 vehicle calibration also specifies `steering.front_damper_release`.
Its `spring_nm_per_rad` gives each front pivot damper a small elastic response.
The native bar breaks when the elastic torque reaches this stiffness times
`break_rotation_rad`. Choose that rotation using recorded steering and
suspension travel, then check it in a deformed vehicle. The worker reduces
the damping on the same bar to preserve its contribution to the assembled
timestep screen. The vehicle manifest records the affected row count, torque
and damping reduction. A crash recording can identify released bars by
matching `broken_torsions` in the completion record to IDs in `compiled.json`.

To apply a reviewed suspension pickup calibration to a completed vehicle, choose **Build pickup revision from ZIP…** on the Build tab. Select the original vehicle ZIP and its matching pickup revision JSON when prompted. The worker checks the source archive hash, locates both suspension mounts and checks that the specified supports still form the reviewed beam paths. It writes the revised mod, calibration and receipt to a fresh output directory. A different archive or a changed support layout requires a new review.

If a frame cannot match its reference within its numerical resolution, report that mismatch. Increasing a numerical frequency target does not supply missing material data or establish real stiffness.

Read [Frame generation and calibration](/concepts/calibration/) for the fitting model and [Files and receipts](/reference/files/) for the saved artifacts.

