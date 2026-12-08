# architecture

Enforce engineering invariants in production boundaries, verify them independently and route contributors to their owners.

## Frame report ownership — December 7, 2026

The public quick-check path accepted a study containing another report's mass and stiffness targets. A synthetic reproduction on `7d64402` returned `quick_passed` for a 20 kg target while the selected calibration's report specified 10 kg. The runtime readings were simulated; generation and artifact checks used the actual worker code.

`frame_harness.generation.load_calibration_report` now issues the verified pairing used by quick checks, calibration resume, visual review, qualified export and frame packaging. New artifacts pin `report_sha256`. Historical v1 artifacts require their original study's artifact pin and matching report contents. The study's selected case, source hashes and reference configuration must also match. Packaging copies verified report bytes and rechecks them before committing its receipt.

The same reproduction now refuses the foreign candidate before a runtime session or pass receipt. Regression fixtures cover matching and foreign reports, malformed inputs, historical studies, changed files, state mismatches and refusal before writes. `tools/Test-CalibrationReportBinding.py` compares actual source and bundled worker processes on matching and mismatched synthetic evidence; Windows CI runs it against the compiled add-in output.

This slice addresses report ownership in the published workflows. The archived `fixture_jobs.py` API still needs integration through #60 and must use this reader when restored. The other #58 families and the broader recording-to-qualification boundary remain open.

## Current decision

The recovered source milestone starts from consolidated API revision `4a1d4f630a7b31f87e03b6fe63833dcf20c2dd6e`. Its current native owners, capture/project identity, stale-save checks, verified job requests and strict receipt guards are retained. The source change binds Components Capture to its generated `component.captureMountPoints` factory and restores the [engineering admission audit](audit.md).

The audit registers current operations, executable workers, saved CLR records and owner-issued operation factories. Its [scenario inventory](scenarios.json) identifies owners and refusal fixtures; it is not a native acceptance matrix. Components Capture is the only migrated registered-action surface. The remaining typed command catalog is a separate outcome that must preserve all current seat, brake, strap, companion and project controls.

The combined integration also includes reviewed delivery inspection, saved-project opening and linked companion opening. Their three public operation IDs and closed Open factories are registered in the existing package-build and saved-project families. The profiler route maps to development-tools; historical measurement and native receipt metadata remain unchanged.

The design is recovered from `1a5f246`, `e6a17d9`, `05df4aa`, `4699ac1` and `68d78c2`, reviewed against the current owners. The original setup at `8a255f1` lacked the API and handbook prerequisites. Consolidated revision `4a1d4f6` supplies those prerequisites and stronger later guards; the recovery does not replay their older implementations.

## Verification boundary

The source admission check and focused portable engineering/button checks pass locally. Compiled session visibility and registered-button behavior are prepared for Windows CI. No native SolidWorks or BeamNG run was performed for this recovery, and historical receipt bytes and dated native evidence remain unchanged.

Normal Windows add-in builds generate the factory and inspect the resulting DLL. The compiled contributor fixture must accept a closed owner-issued session and reject an openly constructed writable session. The managed button-handbook fixture must preserve the registered Capture callback and handbook identity when its caption changes. Existing workspace, native panel and handbook browser checks remain required.

## Next outcome

Complete independent source review and the protected Windows checks on the final integrated revision before landing this source milestone. Rerun the combined inventory against the final DLL so the delivery and saved-opening receipts and linked companion factory are checked with the other owner-issued factories.

Then select the next real command surface for typed registration. Retain its current controls and help anchors, prepare refusal and compatibility fixtures, and keep native evidence distinct from source construction checks. Native datum ownership, coilover replacement, template selection, selected-calibration binding and physical strap qualification retain their separate owners and evidence decisions.
