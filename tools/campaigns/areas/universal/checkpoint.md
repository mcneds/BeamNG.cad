# Universal ingester

## Current decision

Use the standalone Windows workspace for prepared captures. The tree and 3D view select the same physical group. The shared camera panel accepts the highlighted component only after **Use selected component**. A side panel keeps picking available during edits and avoids the background desktop's modal dialog restriction.

## Next outcome

Pick named points in this workspace. Exercise both directions between the request tree and real 3D markers on the 36 Roadster suspension positions. Include coincident hub and shaft-end markers, a hidden owner and an unknown ID. Require explicit disambiguation and preserve each identity across view changes. Reject a design that silently binds by proximity or label. Follow with neutral STL and CSV intake. Live SolidWorks selection and associative refresh still need native checks.

## Evidence and resumption

The seat editor landed in [#157](https://github.com/mcneds/BeamNG.cad/pull/157) at `06d9ae80daa95ec5866862826757a7375c710a33`. Against that base the [standalone check](procedure.md#standalone-viewport) loaded 33 components, 62 bodies and 28,224 triangles. The frame highlighted all 16 bodies. The center hit `panel_floor`, disappeared on hide and returned on restore despite duplicate labels. A stale snapshot and a missing geometry binding were refused. Reopening the 400 mm accessory edit from child `01eff4c3028a62b10d4f60b6f20964c3ebe5d7da49acd4adab29c9b57554f762` and cancelling preserved the source. A separate background run drove the executable entry point through the camera panel and saved 650 mm. The packaged camera check again measured [0, 0, 0.25] m.

The add-in built with COM registration disabled. The [hull exporter](../../../documentation_campaign/Export-HullComparison.ps1) produced byte-identical PNGs and scene data on the base and candidate using the Roadster frame and a synthetic triangular OFF. The [software preview check](../../../Test-FramePreview.ps1) stopped at keyboard focus on both revisions. The background desktop denied focus even before the edit. A diagnostic run excluding that assertion passed the remaining checks. Verify input focus on an interactive desktop during native review. Offline results cover display and capture edits only.

At 09f6944385f4a5b5aa675446747f2664a7c85ac0, the [Roadster capture](../../../../tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip) has SHA-256 `9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`. The [inventory check](procedure.md#roadster-inventory) matches all 36 suspension requests to the selected templates. All 18 left-side coordinates reflect across X = 0. The full definition contains 70 coordinate entries at 66 distinct positions. Four outer halfshaft ends coincide with hubs. These observations justify testing explicit reuse and mirroring. They grant no binding or calibration authority.

Setup landed in [#155](https://github.com/mcneds/BeamNG.cad/pull/155) at `c331b6760fafd34c23ede85a1eaf1267ede27d04`. On this baseline the capture reader reported the camera disabled and derivation returned `unsupported_edit`. The [offline procedure](procedure.md#offline-seat-camera) exercises the new explicit edit, including Off, duplicate labels and refusals for stale snapshots, invalid heights and missing owners.

The Windows run used CPython 3.12.16, NumPy 2.3.5, SciPy 1.17.0 and Pillow 13.0.0. Parent snapshot `5f28f78c141517cad646f0b8d9cc9c3e5bd5e62c39bf7943000139add3728e29` and all extracted inputs remained unchanged. The packaged camera displacement was [0, 0, 0.25] m against [0, 0, 0.25] m with 0.000001 m absolute tolerance per axis. CI retains the measured positions and package digests in the Windows Roadster artifact. No native CAD, simulator or dynamics qualification was attempted.

Run `python tools/campaigns/campaign.py resume universal` from the repository root. Review the [host boundaries](procedure.md#offline-seat-camera) and the next acceptance check before expanding the shared UI.
