# architecture

Enforce engineering invariants in production boundaries, verify them independently and route contributors to their owners.

## Offline integration — December 8, 2026

[Issue #58](https://github.com/mcneds/BeamNG.cad/issues/58) is integrated for protected review through [PR #80](https://github.com/mcneds/BeamNG.cad/pull/80), against public main `62ca3a1ef77242a99691ec4eebb78124502c1fe2`. The integration retains #97’s current ownership/scoring implementation, #99’s reservation and owner-thread protections, #87’s storage regressions, and the landed #86 portable capture implementation. The recovered series was compared by boundary and caller, rather than applied wholesale.

The report reader from #80 is shared by the restored fixture API and existing calibration callers. Full frame export and packaging now share qualification admission; their measurement, instrument and cut-design decisions reuse the existing criteria. New vehicle recording credit and qualification require the original scored evidence. Native edits stage complete changes and preserve existing state on refusal; template intake reaches the current production callers before readiness or generation.

The [audit](audit.md) and [scenario inventory](scenarios.json) retain all 25 routes, 26 families, 58 operations, 20 executable workers, 75 saved CLR types and nine declared operation factories. Components Capture remains the migrated registered-action surface; this work does not claim a whole-UI typed-command migration.

## Recovery and evidence

The [original handoff](https://github.com/mcneds/BeamNG.cad/issues/58#issuecomment-7496471205) was recovered with its six ordered patches, thin bundle and complete changed files. All 56 manifest hashes match. Replaying the series on `671050e4b771cd66cf177aa6fe7a185bd3338dd7` reproduces reviewed tree `3bea201bd695d142af3ecf424a84b0dbe0e55169`. The original 133 passing focused tests and two Windows skips remain historical evidence.

[offline-evidence.json](offline-evidence.json) pins the recovered commits, integrated source trees, current test results and log digests. The refreshed source implementation is `ed474a2706cd7c6651ba70671b3e7203659ebb57`, tree `41b9384f45f6c179b79a99090a7771aabc72ee61`; its tree matches the locally tested integration. Earlier test cohorts retain their original source pins.

| Current offline evidence | Result |
| --- | --- |
| Full suite before the frame-publication repair and final main refresh | 1,140 tests: 1,132 passed, eight skipped; five Windows-only checks and three unavailable Lua/LuaJIT replays |
| Combined focused suite including the final frame repair | 199 tests: 198 passed, one Windows-only compiled-inspector skip |
| Hosted Python suite at earlier PR head `301a001` | 1,170 tests: 1,159 passed, 11 skipped; [run 47958927429](https://github.com/mcneds/BeamNG.cad/actions/runs/47958927429) also exposed the workspace fixture compile issue fixed below |
| Independent ten-case recording client on baseline `8456124` / integrated source and bundle | Three refusals / ten refusals; invalid evidence earns no new credit, failed completed scores remain unqualified |
| Current-main storage regressions | Eight tests passed after retaining #87 |
| Source-linked managed owners | 50 coilover/mount checks plus catalog defaults, eight refusals, preserved state and detached plan checks |
| Refreshed net472 compilation | Zero errors, 55 warnings; registration and native launch disabled |
| Refreshed runtime copy inventory | All 180 bundled sidecars match source SHA-256 values |
| Actual source/bundle calibration worker | 16 subprocesses: direct and historical report pairing, foreign report and unsupported qualification refusal, valid synthetic compact controls; inputs unchanged |
| Template worker | Earlier source/bundle comparison: 16 pairs / 32 CLI invocations, including 14 refusals; all seven maintained tests also pass against the refreshed actual bundle |
| Landed portable capture reconciliation | 103 checks passed, including six source/relocated/staged builds with identical 40 assets, physics hash and revision; all 180 runtime files staged, original inputs removed and repository reads denied |
| Historical compatibility review | All 39 completed rows in the archived `4130-complete-20261004` study satisfy the applicable field shapes; this does not newly qualify that study |

The first hosted Windows run found a local-variable naming collision in the expanded workspace fixture. An eight-token rename preserves every assertion; independent C# 5 compilation reproduces the parent’s two CS0136 errors and compiles the correction without warnings or errors. Windows compilation, compiled architecture/WinForms/refusal/reservation fixtures, bundled-worker checks and all required CI must pass on the refreshed head. Use PR #80’s exact base/head record for current run URLs and the independent review receipt. A successful source fixture or compilation does not establish native authoring qualification.

## Earlier report milestone — December 7, 2026

The [earlier checkpoint](https://github.com/mcneds/BeamNG.cad/blob/fccc474f726cded827ba1821cfdcf91e80c92246/tools/campaigns/areas/architecture/checkpoint.md) records the synthetic `7d64402` reproduction: quick verification accepted a substituted 20 kg target although the selected calibration specified 10 kg. PR #80 introduced the shared report owner and historical study pairing. That reader is retained; this integration completes the fixture and recording-to-qualification work left open in that dated account.

## Shared integration handoff

The landed [PR #86](https://github.com/mcneds/BeamNG.cad/pull/86) is incorporated through `62ca3a1`, including registration of `capture.derive`, `capture.relocate` and `capture.validate`. Its production implementation merges cleanly; only the synthetic calibration/report fixture needed explicit report, case and original-study binding. Valid relocated captures reach readiness; consistently rehashed invalid choices, roles and device endpoints refuse before readiness or output. `template_input(..., packaging=True)`, `as_tuple()` and `mount_plan()` remain before `validate_only` returns. The combined worker fingerprint was independently reviewed.

No capture schema change or production validation relaxation was required. The earlier isolated 42-test overlay is retained as historical evidence; the current reconciliation has 103 fresh passing checks and includes full staged generation. Coordination belongs to [#51](https://github.com/mcneds/BeamNG.cad/issues/51); scored recording interfaces remain coordinated through [#28](https://github.com/mcneds/BeamNG.cad/issues/28).

## Remaining native acceptance queue

1. **Owned SolidWorks authoring:** verify real COM datum/occurrence ownership and selection restoration; exercise mount offset/repair persistence refusal, companion rebind, coilover replacement and live seat/reference refresh. Preserve the previous project and assignments on refusal and retain the actual loaded DLL/bundle identity with the result.
2. **Owned Drive recordings:** verify dispatched UUID and instance/revision identity, interruption/recovery, rendered and no-UI modes, and two pinned vehicle revisions. Exercise the current spring/flex/torsion fixture callers and full frame publication with the required rendered review. Retain the complete recording, scorer, review and package receipts before claiming native parity.

No SolidWorks or BeamNG run was performed for this integration. Historical native receipts, measurement dates and assets remain unchanged. Physical material/rupture and strap qualification retain their separate acceptance scopes.

PR #80 is a reviewed implementation handoff for protected integration. This session does not merge it into main. Issue #58 remains open for the native queue; #60 retains the integration coordination.
