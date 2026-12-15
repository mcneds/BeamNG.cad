---
title: "Portable vehicle benchmark"
description: "Regenerate an analytic engineering vehicle without SolidWorks, BeamNG or private vehicle data."
sidebar:
  order: 7
---

Use **Analytic Roadster v1** as a public engineering development fixture for
application logic, configuration editors, automation and generation tests. Its
capture includes component geometry and properties, resolved template hardpoints
and joints, engineering settings, frame calibration and expected numerical
outputs.

The verified workflow inspects and regenerates these inputs without a running
CAD or simulation application. Connecting the complete capture to representative
application editors is tracked in
[#105](https://github.com/mcneds/BeamNG.cad/issues/105); live CAD operations
still require SolidWorks. Roadster simulation response characterization is
tracked separately in [#103](https://github.com/mcneds/BeamNG.cad/issues/103).

Start with the [reproduction instructions](https://github.com/mcneds/BeamNG.cad/tree/main/tools/benchmarks)
and [versioned fixture](https://github.com/mcneds/BeamNG.cad/tree/main/tests/fixtures/benchmarks/analytic-roadster-v1).
The current checkout has one required workflow check. A separate command
reproduces the historical generator revision and numerical environment.

## What contributors can check

| Check | Reference |
| --- | --- |
| Primitive mass, centre of mass and inertia | Closed-form tubes, cylinders, boxes and sheets, summed with the parallel-axis theorem. |
| Static axle balance | Source assembly on level ground with no acceleration. |
| Elastic member response | One isolated homogeneous tube with ideal supports. |
| Ideal steering geometry | Bicycle/Ackermann calculation, separate from the finite-link steering mechanism. |
| Frame generation | Accepted calibration receipt from the normal preparation and calibration workers. |
| Complete vehicle generation | Pinned graph, mass accounting and every packaged file's bytes. |
| Portability | A second build from relocated inputs, with original staging removed and original-root reads rejected. |
| Offline engineering edits | Inspection, production preflight, three distinct ratios, repeatable capture derivation and invalid-input refusals. |
| Shipped Python workers | Source and registered sidecars agree with source-checkout reads denied in the staged build. |

The source assembly contains 33 components and has an analytic mass of
227.315026 kg. The pinned generator adds 90.821057 kg of numerical support
mass, producing 318.136083 kg dry mass. The generated definition has
239 explicit nodes, 2,876 beams, 4 wheels and 62 joints.

**Use the source mass only for the source assembly's analytical checks.**
Comparisons involving the generated vehicle must account for its added mass
and distribution. The benchmark exposes that difference for investigation;
its package remains diagnostic and has no simulator recording.

## Read the result

The workflow requires matching physics and package entry contents among ordinary
source, relocated and staged baselines. Ordinary ZIP headers contain timestamps,
so complete ZIP hashes can differ while the payload is identical. The saved
receipt keeps both raw hashes and the individual payload hashes.

An explicit `--device rearReduction --ratio 8` request creates a revision-marked
variant even at the baseline's 8:1 ratio. Its recorded override and revision
observer change the build identity while the compiled ratio stays the same.
The check compares repeated explicit 8:1 variants with each other, requiring
identical revisions, physics, package entries and raw ZIP bytes.

The [analytic expectations](https://github.com/mcneds/BeamNG.cad/blob/main/tests/fixtures/benchmarks/analytic-roadster-v1/analytic-expectations.json)
and [generated baseline receipt](https://github.com/mcneds/BeamNG.cad/blob/main/tests/fixtures/benchmarks/analytic-roadster-v1/golden.json)
record the numerical values and their scope. Assigned steel properties and
primitive geometry are synthetic inputs. Tire forces, damper response,
handling and physical failure have not been qualified. The saved frame fit
passes its numerical acceptance checks; its local mount reference remains
unqualified.

Windows and Linux run the same workflow with CPython 3.12.16. The check
identifies the numerical libraries and BLAS kernel before building. An unknown
environment fails. Each approved environment must reproduce its own exact
package entries and physics checksums on repeated and relocated builds.

The [original integration receipt](https://github.com/mcneds/BeamNG.cad/blob/main/tools/benchmarks/current-baseline.json)
records a one-ULP change in the source-mass sum. The Linux SkylakeX build
matches all 41 historical entries. The [producer references](https://github.com/mcneds/BeamNG.cad/blob/main/tools/benchmarks/producer-references.json)
for Linux Haswell and Windows Haswell (builds 19045 and 26100) each pin a distinct main JBeam. Their
other 40 entries retain the original hashes. The [reproduction guide](https://github.com/mcneds/BeamNG.cad/tree/main/tools/benchmarks#numerical-producer-and-mismatch-evidence)
explains the measured numerical differences and the limits of these checks.

When changing the generator, retain the previous receipt and report which
numerical properties changed. When changing the fixture, create a new
version with its own recipe, capture identity and expectations.

## Physical evidence

A physical benchmark also needs configuration-matched measurements. Keep
measurements, reported results, design targets, CAD-derived values, fitted
parameters and assumptions distinguishable in its evidence table. Record the
source revision, exact cells/pages or recording intervals, units, processing,
repeatability and uncertainty beside each value.

Identify drivetrain state, payload, springs and dampers, steering calibration,
tires and pressure, surface and test conditions before comparing runs.
Unknown inputs remain open gaps. A timing table is not a continuous
acceleration measurement, and handwheel travel is not a road-wheel calibration.
See [vehicle verification](/guides/verification/) and the
[Mochi physical-reference work](https://github.com/mcneds/BeamNG.cad/issues/52).

## Asset use

This benchmark has a [separate GPL-3.0-or-later asset grant](https://github.com/mcneds/BeamNG.cad/blob/main/tests/fixtures/benchmarks/analytic-roadster-v1/LICENSE.txt).
Keep its notices and the licenses for copied runtime code when distributing
the generated package. It contains no team CAD, Mochi measurements or
third-party vehicle geometry. The grant does not change rights to other
repository assets.
