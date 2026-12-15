# Diagnostic coverage and qualification for #66

This record covers [issue #66](https://github.com/mcneds/BeamNG.cad/issues/66). It separates the offline review at base `8edd713` from the subsequent controlled SolidWorks checks. [PR #102](https://github.com/mcneds/BeamNG.cad/pull/102) supplied the session store and companion traces. [PR #112](https://github.com/mcneds/BeamNG.cad/pull/112) owns the finer appearance calls and recovery option. Its pending behavior is excluded from this assessment.

## Scope and method

Start with [the workflow owners](../../ARCHITECTURE.md). Inventory tracked C#, Python, Lua and PowerShell under the add-in, bundled calibration sources and installer. Include the new progress adapter. The scan covered 309 add-in files, 77 calibration files and four installer files. Locate process starts, waits, cancellation, file writes, COM entry points, exception handlers and diagnostic calls. Follow the production callers and inspect the handlers, return checks and publication paths. The counts describe search scope. They do not measure runtime coverage. A source review cannot establish the behavior of a particular SolidWorks version.

## Coverage matrix

The ZIP reconstructs only the records in the local session. Receipts, private logs and job databases stay separate. A worker operation covers one launcher invocation. During shutdown the session can end before a background task returns.

| Area and owner | Evidence available | Limits and disposition |
| --- | --- | --- |
| Add-in lifecycle and command groups, `MainSwAddIn` | Host revision, command registration and disconnect have separate operations. The session closes on registration failure and during unload. | Loading failures before OnConnect need host or installer evidence. The managed observer tests thread affinity and exception identity. |
| Settings and discovery, `ExporterSettings`, `ToolDiscovery` | Load errors are visible. The discovery probe waits up to 12 seconds for its process and treats missing optional tools as unavailable. | Empty suggestions are intentional. Avoid recording executable paths and probing output. Descendants keeping redirected streams open can outlive a probe. |
| Projects and migration, `VehicleProject`, `SavedFile`, `SavedFileBatch` | Revision checks, migration backups, staged replacement and rollback. The single-file writer records open, serialization or publication failure and secondary cleanup codes in an active session. | Separate batch recovery errors identify retained files locally. The abandoned mutex handler owns the acquired mutex and releases it in finally. No takeover deadline was added to live edits. |
| Companion creation and update, `ComponentWorkflow.Run`, `AssociationAssembly` | Durable native entry and paired result or error, component/body ordinals, cleanup and terminal outcome. | Best-effort document closing can hide secondary errors. Detailed appearance diagnosis and copied-assembly checks belong with #112. |
| Selection, COM and geometry, `FrameSelection`, `StlAssemblyExporter`, `HullPreview` | Selection validation, geometry outputs and local errors. Companion copy calls have finer coverage. | Transform alternatives, preview hide and redraw catches serve fallback or cleanup. A failed rebuild after lightweight resolution can still leave the resolution message. Verify native results and document ownership before changing cleanup or release ordering. |
| Materials, joints, suspension and driveline, `ProjectMassEdit`, `JointReview`, `JointWorkspace`, `DrivelineCheck` | Reviewed inputs, validators, document stamps and local reports. Scan failures restore previous workspace state. Shared worker and save failures now reach the ZIP. | Live selections and individual measurements outside companion creation lack per-call traces. Preserve native thread and CAD ownership during qualification. |
| Frame preparation, preview and calibration, `prepare_frame.py`, `generation/AlphaWrap.py`, `CalibrationBuilder` | Worker family, launch gate, return code, cancellation or failure. Hull presence, source hashes and fixture review are checked separately. | Invalid cache entries trigger regeneration. Failed fixture remapping can fall back to current fixtures pending review. Inspect review.json before approval. A fixed Blender or CGAL runtime cutoff would interrupt valid long builds. |
| Component and JBeam generation, `component_worker.py`, `components.py`, `vehicle_capture.py` | The common launcher covers 16 call sites across ten files. Generated receipts, manifests and engineering checks retain domain evidence. | A zero exit alone cannot qualify output. Nested Python calls, CLI runs and standalone automation without an active add-in session have no automatic ZIP correlation. |
| Package customization and installation, `ModPackage`, `StaticFrameBuilder`, `PackageInstallation` | Exit codes and output checks. Receipt existence and size precede handoff. Installation verifies the reported receipt hash, installed bytes and any backup. | A nonempty file can still be invalid. Preserve the downstream identity checks. Inspect installation.json and the destination before any retry. |
| Automation and job submission, `VehicleCadIntake`, `VehicleTestJobsForm`, `harness_jobs.py` | Catalog owners validate requests. The panel records command exit and preserves structured failure replies. Request IDs and SQLite state support reconciliation. | The detached executor can outlive the UI by design. Use job status and receipts for its outcome. Do not kill it when the command exits. |
| Scenes, verification and recording, `scene_runtime.py`, `verification_receipts.py`, harness `session.py` | Scene deadline and process polling, evidence joins, session shutdown escalation and archive checks. | Recording completion differs from scoring. No simulator ran. Missing or partial mailbox replies are retried within the scene deadline. |
| Installer and build identity, `installer/build_identity.py`, `DiagnosticRecord.Identity` | Installer receipts distinguish channel and build. Diagnostics include assembly identity, module ID and a source revision if present in the informational version. | Keep the installer receipt separately. The logger does not copy arbitrary installer metadata. No MSI lifecycle or registration changes. |
| Local storage and export, `DiagnosticSession`, `DiagnosticStore`, `DiagnosticActions` | Exclusive leases, rotated segments, bounded reads, sanitized reconstruction, local user-selected export. | Interrupted means no valid close record was observed. Rotation and storage loss can omit earlier context. No automatic transfer. |

## Prioritized findings

| Priority | Evidence and consequence | Decision |
| --- | --- | --- |
| High | The primary worker exited on cooperative cancellation while a child retained the pipes. The original 24-second child held the caller for 24.47 seconds despite the 15-second grace period. | Fixed. The timer now terminates the owned job even after parent exit. The regression uses a 45-second child and checks its exit. Normal completion disposes the timer. |
| High | A read-only staging file made cleanup replace the serialization exception with access denied. | Fixed. The writer tracks ownership, preserves the original exception and records the cleanup HRESULT. The compiled save probe checks unchanged original bytes. |
| High | Reader callbacks could throw outside the worker task. Worker crashes left no durable process stage. | Fixed for synchronous progress callbacks. Only the first reporting failure emits a code per launcher. Pipes keep draining. Exceptions raised later by a posted UI handler remain with that UI thread. |
| High | A successful launcher could return a missing or empty package receipt path. | Fixed for calibrated package and customization handoffs. Missing installation hash is explicit. Receipt content still requires owner validation. |
| Medium | Removing either the stage or outcome from a session end still produced Completed. | Fixed. Incomplete shutdown records are skipped. The local summary and ZIP agree on Interrupted. |
| Medium | Host version could succeed before command registration failed. Job replies could contain failure JSON on a nonzero exit. | Separate lifecycle stages and process outcomes now retain those distinctions. |
| Medium | Some native calls, detached jobs and standalone clients have separate evidence. | Keep process IDs, user data, paths and arbitrary command text out of the export. Join records by operation ID within the launcher. A cross-tool join needs a reviewed opaque identifier in both contracts. Avoid silently changing existing receipts. |

## Acceptance evidence

| #66 criterion | Offline decision and evidence |
| --- | --- |
| Logs survive process termination | Passed in controlled console processes, including forced termination inside a delegate and during Python execution. The controlled SolidWorks test below verifies the in-process companion path. |
| Identify last attempted stage or call | Passed for instrumented boundaries. Check the last unmatched native entry, stage and operation ID. A missing return cannot establish the cause. |
| Useful sanitized export | Synthetic privacy, corrupt-record, exception and export tests passed. Five symbolic-link cases skipped on this Windows account. Repeat on a link-capable runner. |
| Reuse across stages | Lifecycle, companion, saved-file failures, owned workers, customization, installation and job command paths use the same record vocabulary and store. |
| Failure isolation, overhead and storage | Unavailable store, post-start write failure, concurrency, rotation and retention tested. Default segment payload is bounded by 16 sessions times four 1 MiB segments. Active slots are protected. The matched native timing check below covers the cost of recording for this fixture. |
| Document location, export and limits | [Troubleshooting](../../website/src/content/docs/reference/troubleshooting.md) covers Settings, retention, interrupted sessions, worker exit and save errors. |

Run the [probe and compiled save fixture](README.md) and the compiled [worker smoke test](../Test-Worker.ps1). The managed project revision and opening fixtures check stale input, migration, identity and retry. The job, package, installer and engineering tests use offline fixtures.

### Offline checkpoint, 2026-12-15 UTC

The Debug add-in built with COM registration disabled. The compiled architecture audit covered 28 routes, 28 scenarios, 89 operations, 22 Python workers, 83 saved types and 14 operation factories. The project map verified 182 runtime sidecars.

Both .NET Framework 4.7.2 and .NET 8 passed 26 diagnostic tests each. Each skipped five symbolic-link cases for lack of Windows link privileges. Four supplementary directory-junction checks passed for export, storage roots, missing subdirectories and retention. A junction does not exercise the file-symlink case. The compiled save probe, worker smoke test, project revision and saved-project opening fixtures passed.

Across the adjacent job, storage, package, installer, preview, button, pruning, vehicle diagnostics, contract and map suites, 155 tests passed and one link case skipped. The handbook check and 69-page build passed. Browser tests passed 290 cases and skipped two WebGPU cases. The changed application evidence check passed. The global evidence check still flagged 12 groups with outstanding source reviews outside this change. Their unrelated hashes remain unchanged.

### SolidWorks procedure, 2026-12-15 UTC

Use the [exclusive slot](../solidworks-sessions.md) with a registration-disabled build on a hidden desktop. Keep the normal session catalog protected from rotation during the check. Run the [native macro host](../api_campaign/NativeCaptureHost.cs.in) in a fresh application domain and verify that the process ID matches the reserved SolidWorks instance, the thread is STA and the loaded library matches the pinned build. Use a fresh synthetic three-box assembly and the two groups from the opening of `WorkingAssemblyTest.BodyRemoval` in [the working assembly fixture](../Test-WorkingAssembly.ps1). No user CAD is needed.

1. Bind the fixture session to a disposable log directory inside that domain. Record the numeric host revision. Invoke production `AssociationAssembly.Create` directly on the owning thread. Compare the saved source part, assembly and project hashes before and after. Require a receipt and a saved assembly with two top-level components for each completed copy.
2. For the controlled interruption, verify ownership against the launch PID and start time. Observe the session file from a separate reader in the owned host. Stop only that test process immediately after a complete `native_enter` line for `NewAssemblyDocument` with no following return. Reject the trial if that call returned or if the process exited before the marker. The test measures survival of the last attempted call, including the interval just before dispatch.
3. Start another reserved SolidWorks process with the same DLL. Use production `DiagnosticStore.Export` against the stopped session. Compare the random session, operation and call IDs to the pre-exit observation. Require one unmatched entry, one unfinished operation, no skipped records and a continuous sequence. Check ZIP entry names, schema fields and absence of fixture names, group names, assembly and part extensions and machine paths. Compare with a completed operation. This exercises the export service directly. No Settings click or installed MSI lifecycle is inferred.
4. On a separate host, warm up with one pair, then time five matched pairs on the same source. Alternate pair order. Each sample uses a fresh destination and session. Time the production Create call through its return, excluding host startup, session setup, export and closing documents. The control attempts to start the same logger on an occupied file and verifies logging is unavailable. Both modes include instrumentation. The preselected check allows up to 15% higher median elapsed time with writable storage. This is a local regression limit for a small assembly. It measures the cost of recording on this machine.

The first candidate at `468940cb` recovered an interrupted call but failed the timing check. The control median was 1,841.328 ms and the writable median was 2,250.144 ms, an increase of 22.2%. The original stream requested write-through on every event in addition to explicit durable flushes. The revised stream keeps a disk flush for critical boundaries and makes routine returns and progress visible through the OS cache.

### Controlled host results

SolidWorks 2025 SP5 reported revision `33.5.0`. The registration-disabled Debug assembly built at `ff383224b14913c7922fd08c8187c6c40de247e7` had SHA-256 `650b5929b2481d2b1d9b619de95ac0ab1b9a5fea54a9d7d668430bc264e7f7a1`. The in-process assembly identity matched the slot pin. The installed add-in registration stayed in place. The native macro used a temporary test class and an isolated log store. The trial used this branch's normal appearance path. The proposed appearance controls in #112 were outside its scope.

| Five measured copies, milliseconds in run order | Median |
| --- | --- |
| Unavailable storage — 1719.691, 2064.226, 1990.870, 1717.296, 1772.138 | 1772.138 |
| Writable storage — 1934.860, 1954.543, 1927.452, 2097.396, 2436.574 | 1954.543 |

The median increased by **10.29%**, within the preselected 15% bound. All twelve copies including warm-up saved two components and preserved the synthetic inputs. Each writable session recorded 114 matched native calls. Its event file used 90,847 to 90,855 bytes. No writable operation ended in error. The unavailable store produced no recording. Storage rotation and retention are covered separately by the process fixtures. The sample does not bound individual outliers, larger assemblies or UI responsiveness.

After the forced exit, a separate SolidWorks process loaded the same DLL and exported the interrupted session. The ZIP contained 174 contiguous events, zero skipped records, one unfinished operation and one unmatched `NewAssemblyDocument` entry. Its call, session and operation identifiers matched the marker. The summary classified the session as Interrupted. No private fixture markers were found. The restart control produced a completed companion with 114 paired native entries and returns. The reserved hosts exited and the installed registration was unchanged.

### Original report

The experiment deliberately stopped a host. It did not reproduce the external user's intermittent failure. The companion investigation in [#112](https://github.com/mcneds/BeamNG.cad/pull/112) reports an earlier server fault during render-material attachment as well as a separate missing material template. Neither establishes what happened in the original user's session. Keep appearance recovery and release decisions with that investigation. The acceptance decision here covers the ability to recover useful diagnostic evidence.
