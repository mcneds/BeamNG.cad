# handbook

Maintain the verified CAD vehicle handbook

Next outcome: Land an independently verified handbook correction

Acceptance: Handbook verification and applicable reviewed source evidence pass

## First vehicle setup and controls

The User guides sidebar groups setup, assignments, calibration, packaging and verification under **Set up a CAD vehicle**. Existing bookmarks to [the first-vehicle guide](../../../../website/src/content/docs/start/first-vehicle.mdx) keep their public URL. Six panels on the opening page and nine chapter illustrations use the same compiled WinForms controls as the workspace reference.

On the synthetic assembly, compare the export from `tools/Export-HandbookWorkspace.ps1` with `website/src/handbook/workspace-menus.json`. All 18 panels matched the compiled add-in on base `22a1492`. The desktop comparison found zero CSS pixels of difference in button bounds and panel heights. All panels fit at 390 CSS pixels. The reference indexes 61 distinct controls in eight workspace sections. Additional conditional editors and host-owned command states still need their own examples.

## Main spring measurement

4 December 2026. The compiled add-in at shared base `65fcf67` showed the synthetic dual spring with `main_original` selected and the tender spring on the housing side. The callout highlights the main coil. In the native comparison dialog, `use-measured-values` changed the main spring fields from 64.750 to 68.000 mm mean diameter, 6.000 to 5.500 mm wire diameter, 8.500 to 7.375 turns, and left-hand to right-hand winding. The dialog returned the instruction to save the spring geometry settings. The input values are synthetic.

The exporter in `tools/documentation_campaign/Export-CoiloverMeasurement.ps1` accepts a compiled assembly path and an empty destination directory. Compare its two images, comparison rows and applied feedback with `website/public/assets/coilover-measurement/manifest.json`. The coilover guide uses the paired native views and tracks the contributing sources in the `coilover-measurement` evidence group.

The full coilover assignment test still stops at the assertion about the dual-spring reference labels and status visibility. The focused measurement check covers the selected callout, comparison and resulting fields. A SolidWorks selection from a real part and the restored button reference remain separate open checks.
