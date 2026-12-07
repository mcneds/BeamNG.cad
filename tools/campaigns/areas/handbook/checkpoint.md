# handbook

Maintain the verified CAD vehicle handbook

Next outcome: Land an independently verified handbook correction

Acceptance: Handbook verification and applicable reviewed source evidence pass

## First vehicle setup and controls

The User guides sidebar groups setup, assignments, calibration, packaging and verification under **Set up a CAD vehicle**. Existing bookmarks to [the first-vehicle guide](../../../../website/src/content/docs/start/first-vehicle.mdx) keep their public URL. Six panels on the opening page and nine chapter illustrations use the same compiled WinForms controls as the workspace reference.

On the synthetic assembly, compare the export from `tools/Export-HandbookWorkspace.ps1` with `website/src/handbook/workspace-menus.json`. All 18 panels matched the compiled add-in on base `22a1492`. The desktop comparison found zero CSS pixels of difference in button bounds and panel heights. All panels fit at 390 CSS pixels. The reference indexes 61 distinct controls in eight workspace sections. Additional conditional editors and host-owned command states still need their own examples.

## Fixture review, 4 December 2026

The source is the saved `primary-calibration-af` generation of the synthetic MVP. Its physical graph SHA-256 is `ab873bac20dfef939ab39f265e8d4c3b734599760aeca82531b7403cb4f35755`. The saved review SHA-256 is `a80c4e16cde9fbc3e9a994c297f2a051a39725b31d679d380cee7c5e91253920`. The compiled fixture editor opened **Flex loads** with four fixed nodes and two loads of (0, 0, -0.5). The camera comparison uses the six highlighted node coordinates returned by the native canvas after painting. The native still is the static fallback in the [calibration guide](../../../../website/src/content/docs/guides/calibration.mdx).

To reproduce, build the add-in with COM registration disabled. Run `tools/documentation_campaign/Export-FixtureReview.ps1` in Windows PowerShell STA with the build directory, saved generation and a fresh destination. Run `python tools/documentation_campaign/check-fixture-review.py GENERATION DESTINATION` to compare the saved graph, native state and published extract. From `website/`, run `node scripts/doc-evidence.mjs --strict --group=fixture-review` to check the figure fingerprints. Changing the native editor fingerprint flagged that source in this group.

## Main spring measurement

4 December 2026. The compiled add-in at shared base `65fcf67` showed the synthetic dual spring with `main_original` selected and the tender spring on the housing side. The callout highlights the main coil. In the native comparison dialog, `use-measured-values` changed the main spring fields from 64.750 to 68.000 mm mean diameter, 6.000 to 5.500 mm wire diameter, 8.500 to 7.375 turns, and left-hand to right-hand winding. The dialog returned the instruction to save the spring geometry settings. The input values are synthetic.

The exporter in `tools/documentation_campaign/Export-CoiloverMeasurement.ps1` accepts a compiled assembly path and an empty destination directory. Compare its two images, comparison rows and applied feedback with `website/public/assets/coilover-measurement/manifest.json`. The coilover guide uses the paired native views and tracks the contributing sources in the `coilover-measurement` evidence group.

The historical full coilover assignment run stopped at the combined dual-spring reference-label and status-visibility assertion. Its expected crossover-datum labels differ from the current separator-datum labels, so that failure does not establish a separate visibility defect. The focused measurement check covers the selected callout, comparison and resulting fields. A SolidWorks selection from a real part and the restored button reference remain separate open checks.

7 December 2026 integration: all six native source files tracked by `coilover-measurement` are unchanged from the reviewed capture, and both published image digests still match the manifest. The existing capture and its date remain intact. The Windows `add-in` job now runs `tools/documentation_campaign/Test-CoiloverMeasurementDestination.ps1` against a disposable nonempty destination: it requires the specific rejection, verifies the names and hashes of all four existing output files, and checks that no lock or additional output remains. This guard check does not capture native UI or qualify a real SolidWorks selection.

## Next review

Extend the compiled menu capture for the fixture editor. The current workspace reference omits `review-fixtures` and `approve-orientation-and-fixtures`. Add those entries and reuse the saved flex case there. Follow with the saved proxy and prepared hull, component previews, conditional inspectors and host selections. The [coilover guide](../../../../website/src/content/docs/guides/coilovers.mdx) now includes the synthetic main-spring diagram and measurement comparison. A selection from a real SolidWorks part and the restored button reference remain open checks. The automation guide still needs the build-matched job interface, one repeatable sweep and external retrieval of the results. Keep development examples identified until the corresponding handbook and runtime are available together.
