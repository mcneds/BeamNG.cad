# architecture

Enforce engineering invariants in production boundaries, verify them independently and route contributors to their owners.

## SolidWorks authoring passed, Drive held — December 14, 2026

Keep [#58](https://github.com/mcneds/BeamNG.cad/issues/58) open. The 303-test result below covers the earlier offline integration. The native checks here assess `a43a3d244cfb45d0d7c5e5e7d29484cce9b4f354` on shared main `351f0ae`. Paths below are relative to the private development runs directory.

**SolidWorks 33.5.0.0053 passed.** The four owned sessions used isolated assemblies and the same registration-disabled Debug bundle in `arch58-current-20261214-231405-9899f372/bundle`. The host logs identify the branch assembly on the SolidWorks STA. Each corresponding `solidworks-slot-*.json` records DLL SHA-256 `38a270ac0624e92dc96f63c7626668a75c1be36b57f9f01283efee9bbfef9af5`. The adjacent `sidecars.sha256` indexes 182 pipeline files and hashes to `9a193706ff794db6cffe1bb3146ac86169720285477bbda74e8257112c61a815`. The installed add-in was left in place.

| Live check | Decision and evidence |
| --- | --- |
| Datum ownership, selection and mount persistence | **Pass.** The Capture button and `component.captureMountPoints` saved the same four points. False occurrence, wrong document, wrong configuration and stale project were refused. The datum refusal preserved the selection, geometry, status and saved bytes. Locked offset and repair saves preserved the original assignments. Both retries persisted the resolved points on reload. See `arch58-newmount-20261214-231422-773014ce/fixture/` for `fixture.log`, `mount-capture-receipt.json` and `capture-host.log`. |
| Occurrence ownership and strap edits | **Pass.** Two instances of the same part resolved to distinct pins. Add, edit, removal and reopen succeeded. Foreign occurrence, wrong owner, stale references and stale saves preserved the prior state. Seat camera and brake button results agreed with their API calls. See `arch58-newstrap-20261214-231509-562bfb56/check.log` and `strap-solo-native-20261214-231509-526f12ee/` for `vehicle-configuration-result.json`, `capture-host.log` and `owned-process.txt`. The process exited despite a COM cleanup warning. |
| Companion rebind and reference refresh | **Pass.** Open and Update preserved the source and previous revision, rebound the component vertex and retained the assembly datum and coilover settings on reopen. Unsaved edits and cancellation blocked promotion. Forced geometry refresh identified invalidated references for repair. See `arch58-newsync-20261214-231623-b2447de7/native.log` and `fixture/{fixture.log,sync-result.txt,capture-host.log}` in that run. |
| Coilover housing and seat | **Pass.** A real planar seat resolved on its original occurrence after rebuild and reload. A foreign seat and missing replacement preserved the saved pick, assignment and project. A valid replacement published one refreshed housing. See `arch58-newseat-20261214-231817-d30f3d57/fixture/{fixture.log,sync-result.txt,capture-host.log}`. |

The runs used focused copies of the workspace and working assembly fixtures with the native capture host. Calling the panel from an external process returned `wrong_thread`. The in-process fixtures exercised the production actions and owners. These results cover the listed checks only. The full native Joints fixture stopped during unrelated sketch setup.

Two production failures reproduced before the final runs.

- On `dd10020` the first valid strap store returned `unchecked_strap`. Compare `strap-solo-native-20261214-225503-67249a25/native-error.txt` and `strap-solo-native-20261214-225840-0021a472/{before,after}.json`. Reflection order changed while the values stayed equal. The validation binding now orders all eight strap fields explicitly.
- With the strap fix applied, the first offset retry after Capture returned `stale_project` in `arch58-mountsta-20261214-230929-5ef185a3/fixture/capture-error.txt`. The panel had replaced only its anchors. It now reloads the same saved project, including its revision. The workspace fixture checks that revision immediately after Capture.

Supporting checks passed in `check.log` under `arch58-currentrevision-20261214-231512-cd22a483` (31), `arch58-currentcontact-20261214-231512-1662ebb8` (11), `arch58-currentworkspace-20261214-231512-d68b0d80` (211 managed assertions), `arch58-net8-20261214-231645-0c0572ba` (24 tests), `arch58-currentaudit-20261214-231512-44c1b422` (75 operations) and `arch58-currentmap-20261214-231512-a44ac833` (182 sidecars).

### Drive handoff

**Blocked.** The release owner retained the [#130](https://github.com/mcneds/BeamNG.cad/issues/130) hold on all BeamNG starts. No Drive session was launched. The installed Drive version was 0.40.6.0.312033. The archived `architecture-drive-job-20261204-101957-8174c19d/result.json` is a completed, failed, unqualified no-UI acceleration on an older implementation. Peak uncommanded lateral displacement was 49.220513 m against 0.5 m and uncommanded yaw was 24.017776 degrees against 5 degrees. The December 14 spring smoke in `native-background-desktop-20261214-195131-cf895572/native.log` does not cover the current fixture callers or publication.

**Planning passed.** The final bundle reproduced all six plans in `arch58-replan-20261214-231555-4db0421a`. Isolated packages and inputs are in `arch58-ready-20261214-225423-8fe8af9a`. The two pins are `93a1b74d26f62184fea2befd6b75a08d07a6d003b7cf71983468e66761690438` (ratio 7) and `812bde6d1368cab4ae0c92bc7a30477883f1b530453f942ea6488010cc44a660` (ratio 9). Plans use implementation `974b1f5f6d223ad2d5e198338f65e2e07a930237c2b21de293c65aea0f75f027`.

After the release owner clears the hold and confirms a background desktop slot, the architecture owner should revalidate the pins and plans with the selected bundle. Use fresh job stores and explicit isolated profiles.

1. **Blocked — identity and recovery.** Start with `noui-7.json`. Interrupt after the first acceleration repeat, resume the same request, and inspect `test.result` for dispatch UUID, instance, spawned revision and repeat credit.
2. **Blocked — modes and revisions.** Complete `rendered-7.json`, `noui-9.json` and `rendered-9.json`. Retain original recordings and score each against the pinned limits. Keep failed scores visible.
3. **Blocked — fixtures and publication.** Run the spring, flex and torsion callers with `spring.json` and `fixtures.json` using the copied `inputs` and `study/solidworks-assigned` calibration and report. Verify full frame publication and retain the recordings, scores, rendered review and package receipts before closing the queue.

## Direct Python worker registration — December 14, 2026

At `3aeceae`, the combined offline run after #126 passed 303 tests across 26 modules. This includes the [earlier integration modules](offline-evidence.json), the worker tests and the score and package checks. The same registration-disabled DLL passed 31 project revision, 11 brake contact and 141 managed companion checks. These checks leave the [native queue](#remaining-native-acceptance-queue) open.

[Review of #127](https://github.com/mcneds/BeamNG.cad/pull/127#issuecomment-7703133029) caught an import-only condition and a stored predicate being mistaken for workers, two more direct CLI launch forms and a source-only worker accepted as a runtime target. The audit now checks direct script syntax and the runtime inventory. The test-only synthetic vehicle worker remains registered for source use.

On `2f13e4d` the inventory missed [alpha_worker.py](../../../../beamng.cad/FramePipeline/alpha_worker.py), which runs at module scope in Blender. [Preparation](../../../../beamng.cad/FramePipeline/prepare_frame.py) and [preview search](../../../../beamng.cad/FramePipeline/preview_search_worker.py) both invoke it. The previous check also admitted a nonexistent Python target when the operation catalog and scenario agreed on its name.

The current [audit](audit.md) registers 22 workers. Seven additional launch examples were recognized alongside the existing reversed guard. Import-only helpers remained outside the inventory. Dropping the real adapter or referring to missing shipped or repository scripts now fails. This changes discovery only. The historical counts and evidence below retain their original scope.

The registration-disabled build, DLL inspection, 182 sidecars and 69 focused tests passed. The [preparation test](../../../../tests/test_preparation.py) exercises the actual adapter with a substitute generator. No Blender, SolidWorks or BeamNG session was used.

## Repeat score replay — December 14, 2026

[PR #126](https://github.com/mcneds/BeamNG.cad/pull/126) landed at `e4e70d0df8ab77cbe0add87af7e28aa28fb4eea8`. Shared main matched the [approved revision](https://github.com/mcneds/BeamNG.cad/pull/126#issuecomment-7705201385). After #121, all 115 focused tests passed. The source and staged bundle produced identical reports with 24 refusals each, a credited failed score and zero native launches.

Reconciliation with #119 now checks the active repeat before replay as well as at insertion. The combined lifecycle fixture exposed an inactive repeat attempting package inspection. All 21 job lifecycle cases passed in the isolated trial after moving the first check ahead of replay.

[Independent review](https://github.com/mcneds/BeamNG.cad/pull/126#issuecomment-7702243826) reproduced a contradiction between the selected package and both archived manifests. A different expected mass in the archives changed the score on replay. The job ID, scenario and session could also change independently. The credit check now requires both recorded manifests to agree with the package and checks the archived job against the instance and plan. A second independent client run against source and bundle refused all 24 cases. The earlier 14-case run below remains the initial milestone.

The [independent client](../../../../tests/fixtures/architecture/vehicle_score_refusal.py) on the earlier job branch received one credit each for a substituted completion job, a different spawned vehicle and a failed settle trace relabelled as passing in both summaries. The [credit owner](../../../../beamng.cad/FramePipeline/harness_jobs.py) now compares both summaries with an isolated replay using the original production scorer. A fourth case changes only the completed vehicle ID.

Based on `7f3838b` (#118). The registration-disabled build, DLL audit and 182-sidecar inventory passed. The independent source and bundle reports matched across 14 refusals with zero native launches and preserved evidence. A failed completed run received credit as failed and unqualified. A separate passing synthetic run retained scenario-only verification and supported a pinned read without replay. The 111 focused offline tests passed. See [scope and exceptions](audit.md#scope-and-exceptions) for the replay assumptions. Preserve the historical evidence manifest and native queue below.

## Project save admission — December 14, 2026

[PR #124](https://github.com/mcneds/BeamNG.cad/pull/124) landed at `4fb1a2f5b1f93edd5624cfc8272e666f63e925a8`. Shared main matched the [approved revision](https://github.com/mcneds/BeamNG.cad/pull/124#issuecomment-7703695669). The verification after #123 included 45 focused tests, the current managed companion checks, the compiled save fixtures and 190 browser passes with two skips.

[Re-review](https://github.com/mcneds/BeamNG.cad/pull/124#issuecomment-7702103876) confirmed the staged merge and selection checks but found that a mount could still lose its occurrence or store undecodable references. The binding check now requires nonempty decoded occurrence and point references. A datum may still have a null body reference. The compiled fixture also retains a malformed historical occurrence during an unrelated edit.

Review of [#124](https://github.com/mcneds/BeamNG.cad/pull/124) found three further gaps on `7f08c68`. A concurrent mass change survived a refused seat edit in the pending draft and could overwrite a newer value on retry. The merge now runs first on isolated component records. A changed owner selection also invalidates the strap check. Blank or excess mount references and malformed offsets now fail before saving a changed binding. The compiled refusal and retry cases and the source-linked owner-selection test passed after integrating #118 at `7f3838b`.

On `d5ef932` the compiled save path accepted seven independent changes to a loaded draft. A strap could have negative length, lose its mount or acquire the same owner twice. A seat could have negative height or lose its component. A brake could have an unknown type or a negative measured area. A separate snapshot check exposed silent loss of the pending seat height during merge.

Save now compares edited settings to the locked disk revision before migration backups. Snapshots keep the original merge baseline. [Configuration](../../../../beamng.cad/Preparation/VehicleConfiguration.cs) and [strap](../../../../beamng.cad/Preparation/LimitStrap.cs) owners bind measured contacts and edited straps to one save attempt. The [audit](audit.md#scope-and-exceptions) records the historical data exceptions. The live acceptance queue below remains open, including the two-occurrence strap and contact checks in SolidWorks.

The registration-disabled Windows build passed with 55 warnings. The DLL audit retained 79 records, 11 factories and 182 sidecars. [Project revision](Test-ProjectRevision.ps1), [saved contact](Test-SavedBrakeContact.ps1), saved opening, workspace and companion checks passed without native applications. The existing browser and managed checks remain separate from native acceptance.

## Durable job admission — December 14, 2026

Follow-up on `f413588` found that a valid first recording still received credit on a queued job, on a completed job or while repeat two was active. The credit owner now requires a running vehicle job and a planned repeat number. The insertion itself checks the current active repeat and dispatched instance. Interrupted runs still recover through the normal executor. The separate question of corroborating the original score against raw completion and spawn files remains open.

[PR #115](https://github.com/mcneds/BeamNG.cad/pull/115) landed at `d5ef932e3dacb7b02a215f835a488cb089061e53` with its [reviewed compiled checks](https://github.com/mcneds/BeamNG.cad/pull/115#issuecomment-7700639198). On `35ff25c`, assigning the jobs module to another name let a caller pass the source scan and submit a raw plan through `_persist`. Replacing a ZIP between planning and submission also admitted both a new vehicle job and a prebuilt sweep. An unknown operation reached the vehicle executor. A sweep test actually executed a caller-supplied sweep against a build parent.

The [store](../../../../beamng.cad/FramePipeline/harness_jobs.py) now requires an owner-issued input at insertion and rechecks new plans against current packages or capture bytes. Exact retries keep their original identity. Executors reload the running job for the required operation. The historical vehicle plan format omits the operation and identifies its scenario by protocol. Ordinary SQLite clients can still bypass this cooperative boundary by editing the database directly.

The [offline cases](../../../../tests/test_api_extensions.py) exercise direct refusal, package replacement, preserved retries, proper sweep submission and incorrect dispatch. The 80-test cohort passed, including historical reads, experiment authoring and isolated packaging. The registration-disabled net472 build passed with 55 warnings, zero errors and 182 sidecars. Source and actual bundle produced identical independent scoring reports with ten refusals, no native launches and preserved build bytes. A separate Windows MCP smoke test timed out on both unchanged job code and the candidate during the first telemetry call. Preloading NumPy before stdio allowed the workflow to finish. The ordinary Windows transport remains unverified.

[PR #119](https://github.com/mcneds/BeamNG.cad/pull/119) landed at `2f13e4d8a555eb28198e25a4997b4506bcd233b4`. The fetched tree matched the [approved revision](https://github.com/mcneds/BeamNG.cad/pull/119#issuecomment-7702462040) after #120. The final focused suite passed 83 tests, with matching independent source and bundle reports. Raw scoring evidence replay is tracked in [#126](https://github.com/mcneds/BeamNG.cad/pull/126).

## Public command registration, December 14, 2026

Against `35ff25c`, the [reviewed inventory](commands.json) covers 49 public anchors for 33 operations through 54 factories at 58 sites. Two additional states navigate without a public operation. The 15 command-bar items retain their stable numbers. The 167 planned and 60 interface entries are outside public registration. Operations with no existing public control remain with the API campaign.

The registration-disabled net472 build and compiled architecture audit passed. The 26 button tests and seven contract tests passed. The managed handbook fixture checked the concrete delegates and isolated dispatch, including failed construction, caption changes, F1 and context menus. The project workspace, template and companion checks passed. The narrow frame check failed on both baseline and candidate at workstation scaling and passed in a DPI-unaware test thread. Local panel measurements differed from the saved snapshot. After review the only change across all 18 locally exported panels was the Materials highlight anchor, corrected from `show-in-solidworks` to `show-material-body-in-solidworks`. All other bytes matched. The corrected local export has SHA-256 `99532d5db3c20764cb55c6d2e9fcc5b4756ae5a4585fc260217d1848df2b2477`. Keep the hosted Windows fixture and snapshot checks required.

The [first review](https://github.com/mcneds/BeamNG.cad/pull/118#issuecomment-7700459291) also caught an extra Click subscriber running before the typed command. The compiled fixture now adds a second handler through the inherited event and checks that only the registered dispatch runs. Confirmations retain dialog OK. The [initial hosted benchmark](https://github.com/mcneds/BeamNG.cad/actions/runs/49296463840/job/151677326375) rejected historical package bytes. Retain that failure for the release owner's separate numerical review and require the unchanged gate on every revision.

The handbook build checked 69 pages. Browser tests passed 190 checks with two skips. The changed-source and automation reference checks passed. Unrelated stale evidence remains outside this review. Preserve native acceptance as a separate decision. The release owner schedules the [host matrix](audit.md#public-command-inventory). Compare the selected owner and receipt, including refusal on stale inputs, before granting any native credit.

The [independent review](https://github.com/mcneds/BeamNG.cad/pull/118#issuecomment-7700638017) approved the corrections at `5d385d6`. Hosted Windows passed the compiled workspace and both panel comparisons. The unchanged benchmark gate passed on this revision. This does not resolve the earlier numerical discrepancy. Refresh review and CI after integration with [compiled admission](https://github.com/mcneds/BeamNG.cad/pull/115) at `d5ef932`.

## Compiled admission and dispatch review — December 14, 2026

[Follow-up review](https://github.com/mcneds/BeamNG.cad/pull/115#issuecomment-7700236964) confirmed the four fixes and exposed a task-wrapped session field and an accessible nested write helper. The inspector now follows generic and array types and requires nested helpers to remain private. `PinnedLink` retains its existing disposal and saved-link checks.

[Independent review of #115](https://github.com/mcneds/BeamNG.cad/pull/115#issuecomment-7700132046) exposed a self-issuing getter, a nested issuer, a writable reference return and an explicit interface method on `624ab8b`. All four compiled cases passed the earlier checker and now fail admission. An additional fixture covers a shared session field. The positive control retains an ordinary inspection getter.

Base `35ff25c5d4201183dcfe86794456b03e7c70b3ae` includes #97, #99, #80 and #100. [The latest #58 integration evidence](https://github.com/mcneds/BeamNG.cad/issues/58#issuecomment-7505215027) supersedes the recovery hold. Keep the five offline repairs and their original evidence. The [native queue](#remaining-native-acceptance-queue) remains with the release owner. The API and typed-command campaigns own button coverage and UI migration respectively.

The old audit accepted an extra factory, a same-name overload, an internal issuer, an extra public write and two pairs of swapped catalog targets. The new inspector also refused the original add-in's internal `CompanionOpening.OpenAssembly`. It accepted a path without the thread and link checks performed by `Open`. Only `Open` called it in production. The helper is now private and consumes the pinned link. [Independent builds](../../../../tests/test_engineering_contracts.py) isolate these routes, writable fields, setters and extra constructors. The [inventory](audit.md) covers 11 factory methods on nine types, including both existing alternate selectors. The public catalog, saved formats and runtime sidecars are unchanged.

Offline Windows verification used a registration-disabled net472 build with 55 warnings and zero errors. The DLL audit, 182 sidecar inventory, project revision, saved brake, saved opening, companion-state, workspace, handbook and API/UI delivery checks passed. The handbook build checked 69 pages. Browser tests passed 188 with two skips. The changed-source documentation gate passed. Existing unrelated review differences remain visible in the full check. No native application ran.

The durable job check above follows up the indirect persistence bypass.

## Final campaign integration — December 8, 2026

The recovered contracts landed at `8def2f943ff3a6f06e04f842fab14726702c2dce` through [PR #80](https://github.com/mcneds/BeamNG.cad/pull/80) against public main `86c7580a62900ce20f48ec97d8a20ca6f3a4af13`. That base contains the completed #87/#86/#88 foundation and the [freshly reviewed #102 diagnostics](https://github.com/mcneds/BeamNG.cad/pull/102#issuecomment-7504359633). The production reconciliation preserves the reviewed `f952d63` contract owners and diagnostics lifetime hooks. No competing validation path or numerical algorithm change was introduced.

The PR80 milestone inventory is **27 routes, 27 scenario families, 58 operations, 20 executable workers, 79 saved CLR types, nine factories and 180 runtime sidecars**. The combined native entry points retain inline diagnostic execution, original exceptions and cleanup ordering, staged coilover/rebind ownership, and mount persistence-refusal rollback. The workspace fixture retains both cohorts' assertions.

| Fresh local evidence on the reconciled source | Result |
| --- | --- |
| Focused contracts, diagnostics and portable generation | 291 tests: 290 passed, one Windows-only compiled-inspector skip; 113.594 seconds |
| Unchanged independent recording client against source and actual bundle | All ten invalid cases refused with zero new credit; completed failed scores remain recorded and unqualified; evidence/build bytes preserved |
| Calibration worker source/bundle parity | 16 subprocesses: eight successful controls and eight expected refusals; direct and historical report ownership retained, foreign reports and unsupported qualification rejected |
| Actual bundled template admission | Eight tests passed, including authored order, detached returns and refusal preservation |
| Complete local Analytic Roadster workflow | All 12 checks, eight builds, 32 tests without skips, 41 historical package entries, exact physics seals and 180 staged sidecars passed |
| Fresh net472 build and runtime inventory | Zero errors, 55 warnings; all 180 copied sidecars match source bytes; registration and native launch disabled |

The reconciled production source is `9ddeb555222d73125c379a7fc89bf6462bc89e06`, tree `6974aff7a06e009aed4abffd7d6906ff7abd0807`, identical to locally tested repair `cfd48ee1114c11428a09b524a5e6fb5446e8a514`. [offline-evidence.json](offline-evidence.json) separates this fresh cohort from historical verification and records exact log, fixture, bundle and assembly digests. The [fresh approval](https://github.com/mcneds/BeamNG.cad/pull/80#issuecomment-7505041746), [required Verify](https://github.com/mcneds/BeamNG.cad/actions/runs/47979150215) and [installer checks](https://github.com/mcneds/BeamNG.cad/actions/runs/47979150197) passed. The fetched public tree exactly matches approved head `e7f6ee8cf8c9e2fcc412037ac5a001d3f95b5d13`; earlier PR checks remain historical.

The [first fresh hosted benchmark](https://github.com/mcneds/BeamNG.cad/pull/80#issuecomment-7504732507) exposed sorted-key serialization inside the validated template snapshot. It reordered authored mount and shaft maps consumed by generation. The repaired snapshot preserves insertion order while retaining immutable bytes, original template bytes and detached returned data. Its new order-sensitive test fails on the earlier head; the complete local workflow now restores every original package entry and exact seal. This corrected integration defect is separate from numerical-producer sensitivity. The local run used the preserved isolated Clang CPython environment; hosted Ubuntu verification remains a distinct gate.

The mandatory Analytic Roadster workflow and required Python aggregate retain the Ubuntu 24.04 / CPython 3.12.16 producer and exact goldens. The [numerical-producer record](../../../benchmarks/README.md#numerical-producer-and-mismatch-evidence) preserves both the earlier Ubuntu 26.04 float discrepancy and #102's Ubuntu 24.04 EPYC 7763 / Haswell case, including its discrete reaction-node selection. A passing unchanged-head retry does not resolve that sensitivity.

The current user-authorized protected sequence is **#102 → #80 → #100 → #73**. The earlier #80 recovery-session no-merge boundary is superseded by this final coordination task; no separate continuing hold was found. **#101 remains held.** Shared capture/runtime changes and telemetry experiment plans must use the final combined operation catalog and worker fingerprints. The two native acceptance groups below remain unexecuted.

## Recovered offline integration — historical evidence

[Issue #58](https://github.com/mcneds/BeamNG.cad/issues/58) was prepared for protected review through [PR #80](https://github.com/mcneds/BeamNG.cad/pull/80), against public main `62ca3a1ef77242a99691ec4eebb78124502c1fe2`. The integration retains #97’s current ownership/scoring implementation, #99’s reservation and owner-thread protections, #87’s storage regressions, and the landed #86 portable capture implementation. The recovered series was compared by boundary and caller, rather than applied wholesale.

The report reader from #80 is shared by the restored fixture API and existing calibration callers. Full frame export and packaging now share qualification admission; their measurement, instrument and cut-design decisions reuse the existing criteria. New vehicle recording credit and qualification require the original scored evidence. Native edits stage complete changes and preserve existing state on refusal; template intake reaches the current production callers before readiness or generation.

The recovered revision covered 25 routes, 26 families, 58 operations, 20 executable workers, 75 saved CLR types and nine declared operation factories; the current [audit](audit.md) and [scenario inventory](scenarios.json) include the subsequent foundation and diagnostics changes. Components Capture remains the migrated registered-action surface; this work does not claim a whole-UI typed-command migration.

## Recovery and evidence

The [original handoff](https://github.com/mcneds/BeamNG.cad/issues/58#issuecomment-7496471205) was recovered with its six ordered patches, thin bundle and complete changed files. All 56 manifest hashes match. Replaying the series on `671050e4b771cd66cf177aa6fe7a185bd3338dd7` reproduces reviewed tree `3bea201bd695d142af3ecf424a84b0dbe0e55169`. The original 133 passing focused tests and two Windows skips remain historical evidence.

[offline-evidence.json](offline-evidence.json) pins the recovered commits, integrated source trees, current test results and log digests. The refreshed source implementation is `ed474a2706cd7c6651ba70671b3e7203659ebb57`, tree `41b9384f45f6c179b79a99090a7771aabc72ee61`; its tree matches the locally tested integration. Earlier test cohorts retain their original source pins.

| Historical offline evidence | Result |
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

The [December 14 native decision](#solidworks-authoring-passed-drive-held--december-14-2026) closes item 1 on the tested revision. Item 2 remains blocked. The original criteria follow.

1. **Owned SolidWorks authoring:** verify real COM datum/occurrence ownership and selection restoration; exercise mount offset/repair persistence refusal, companion rebind, coilover replacement and live seat/reference refresh. Preserve the previous project and assignments on refusal and retain the actual loaded DLL/bundle identity with the result.
2. **Owned Drive recordings:** verify dispatched UUID and instance/revision identity, interruption/recovery, rendered and no-UI modes, and two pinned vehicle revisions. Exercise the current spring/flex/torsion fixture callers and full frame publication with the required rendered review. Retain the complete recording, scorer, review and package receipts before claiming native parity.

The earlier offline integration used neither SolidWorks nor BeamNG. Historical native receipts, measurement dates and assets remain unchanged. Physical material/rupture and strap qualification retain their separate acceptance scopes.

PR #80 and the offline telemetry/experiment integration in [PR #100](https://github.com/mcneds/BeamNG.cad/pull/100) have landed through protected integration. Public main `42632268ace848558b4cf2edd91a000f00ab98fa` matches the approved #100 tree; its [exact-base/head approval](https://github.com/mcneds/BeamNG.cad/pull/100#issuecomment-7505831841) and [hosted checks](https://github.com/mcneds/BeamNG.cad/actions/runs/47983054401) retain the failed producer attempt and successful unchanged-head retry in the [numerical evidence record](https://github.com/mcneds/BeamNG.cad/pull/100#issuecomment-7505335897). Issue #58 remains open for the native queue. [The existing #60 integration record](https://github.com/mcneds/BeamNG.cad/issues/60#issuecomment-7504827097) retains the combined public revision, subsequent landings, final workflow and installer receipts. At #100 the inventory counted 62 operations, 21 executable workers and 182 sidecars. See the [audit](audit.md) for current coverage.
