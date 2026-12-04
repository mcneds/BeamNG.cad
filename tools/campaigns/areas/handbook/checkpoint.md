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

## Next review

Bring the reviewed expandable menus and first-vehicle navigation from the handbook branch containing `cab01e3` onto current main, checking all setup and companion paths against the current add-in. Embed the same fixture example at its button entries. Follow with the saved proxy and prepared hull, component previews, conditional inspectors, coilover diagram and host selections. The automation guide still needs the build-matched job interface, one repeatable sweep and external retrieval of the results. Keep development examples identified until the corresponding handbook and runtime are available together.
