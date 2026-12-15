# Diagnostic coverage and qualification for #66

Offline review of the add-in and bundled tools at base `8edd713` with the changes in this branch. [Issue #66](https://github.com/mcneds/BeamNG.cad/issues/66) remains open. [PR #102](https://github.com/mcneds/BeamNG.cad/pull/102) supplied the session store and companion traces. [PR #112](https://github.com/mcneds/BeamNG.cad/pull/112) owns the finer appearance calls and recovery option. Its pending behavior is excluded from this assessment.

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

## Acceptance and next evidence

| #66 criterion | Offline decision and evidence |
| --- | --- |
| Logs survive process termination | Passed in controlled console processes, including forced termination inside a delegate and during Python execution. Actual SolidWorks termination remains unverified. |
| Identify last attempted stage or call | Passed for instrumented boundaries. Check the last unmatched native entry, stage and operation ID. A missing return cannot establish the cause. |
| Useful sanitized export | Synthetic privacy, corrupt-record, exception and export tests passed. Five symbolic-link cases skipped on this Windows account. Repeat on a link-capable runner. |
| Reuse across stages | Lifecycle, companion, saved-file failures, owned workers, customization, installation and job command paths use the same record vocabulary and store. |
| Failure isolation, overhead and storage | Unavailable store, post-start write failure, concurrency, rotation and retention tested. Default segment payload is bounded by 16 sessions times four 1 MiB segments. Active slots are protected. Native latency remains unmeasured. |
| Document location, export and limits | [Troubleshooting](../../website/src/content/docs/reference/troubleshooting.md) covers Settings, retention, interrupted sessions, worker exit and save errors. |

Run the [probe and compiled save fixture](README.md) and the compiled [worker smoke test](../Test-Worker.ps1). The managed project revision and opening fixtures check stale input, migration, identity and retry. The job, package, installer and engineering tests use offline fixtures.

### Offline checkpoint, 2026-12-15 UTC

The Debug add-in built with COM registration disabled. The compiled architecture audit covered 28 routes, 28 scenarios, 89 operations, 22 Python workers, 83 saved types and 14 operation factories. The project map verified 182 runtime sidecars.

Both .NET Framework 4.7.2 and .NET 8 passed 26 diagnostic tests each. Each skipped five symbolic-link cases for lack of Windows link privileges. Four supplementary directory-junction checks passed for export, storage roots, missing subdirectories and retention. A junction does not exercise the file-symlink case. The compiled save probe, worker smoke test, project revision and saved-project opening fixtures passed.

Across the adjacent job, storage, package, installer, preview, button, pruning, vehicle diagnostics, contract and map suites, 155 tests passed and one link case skipped. The handbook check and 69-page build passed. Browser tests passed 290 cases and skipped two WebGPU cases. The changed application evidence check passed. The global evidence check still flagged 12 groups with outstanding source reviews outside this change. Their unrelated hashes remain unchanged.

### Native qualification still required

1. Reserve an isolated SolidWorks process and disposable assembly copy. Record the exact DLL, installation receipt, SolidWorks revision and service pack. Confirm the source remains unchanged.
2. With the companion owner, test both appearance settings on the reviewed build. Interrupt only the test-owned host at a known stage. Reopen, export and compare the operation, call and terminal state with an uninterrupted control.
3. Review the archive for private values and compare repeated matched runs with and without recording. Measure elapsed time, UI responsiveness, retained bytes, rotation and cleanup on representative assemblies. Record the agreed performance limit before deciding acceptance.
4. Reproduce the reported crash independently before assigning a cause. Keep this item open if the available evidence only identifies the last attempted boundary.
