# Universal ingester

## Current decision

Keep raw locations independent of the references assigned to them. Review exact matches, reflection and reuse separately. Retain an explicit component order across serialization. Replacing a source releases every choice that depends on it.

## Next outcome

Require reviewed, mesh-bound mass properties for each body. Compare component mass, center and inertia and the frame mount plan with the sealed example. Verify that reordered sources retain calibration while a mass change or pickup move invalidates it. Calibrated production generation, cross-host comparisons and native checks remain open.

## Evidence and resumption

Neutral import landed in [#164](https://github.com/mcneds/BeamNG.cad/pull/164) at `8795d27a4182432e82cfa11c97d8a95dec28a549`. The [guided Windows check](procedure.md#guided-point-assignments) matched all 70 Roadster locations and physical owners in the pinned capture below. The complete list took one name-match action. The shorter list took three batch actions for 46 supplied points, 20 mirrors and four hub reuses. This removed 24 of 70 CSV rows (34.3%). The count excludes opening, inspecting and saving. An asymmetric right upper ball joint needed a 47th row and retained its 2 mm offset. A point named “measurement 42” required a manual pick.

Reversing the CSV kept 70 assignments. Moving the left front hub by 2 mm kept 66. Replacing the accessory mesh while those four choices were on hold kept 63. The controls blocked save until the hub and its dependents were reviewed. Clearing the same source also released its dependents. Missing selections, a foreign owner and mirroring without a declared plane were refused. No native applications were used.

Named-point picking landed in [#161](https://github.com/mcneds/BeamNG.cad/pull/161) at `7a6c2f5e2839c95bb583be2c39017ba2da803d40`. On that base the Windows [neutral check](procedure.md#neutral-import) rebuilt the synthetic Roadster from the recipe and compared it with capture SHA-256 `9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`. All vertices in 62 bodies across 33 occurrences and all 70 named locations matched exactly in vehicle coordinates. The ordered front axle resolved to [1, 0, 0]. Moving the source directory preserved inspection. The controls kept coincident IDs distinct and raw points independent of component visibility. The existing prepared workspace check reproduced the seat edit and all four coincident pairs.

Reversing the CSV produced an empty difference. A 2 mm pickup move and one changed accessory STL reported exactly those two identities. Losing an axis endpoint refused the revision and preserved the saved bytes. The rotated millimetre test checked the origin and direction. Ambiguous names, an ambiguous occurrence, invalid directions, a nonfinite point and truncated mesh all failed before publication.

Review reproduced a Windows reopen failure for an axis named `__type`. The Windows serializer reserves that name. The launcher now sends the viewer only the scene fields it consumes. The neutral check reopened both ordered axes with their original directions and exercised the controls with that name present in the project.

The viewport landed in [#159](https://github.com/mcneds/BeamNG.cad/pull/159) at `2c576786e16e7d69e86009a565508a3d97e0d124`. On that base the [Windows STA check](procedure.md#standalone-viewport) exercised all 70 Roadster references at 66 positions. The selected catalog accounted for 36 suspension locations, the shafts for 12 endpoints and the fixed groups for 22 mounts. All four coincident pairs required a choice. Hiding a marker preserved its body. Hiding its owner removed the point from both views. Highlighted pixels and picks followed orbit, zoom and resize. A visual-only wheel and a foreign shaft failed ownership checks. Removing a hub from a separate re-pinned copy preserved the 33 groups with a warning and no markers. The camera edit produced the same child snapshot as before.

Review found that omitting a legacy halfshaft or using a foreign fastener parent could leave a partial point overlay. The [Windows STA check](procedure.md#named-points) also exercises a missing halfshaft, a missing halfshaft table and invalid fastener parents. Each preserves the complete verified mesh with a warning and an empty overlay.

The registration-disabled add-in build and project-map checks passed. Both preview PNGs and the scene data matched the base byte for byte in the same hull export comparison below. These offline results cover display selection. Live input focus, native refresh and vehicle physics are open checks.

The seat editor landed in [#157](https://github.com/mcneds/BeamNG.cad/pull/157) at `06d9ae80daa95ec5866862826757a7375c710a33`. Against that base the [standalone check](procedure.md#standalone-viewport) loaded 33 components, 62 bodies and 28,224 triangles. The frame highlighted all 16 bodies. The center hit `panel_floor`, disappeared on hide and returned on restore despite duplicate labels. A stale snapshot and a missing geometry binding were refused. Reopening the 400 mm accessory edit from child `01eff4c3028a62b10d4f60b6f20964c3ebe5d7da49acd4adab29c9b57554f762` and cancelling preserved the source. A separate background run drove the executable entry point through the camera panel and saved 650 mm. The packaged camera check again measured [0, 0, 0.25] m.

The add-in built with COM registration disabled. The [hull exporter](../../../documentation_campaign/Export-HullComparison.ps1) produced byte-identical PNGs and scene data on the base and candidate using the Roadster frame and a synthetic triangular OFF. The [software preview check](../../../Test-FramePreview.ps1) stopped at keyboard focus on both revisions. The background desktop denied focus even before the edit. A diagnostic run excluding that assertion passed the remaining checks. Verify input focus on an interactive desktop during native review. Offline results cover display and capture edits only.

At 09f6944385f4a5b5aa675446747f2664a7c85ac0, the [Roadster capture](../../../../tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip) has SHA-256 `9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`. The [inventory check](procedure.md#roadster-inventory) matches all 36 suspension requests to the selected templates. All 18 left-side coordinates reflect across X = 0. The full definition contains 70 coordinate entries at 66 distinct positions. Four outer halfshaft ends coincide with hubs. These observations justify testing explicit reuse and mirroring. They grant no binding or calibration authority.

Setup landed in [#155](https://github.com/mcneds/BeamNG.cad/pull/155) at `c331b6760fafd34c23ede85a1eaf1267ede27d04`. On this baseline the capture reader reported the camera disabled and derivation returned `unsupported_edit`. The [offline procedure](procedure.md#offline-seat-camera) exercises the new explicit edit, including Off, duplicate labels and refusals for stale snapshots, invalid heights and missing owners.

The Windows run used CPython 3.12.16, NumPy 2.3.5, SciPy 1.17.0 and Pillow 13.0.0. Parent snapshot `5f28f78c141517cad646f0b8d9cc9c3e5bd5e62c39bf7943000139add3728e29` and all extracted inputs remained unchanged. The packaged camera displacement was [0, 0, 0.25] m against [0, 0, 0.25] m with 0.000001 m absolute tolerance per axis. CI retains the measured positions and package digests in the Windows Roadster artifact. No native CAD, simulator or dynamics qualification was attempted.

Run `python tools/campaigns/campaign.py resume universal` from the repository root. Review the [host boundaries](procedure.md#offline-seat-camera) and the next acceptance check before expanding the shared UI.
