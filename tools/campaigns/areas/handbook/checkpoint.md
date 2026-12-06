# handbook

Maintain the verified CAD vehicle handbook

Next outcome: Land an independently verified handbook correction

Acceptance: Handbook verification and applicable reviewed source evidence pass

## First vehicle setup and controls

The User guides sidebar groups setup, assignments, calibration, packaging and verification under **Set up a CAD vehicle**. Existing bookmarks to [the first-vehicle guide](../../../../website/src/content/docs/start/first-vehicle.mdx) keep their public URL. Six panels on the opening page and nine chapter illustrations use the same compiled WinForms controls as the workspace reference.

On the synthetic assembly, compare the export from `tools/Export-HandbookWorkspace.ps1` with `website/src/handbook/workspace-menus.json`. All 18 panels matched the compiled add-in on base `22a1492`. The desktop comparison found zero CSS pixels of difference in button bounds and panel heights. All panels fit at 390 CSS pixels. The reference indexes 61 distinct controls in eight workspace sections. Additional conditional editors and host-owned command states still need their own examples.
