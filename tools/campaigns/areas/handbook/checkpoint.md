# handbook

Maintain the verified CAD vehicle handbook

Next outcome: Land an independently verified handbook correction

Acceptance: Handbook verification and applicable reviewed source evidence pass

## Main spring measurement

4 December 2026. The compiled add-in at shared base `65fcf67` showed the synthetic dual spring with `main_original` selected and the tender spring on the housing side. The callout highlights the main coil. In the native comparison dialog, `use-measured-values` changed the main spring fields from 64.750 to 68.000 mm mean diameter, 6.000 to 5.500 mm wire diameter, 8.500 to 7.375 turns, and left-hand to right-hand winding. The dialog returned the instruction to save the spring geometry settings. The input values are synthetic.

The exporter in `tools/documentation_campaign/Export-CoiloverMeasurement.ps1` accepts a compiled assembly path and an empty destination directory. Compare its two images, comparison rows and applied feedback with `website/public/assets/coilover-measurement/manifest.json`. The coilover guide uses the paired native views and tracks the contributing sources in the `coilover-measurement` evidence group.

The full coilover assignment test still stops at the assertion about the dual-spring reference labels and status visibility. The focused measurement check covers the selected callout, comparison and resulting fields. A SolidWorks selection from a real part and the restored button reference remain separate open checks.
