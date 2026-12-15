# architecture

Enforce engineering invariants in production boundaries, verify them independently and route contributors to their owners.

## Drive publication and cross-checks for [#58](https://github.com/mcneds/BeamNG.cad/issues/58) - December 14, 2026

**Full frame publication passed after the packaging repair.** The two original vehicle revisions remain unqualified. The native architecture checks concern admission, recording identity, recovery and truthful reporting of the failed scores. This decision grants no credit for a passing acceleration or settling result. The no-UI shutdown fault remains reproducible after recording. Keep the issue open through reviewed integration and independent campaign audit.

| Issue criterion | Evidence and scope |
| --- | --- |
| Reconcile shared main and remaining bypasses | [#145](https://github.com/mcneds/BeamNG.cad/pull/145) landed at `5ed2f4e` and [#151](https://github.com/mcneds/BeamNG.cad/pull/151) at `8edd713`. See the [five families](#production-boundaries), [current owners](audit.md) and [scenario inventory](scenarios.json). The live failure below revealed a missing report dependency despite matching worker code. |
| Require validation at use | The [compiled audit](audit.md#running-the-checks) on `7d5ec6c` includes the frame body transfer added by #150. It checked 28 routes, 28 scenarios, 89 operations, 22 workers, 83 saved types and 14 factories. See `arch58-integratebuild-20261215-031547-a2f313d9/{audit,map,build}.log`. Original recordings, artifact pins, image hashes and package bytes are rechecked at publication. |
| Demonstrate production callers and refusals | The [boundary table](#production-boundaries) records callers, independent fixtures and saved-state checks. [Job recovery](#live-drive-recovery-on-ratio-7) retained the committed repeat. The [frame study](#retained-full-frame-study) exercised real qualification, a stale review and an existing output. |
| Verify native, offline, add-in and compatibility gates | [SolidWorks authoring](#solidworks-authoring-passed-drive-held--december-14-2026), [current mount and offline checks](#issue-criteria-and-evidence), [Drive jobs](#acceleration-recording-and-score-admission) and the [built worker](#fixture-caller-and-report-delivery) identify the actual revisions. The add-in build on `7d5ec6c` differed from the repaired 183-file pipeline only in `api_operations.json`. The local SQLite store and cooperative Python callers remain trusted. Stored historical receipts retain their original scope. |
| Integrate and document | The [architecture map](../../../../ARCHITECTURE.md) and [contributor checks](audit.md#running-the-checks) identify the reporting dependency and how to verify a built bundle. Confirm the reviewed change on shared main and audit that revision against the full issue before closure. |

Private run names are relative to the development runs directory. On the integrated DLL, 31 revision checks and 11 brake assertions passed in `arch58-managedfinal-20261215-032223-bb69db05/{ProjectRevision,SavedBrakeContact}.log`. The 335 companion assertions passed in `arch58-companionreceipt-20261215-032259-4de9ca52/check.log`. On `4943cc1` the expanded 33-module Windows suite ran 399 tests with 394 passes and the same five symlink skips. See `arch58-integratechecks-20261215-032132-c7e814b7/{head.txt,modules.txt,check.log}`.

### Acceleration recording and score admission

These checks used Drive 0.40.6.0.312033 and the registration-disabled `ca2069f` bundle identified below. The runs used a fresh hidden desktop on WinSta0, the same production caller and the original `vehicle.acceleration/v1` plans. No vehicle or limit changed. Each recording lasted 25 seconds.

| Revision and private run | Samples | Peak absolute lateral displacement (m) | Peak absolute yaw (degrees) |
| --- | --- | --- | --- |
| Ratio 7, `arch58-render7-20261215-022902-484ede35` | 889, 837 | 69.144, 70.179 | 37.053, 37.241 |
| Ratio 9, `arch58-render9-20261215-023234-f2f9f3d1` | 776, 829 | 47.479, 48.578 | 24.232, 24.534 |

Both `test.result` reads covering four repeats agreed with the original receipts, dispatch UUID, session, spawned instance, observed device and ratio, revision, package and telemetry digest. All four rendered receipts passed the capture and mesh checks. In both views per repeat the vehicle, wheels and suspension were visible. All four failed only straight drift (0.5 m maximum) and heading (5 degrees maximum). The job reader preserved every failed, unqualified score. No acceleration run across either mode qualified either vehicle.

Each directory contains `result.json`, `proof.json`, `exit-status.json`, `shutdown-*.log`, `mode-comparison.txt`, `mode-comparison.png` and `jobs/*/repeat-*/` with the original recordings, `final.png`, `final-side.png` and scores. The comparison uses simulation time without shifting the traces. At ratio 9 on the same station, paired lateral RMS differences between modes were 0.275 and 0.215 m. The two rendered traces differed by 0.453 m RMS. Both rendered exits were 0 and both no-UI exits were 1 after saving. The ratio 7 comparison changed both station and mode. All six no-UI recordings across both stations logged a C++ shutdown crash after saving. All four rendered processes exited 0. These observations isolate a startup difference between stations and a shutdown difference between modes. They do not establish a cause for the engine crash or qualify the provisional vehicle physics.

**Additional settling comparison.** The same ratio 9 pin ran the separate `vehicle.settle/v1` plan twice in rendered mode with the repaired bundle. Both recorded 30 seconds and exited 0. The final five seconds had 95th percentile relative node speeds of 0.08135 and 0.08409 m/s (limit 0.15). The vehicle remained upright but moved forward with zero commanded throttle and brake. Speeds reached 1.861 and 1.869 m/s (limit 0.25). Both receipts correctly failed only `low_drift`. The separate [read-only client](../../../api_campaign/review_settle.py) returned exit 1 and both unqualified decisions, consistent with the [prior ratio 7 observation](../../../api_campaign/evidence/settle-client-review.json). This check did not yield a positive settling score.

The integrated `test.result` reader also checked a copy of that native job. Changing the first receipt to a passing drift check and verified scenario returned exit 2 with `Recorded receipt changed`. Restoring the original bytes returned both failed scores. The store and original receipt hashes stayed unchanged. See `arch58-resultrefusal-20261215-033013-966bb674/{check,before,edited,restored}.log`.

See `arch58-settleplan-20261215-023656-116b71c2/settle-9.json`, `arch58-settlecontrol-20261215-031217-8799c6a8/{proof.json,result.json,settle.txt,settle.png,exit-status.json,jobs/}` and `arch58-reviewsettle-20261215-031920-65d3ee5c/review.json`.

### Fixture caller and report delivery

The combined `fixture.run` screen passed all three protocols on `ca2069f` in `arch58-combined-live-20261215-022731-34790541`. One process exited 0. The spring error was 0.0110% (limit 1%). Flex held 0.2482 mm and torsion held 0.1300 mm. Neither broke beams. See `fixture.log`, `screen/recordings/` and `screen/fixture-result.json` (SHA-256 `7b5fcb9c9758e57aa8272885371fa9c226c0e19ae22109add73a518c705d473d`). This historical input pair grants screening credit only.

Full verification with report retention failed at the instrument stage on the same bundle. Drive completed three recordings and exited 0. The bundled report writer could not open `frame_harness/replay.html` for any of them. The worker returned 0 with `instrument_failed`. See `arch58-framefull-20261215-015712-798e315c/verify.log` and `job/tests/*/error.log`. The add-in project copied Python and Lua files and omitted the template. The inventory made the same omission.

Revision `4d3b3b6ccd1e492c5448bd8bc4cdd9450c07eeb5` stages that specific asset and verifies its presence and classification. The clean registration-disabled Debug build in `arch58-reportbuild-20261215-023912-7e410f5f` has DLL SHA-256 `3a182ab0934023cbc2772e48c8b1195087ae53ad808e839a48d5c9d3cd92bcf3` and 183 files in `sidecars.sha256` (index SHA-256 `718597dfea195a73ff4550f1c97e45cc15d8ea8f23e13df1045838cc27287f5e`). The original 182 pipeline files matched byte for byte. The added template matches the vendored original. The new inventory refused the old bundle. Copies of the three recordings reproduced the three failures with the original report writer and yielded complete HTML reports with the repaired bundle. See `arch58-replayab-20261215-024059-343de83f/{before,after}.log` and `arch58-reportchecks-20261215-023912-a3a4e54a/`.

The previous instrument failure also exercised the package caller. The repaired worker produced only a diagnostic ZIP, recording status `instrument_failed`, under `arch58-diagnostic-20261215-025302-2f10aa07/package`. The digest matched `static_frame_build.json`. The repaired build passed 16 project-map, two offline packaging, one portable generation and 25 frame qualification tests. The five Windows symlink skips in the earlier matrix passed on [the corresponding hosted Linux run](https://github.com/mcneds/BeamNG.cad/actions/runs/49447013662/job/152210837334). That job ran 1,414 tests and skipped 11 other cases.

### Retained full frame study

The repaired worker regenerated the same calibration and report digests listed under [Drive inputs](#current-drive-inputs). The isolated study is in `arch58-fixedfull-20261215-023945-68f39ac9`. Drive 0.40.6.0.312033 completed 22 recordings in one rendered session and exited 0. See `offline.log`, `verify.log`, `exit-status.json`, `job/tests/*/attempt-0/`, the adjoining reports and `job/study/calibration-study.json`. No test inputs, runtime workers or thresholds changed.

| Gate | Observation | Decision |
| --- | --- | --- |
| Spring, yield and break | 0.0106% spring error, 8.0125 N yield and 12.002 N break | Pass against 1% spring error and 5% around 8 and 12 N. |
| Three idle recordings | 36.8300 kg, maximum final shape RMS 0.187 mm and maximum tail RMS speed 0.0139 m/s | Pass against 0.1% mass error, 5 mm and 0.05 m/s. |
| Three flex and three torsion recordings | Worst settled deviations from compliance were 0.574% and 0.997%. No nondestructive run broke a beam. | Pass against 10% and the permanent deformation checks. |
| Two loading rates and three slow repeats per load | Slow yield was 7,397.92 to 7,398.33 N in flex and 6,450.00 N in torsion. Slow first break was 7,792.50 to 7,792.92 N in flex and 12,403.33 N in torsion. | Pass. Yield was within 15% of the reference. Rate sensitivity and relative repeat ranges stayed below 0.03% against 5%. |
| Rendered review | Inspected all 72 front, oblique and side captures for damage and controlled cuts. At 35% the small piece later overlaps the frame in projection. The cut side view shows the gap. At 65% the final side view shows two distinct pieces. Neither gap has a stretched mesh. | Pass. Both cuts had two graph components and no visible group spanning the separation. See `job/study/mesh-review.json` and `mesh-review-evidence.json`. |

The unreviewed study correctly withheld acceptance pending image review. The before-review copy and review output are under `arch58-reviewfull-20261215-030706-a0ee3547`. The private index in `arch58-frame-report-20261215-023755-e10d08ae` contains `acceleration.json` for the ten vehicle recordings and `frame-originals.json` for 928 files from 22 distinct frame jobs. The [qualification procedure](audit.md#running-the-checks) requires the original files.

**Full publication passed.** The bundled qualification reader accepted the reviewed study with no outstanding reasons. The exported `job/study/solidworks-assigned/qualified-mod.zip` has SHA-256 `ba263eb005dffb76ea6b1db2793ab4a0974274f4853222d6f8d1009d7729b8b1`. Its JBeam matches the calibrated file. The add-in worker separately replayed the evidence and published `arch58-publishframe-20261215-030843-edf6b8c3/package`. Check `audit.json` beside it and `static_frame_build.json` inside it. The build receipt hashes to `ddbfdc591b7d2d4629bb519393e4b0d88aaeeb1d0e470a7512bd1d39c325ac6d`. Its seven-asset ZIP hashes to `1a3646c542382e10a22c41747bdb116fcefe66bc1bc7696b3401638e4acd53f7`. The review, study, image pins and asset digests matched. Qualification covers only the specified equivalent-model tests. Material condition, ductile rupture, self-contact and vehicle driving performance remain outside it.

The production package command rejected an existing destination. On a separate copy with a fresh destination, changing one image hash in the review caused a stale-review refusal with no new package. All 12 original package files and their prior copies retained their hashes. See `arch58-stalereview-20261215-031100-83768aff/{existing,refusal,assertions}.log`.

## Acceptance matrix for [#58](https://github.com/mcneds/BeamNG.cad/issues/58) — December 14, 2026

This historical matrix records the evidence available before the rendered repeats and full study. The [publication results](#retained-full-frame-study) supersede the pending checks here.

### Production boundaries

This review used shared main `ca2069fbaf172ee5da7060652d73ed270f25d988`. Run names are relative to the private development runs directory. The [admission audit](audit.md) and [scenario inventory](scenarios.json) identify the other owners, callers and refusal fixtures. The counts below describe coverage. Each decision relies on separate behavior checks.

| Family | Production caller and refusal evidence | Decision |
| --- | --- | --- |
| Mount capture | `component.captureMountPoints` and the Capture button use `MountPointCapture.Begin` and recheck the saved revision at commit. The SolidWorks probe below compared the two results, claimed an assembly datum on a false occurrence and retried offset and repair after locked saves. | Passed on the current build. |
| Coilover | `CoiloverAppearance` stages housing replacement and companion rebind. The [managed fixtures](../../../../tests/test_managed_engineering_contracts.py) cover overlapping active pieces, dormant pieces and refused assignments. The [earlier native checks](#solidworks-authoring-passed-drive-held--december-14-2026) exercised real occurrences, reload and preserved assignments. | Managed checks passed. Retain the scoped SolidWorks results on `a43a3d2`. The direct-body selection guard added since then is distinct from the component and planar-face picks in those recordings. |
| Vehicle templates | `MvpCatalog`, `ValidatedConfiguration` and `ValidatedTemplateInput` admit the reviewed choices. The [worker fixture](../../../../tests/test_template_contracts.py) checks authored order, detached values, legacy extensions and preserved outputs after invalid choices. The managed fixture also rejects duplicate and unknown choices. | Passed on source and all eight bundled worker cases in `arch58-admitTemplate-20261215-015909-060ab36f/check.log`. |
| Vehicle jobs | `test.run` admits a verified plan, reopens the active request and checks the dispatched attempt and replayed score at credit. The [independent client](../../../../tests/fixtures/architecture/vehicle_score_refusal.py) refused 24 cases, including changed spawn, completion, manifests, scorer inputs and a failed recording. A completed failed score retained its failed, unqualified result. [Job tests](../../../../tests/test_harness_jobs.py) cover historical reads and interrupted receipts. | Source and bundle reports matched in `arch58-admitSource-20261215-015503-9e20d40c/check.log` and `arch58-admitBundle-20261215-015503-545a6ddc/check.log`. Live no-UI dispatch passed for both pins and recovery passed for ratio 7. See the failed scores below. |
| Frame fixtures | `VerifiedFixturePlan` rechecks the selected report and frozen source bytes. [Report binding](../../../../tests/test_calibration_report_binding.py) covers foreign passing reports and historical pins. [Screening](../../../../tests/test_fixture_contracts.py) and [publication](../../../../tests/test_frame_qualification.py) test failure, stale review, independent repeats and rollback. | Offline checks and the live spring screen passed. Flex, torsion, full study, rendered review and package publication remain open. |

### Issue criteria and evidence

1. **Reconciliation.** The five families above include the prerequisites recovered through #80, #97 and #100 and the later job and command checks. The [architecture map](../../../../ARCHITECTURE.md) still routes capture, workers and durable jobs to their existing owners. No additional production entry point was introduced in this review.
2. **Ownership.** The compiled audit checked 28 routes, 28 scenario families, 88 operations, 22 Python workers, 83 saved types and 13 factories in `arch58-admitDll-20261215-015224-28d96939/check.log`. Project map coverage and 182 sidecars passed in `arch58-admitMap-20261215-015224-aa0bf3ba/check.log`. The cooperative job boundary trusts the local SQLite store and normal Python construction. The caller must recheck external CAD, packages, recordings and reports at use.
3. **Behavior and compatibility.** The 31 modules in `arch58-admitPython-20261215-015224-b842b94f/modules.txt` ran 380 tests. 375 passed. Five diagnostic symlink tests skipped because the Windows account lacked symlink privileges. The same build passed 31 project revision, 11 brake contact and 212 managed panel assertions. Logs are `check.log` in `arch58-admitRevision-20261215-015224-2447429e`, `arch58-admitContact-20261215-015224-f2704e17` and `arch58-admitPanel-20261215-015224-77b7e121`.
4. **Native and add-in evidence.** SolidWorks 33.5.0.0053 loaded the registration-disabled bundle in `arch58-admitbuild-20261215-015137-293ba456/bundle`. DLL SHA-256 was `378046c634d84a27f89bdb4f77f1ff081242f5b516f4e75618afebe36222c378`. The sidecar index SHA-256 was `9322b3067f7c0a414b063bb3f5756d9b7aa53b6cd164e991b8eb00e2376c529f`. The owned STA mount check passed 44 assertions, including the four persistent selection IDs, their order and marks after both successful resolution and refusal. See `arch58-admitmount-20261215-015322-57f9a087/fixture/{fixture.log,capture-host.log,mount-capture-receipt.json}` and the adjoining slot receipt. Drive results follow.
5. **Integration and review.** #145 merged at `5ed2f4e`. Verify the final merged revision, update any changed contributor routes and obtain a fresh independent review of the entire campaign before closing #58.

### Live Drive recovery on ratio 7

**Dispatch and recovery passed. Vehicle acceptance failed.** Drive 0.40.6.0.312033 ran the no-UI acceleration plan for the ratio 7 revision below. The isolated job in `arch58-drive7-recovery-20261215-020231-4272e73d` used the shipped Python worker and project background launcher on a noninteractive window station. The test stopped the first worker after the SQLite repeat commit. Reissuing the exact request through `test.run` recovered the original job, retained the first receipt hash and added only repeat 2. `test.result` returned two completed recordings and two failed, unqualified scores. Compare `interruption.json`, `before.json`, `result.json`, `proof.json` and the original `jobs/*/repeat-*/` directories. Each attempt had its own dispatch UUID and session. Both reported vehicle ID 18300. The instance check includes the session, spawned vehicle, observed revision and package pin.

| Acceleration, 4–25 s | Repeat 1 | Recovered repeat 2 | Limit |
| --- | ---: | ---: | ---: |
| Peak absolute lateral displacement | 67.625 m | 68.428 m | 0.5 m |
| Peak absolute yaw | 36.574° | 36.848° | 5° |
| First lateral exceedance | 9.098 s | 8.859 s | |
| First yaw exceedance | 12.616 s | 12.530 s | |

The original motion samples show zero applied steering during the scored window. The comparison used the chassis frame at the first sample, with no time shift. Lateral position at 100 m forward was −8.77 m and −9.00 m. From 20 s to the end, lateral means were −43.79 m and −42.73 m, with slopes of −8.93 and −8.87 m/s. Both runs continued drifting through the end. See `comparison.png`, `comparison.txt` and each original `motion_comparison.json`. The difference in sampling (945 versus 753 samples) did not change the verdict. See the subsequent [rendered repeats](#acceleration-recording-and-score-admission). The visual checks also failed as no screenshot was requested.

Both processes logged a C++ crash during shutdown after saving the recording and returned exit code 1. This is separate from the planned interruption. Preserve `first-shutdown.log`, `exit.json`, `profile/current/beamng.log` and `exit-status.json`. The December 4 no-UI job also logged a C++ shutdown crash on this Drive build. The new launcher alone cannot explain that earlier failure.

### Hidden launcher comparison

The rendered `frame.spring/v1` screen used the same bundle, saved plan and Drive executable in both trials. Only the profile path changed in the Drive arguments. Both trials used fresh isolated profiles. The launcher created a new hidden desktop in each case. A run-local copy borrowed the process window station for the second test instead of creating a noninteractive one. It did not switch the active desktop. Mouse isolation on the shared station is unproven.

| Window station | Drive log and result | Run |
| --- | --- | --- |
| Noninteractive | The loading screen request never received the UI acknowledgement. Startup timed out at 320 s without a recording. The process and CLI both exited 0. | `arch58-springlive-20261215-020946-fb998b77` |
| Hidden desktop on WinSta0 | UI acknowledgement at 29.888 s. The eight-second recording completed, the spring error was 0.0108% against a 1% limit and Drive exited 0. | `arch58-springcompare-20261215-021517-aa0ad63f` |

For each trial inspect `fixture.log`, `exit-status.json`, `profile/current/beamng.log` and `screen/fixture-result.json`. The second receipt grants screening credit only. The launcher choice affected startup in this comparison with the Drive UI enabled. These two spring runs alone do not identify the cause of vehicle drift or the no-UI shutdown crashes.

### Ratio 9 matched no-UI runs

Both launchers used the same two-repeat plan, executable, command arguments apart from isolated profile paths, package pin and scorer. The [scored limits](../../../../dependencies/cad-calibration/Test%20Harness/frame_harness/vehicle_protocols.py) were unchanged. Each job returned two completed recordings. All four scored **failed** and **not qualified**. All four Drive processes logged a C++ crash after entering shutdown and exited 1.

| Station and private run | Peak absolute lateral displacement (m) | Peak absolute yaw (degrees) |
| --- | --- | --- |
| Noninteractive, `arch58-drive9-noui-20261215-021731-05356572` | 48.260, 48.186 | 24.348, 24.332 |
| Hidden WinSta0 desktop, `arch58-drive9-match-20261215-022035-e5b07a68` | 48.167, 48.226 | 24.291, 24.344 |

Applied steering stayed at zero. Each trace first exceeded 0.5 m between 9.025 and 9.118 s and 5 degrees between 12.182 and 12.214 s. At 100 m forward, signed lateral positions ranged from -9.709 to -9.668 m. On a common unshifted clock, paired lateral RMS differences between stations were 0.018 and 0.030 m. Within-station repeat differences were 0.025 and 0.020 m. Changing stations did not resolve either failure. These comparisons do not establish the underlying cause.

See `result.json`, `proof.json`, `exit-status.json`, `shutdown-*.log` and `jobs/*/repeat-*/` in each run. The second run also contains `comparison.txt` and `launch-comparison.png`. Each dispatch, original completion and spawn matched the expected instance and revision.

### Current Drive inputs

The offline recovery rehearsal in `arch58-offline-recovery-20261215-020144-3dc44a89` interrupted the worker after one durable repeat and resumed the original request. The second process recorded only repeat 2. Both simulated scores were failed. This checks the recovery procedure without granting native credit.

The current bundle reproduced the [six prepared plans](#drive-handoff) unchanged in `arch58-admitplans-20261215-015227-f3b6d52e`. The historical screening study had nine runs, including a failed torsion damage attempt. It cannot establish full publication.

The first full attempt used the fresh approved input copy in `arch58-framefull-20261215-015712-798e315c/job`. The bundled calibration worker passed offline on `solidworks-assigned` with zero live runs. The calibration SHA-256 is `3a961dff641f9b78e4e8b129ed674911fc4fbd176ef13f03233ff71b0a7ecacb`. The report SHA-256 is `72ef89858d9bda64cfd720007e5a4709a664ed981790db89503fb40bba9c59ab`. The [repaired study](#retained-full-frame-study) reproduced this pair independently of the historical screens.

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

This historical handoff records the original hold. The acceptance matrix above supersedes its pending actions.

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

The [December 14 native decision](#solidworks-authoring-passed-drive-held--december-14-2026) closes item 1 on the tested revision. For item 2 see [dispatch and recovery](#live-drive-recovery-on-ratio-7), [recordings and scored failures](#acceleration-recording-and-score-admission), [screening](#fixture-caller-and-report-delivery) and [full publication](#retained-full-frame-study). The original criteria follow.

1. **Owned SolidWorks authoring:** verify real COM datum/occurrence ownership and selection restoration; exercise mount offset/repair persistence refusal, companion rebind, coilover replacement and live seat/reference refresh. Preserve the previous project and assignments on refusal and retain the actual loaded DLL/bundle identity with the result.
2. **Owned Drive recordings:** verify dispatched UUID and instance/revision identity, interruption/recovery, rendered and no-UI modes, and two pinned vehicle revisions. Exercise the current spring/flex/torsion fixture callers and full frame publication with the required rendered review. Retain the complete recording, scorer, review and package receipts before claiming native parity.

The earlier offline integration used neither SolidWorks nor BeamNG. Historical native receipts, measurement dates and assets remain unchanged. Physical material/rupture and strap qualification retain their separate acceptance scopes.

PR #80 and the offline telemetry/experiment integration in [PR #100](https://github.com/mcneds/BeamNG.cad/pull/100) have landed through protected integration. Public main `42632268ace848558b4cf2edd91a000f00ab98fa` matches the approved #100 tree; its [exact-base/head approval](https://github.com/mcneds/BeamNG.cad/pull/100#issuecomment-7505831841) and [hosted checks](https://github.com/mcneds/BeamNG.cad/actions/runs/47983054401) retain the failed producer attempt and successful unchanged-head retry in the [numerical evidence record](https://github.com/mcneds/BeamNG.cad/pull/100#issuecomment-7505335897). Issue #58 remains open for the native queue. [The existing #60 integration record](https://github.com/mcneds/BeamNG.cad/issues/60#issuecomment-7504827097) retains the combined public revision, subsequent landings, final workflow and installer receipts. At #100 the inventory counted 62 operations, 21 executable workers and 182 sidecars. See the [audit](audit.md) for current coverage.
