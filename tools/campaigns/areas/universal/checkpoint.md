# Universal ingester

## Current decision

The shared seat-camera fields work on the sealed Roadster without SolidWorks. Saving and reopening at 400 mm and 650 mm moved the packaged camera up exactly 250 mm with no lateral displacement. Keep the shared control and move on to component selection in the standalone 3D workspace.

## Next outcome

Load the prepared Roadster in an interop-free Windows executable. Select, hide and highlight components by stable ID in both the tree and viewport, then open the same seat editor. Verify all 33 components and 62 STL files, a duplicate display name and a missing owner. Preserve the native add-in selection path. Raw import remains a later check.

## Evidence and resumption

At 09f6944385f4a5b5aa675446747f2664a7c85ac0, the [Roadster capture](../../../../tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip) has SHA-256 `9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`. The [inventory check](procedure.md#roadster-inventory) matches all 36 suspension requests to the selected templates. All 18 left-side coordinates reflect across X = 0. The full definition contains 70 coordinate entries at 66 distinct positions. Four outer halfshaft ends coincide with hubs. These observations justify testing explicit reuse and mirroring. They grant no binding or calibration authority.

Setup landed in [#155](https://github.com/mcneds/BeamNG.cad/pull/155) at `c331b6760fafd34c23ede85a1eaf1267ede27d04`. On this baseline the capture reader reported the camera disabled and derivation returned `unsupported_edit`. The [offline procedure](procedure.md#offline-seat-camera) exercises the new explicit edit, including Off, duplicate labels and refusals for stale snapshots, invalid heights and missing owners.

The Windows run used CPython 3.12.16, NumPy 2.3.5, SciPy 1.17.0 and Pillow 13.0.0. Parent snapshot `5f28f78c141517cad646f0b8d9cc9c3e5bd5e62c39bf7943000139add3728e29` and all extracted inputs remained unchanged. The packaged camera displacement was [0, 0, 0.25] m against [0, 0, 0.25] m with 0.000001 m absolute tolerance per axis. CI retains the measured positions and package digests in the Windows Roadster artifact. No native CAD, simulator or dynamics qualification was attempted.

Run `python tools/campaigns/campaign.py resume universal` from the repository root. Review the [host boundaries](procedure.md#offline-seat-camera) and the next acceptance check before expanding the shared UI.
