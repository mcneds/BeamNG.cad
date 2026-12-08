# architecture

Enforce engineering invariants in production boundaries, verify them independently and route contributors to their owners.

## Offline integration — December 8, 2026

[Issue #58](https://github.com/mcneds/BeamNG.cad/issues/58) is integrated for protected review through [PR #80](https://github.com/mcneds/BeamNG.cad/pull/80), against public main `08b460ebb29cf1470d01eb04deccc8d309c26900`. The integration retains #97’s current ownership/scoring implementation and #99’s reservation and owner-thread protections. The recovered series was compared by boundary and caller, rather than applied wholesale. The final refresh also retains #87’s storage tests and documentation; that main change does not alter production code.

The report reader from #80 is shared by the restored fixture API and existing calibration callers. Full frame export and packaging now share qualification admission; their measurement, instrument and cut-design decisions reuse the existing criteria. New vehicle recording credit and qualification require the original scored evidence. Native edits stage complete changes and preserve existing state on refusal; template intake reaches the current production callers before readiness or generation.

The [audit](audit.md) and [scenario inventory](scenarios.json) retain all 24 routes, 26 families, 55 operations, 20 executable workers, 75 saved CLR types and nine declared operation factories. Components Capture remains the migrated registered-action surface; this work does not claim a whole-UI typed-command migration.

## Recovery and evidence

The [original handoff](https://github.com/mcneds/BeamNG.cad/issues/58#issuecomment-7496471205) was recovered with its six ordered patches, thin bundle and complete changed files. All 56 manifest hashes match. Replaying the series on `671050e4b771cd66cf177aa6fe7a185bd3338dd7` reproduces reviewed tree `3bea201bd695d142af3ecf424a84b0dbe0e55169`. The original 133 passing focused tests and two Windows skips remain historical evidence.

[offline-evidence.json](offline-evidence.json) pins the recovered commits, integrated source trees, current test results and log digests. The source implementation is `c7de48d514ea88ecaf193abd8670b99b0e2869b2`; its tree matches the locally tested integration.

| Current offline evidence | Result |
| --- | --- |
| Full suite before the frame-publication repair and final main refresh | 1,140 tests: 1,132 passed, eight skipped; five Windows-only checks and three unavailable Lua/LuaJIT replays |
| Combined focused suite including the final frame repair | 199 tests: 198 passed, one Windows-only compiled-inspector skip |
| Independent ten-case recording client on current main / integrated implementation | Three refusals / ten refusals; invalid evidence earns no new credit, failed completed scores remain unqualified |
| Current-main storage regressions | Eight tests passed after retaining #87 |
| Source-linked managed owners | 50 coilover/mount checks plus catalog defaults, eight refusals, preserved state and detached plan checks |
| Actual net472 compilation | Zero errors, 55 warnings; registration and native launch disabled |
| Runtime copy inventory | All 178 bundled sidecars match source SHA-256 values |
| Actual source/bundle calibration worker | 16 subprocesses: direct and historical report pairing, foreign report and unsupported qualification refusal, valid synthetic compact controls; inputs unchanged |
| Actual source/bundle template worker | 16 paired cases / 32 CLI invocations: two valid controls and 14 refusals; inputs and prior outputs preserved |
| Historical compatibility review | All 39 completed rows in the archived `4130-complete-20261004` study satisfy the applicable field shapes; this does not newly qualify that study |

Windows compilation, compiled architecture/WinForms/refusal/reservation fixtures, bundled-worker checks and all required CI remain protected integration gates. Use PR #80’s exact base/head record for the current run URLs and independent review receipt. A successful source fixture or compilation does not establish native authoring qualification.

## Earlier report milestone — December 7, 2026

The [earlier checkpoint](https://github.com/mcneds/BeamNG.cad/blob/fccc474f726cded827ba1821cfdcf91e80c92246/tools/campaigns/areas/architecture/checkpoint.md) records the synthetic `7d64402` reproduction: quick verification accepted a substituted 20 kg target although the selected calibration specified 10 kg. PR #80 introduced the shared report owner and historical study pairing. That reader is retained; this integration completes the fixture and recording-to-qualification work left open in that dated account.

## Shared integration handoff

The portable delta in [PR #86](https://github.com/mcneds/BeamNG.cad/pull/86), head `df4468da9958cf20a7beff20e89304fcbf802255`, was overlaid in isolation using its original base `17b964561e88daaeb862c493f03d0091c8228993`. All 42 focused compatibility tests pass after adapting only its synthetic calibration/report fixture. Valid relocated captures reach readiness; consistently rehashed invalid choices, roles and device endpoints refuse before readiness or output. Keep `template_input(..., packaging=True)`, `as_tuple()` and `mount_plan()` before `validate_only` returns.

The portable owner still needs that fixture binding, registration of `capture.derive`, `capture.relocate` and `capture.validate`, and review of the combined source fingerprints. No capture schema change or production validation relaxation is required. Coordination belongs to [#51](https://github.com/mcneds/BeamNG.cad/issues/51); scored recording interfaces remain coordinated through [#28](https://github.com/mcneds/BeamNG.cad/issues/28). These bounded checks do not claim that PR #86 is merged or fully accepted.

## Remaining native acceptance queue

1. **Owned SolidWorks authoring:** verify real COM datum/occurrence ownership and selection restoration; exercise mount offset/repair persistence refusal, companion rebind, coilover replacement and live seat/reference refresh. Preserve the previous project and assignments on refusal and retain the actual loaded DLL/bundle identity with the result.
2. **Owned Drive recordings:** verify dispatched UUID and instance/revision identity, interruption/recovery, rendered and no-UI modes, and two pinned vehicle revisions. Exercise the current spring/flex/torsion fixture callers and full frame publication with the required rendered review. Retain the complete recording, scorer, review and package receipts before claiming native parity.

No SolidWorks or BeamNG run was performed for this integration. Historical native receipts, measurement dates and assets remain unchanged. Physical material/rupture and strap qualification retain their separate acceptance scopes.

PR #80 is a reviewed implementation handoff for protected integration. This session does not merge it into main. Issue #58 remains open for the native queue; #60 retains the integration coordination and the portable owner’s separate reconciliation.
