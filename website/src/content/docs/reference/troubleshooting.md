---
title: "Troubleshooting"
description: "Troubleshooting — beamng.cad documentation."
sidebar:
  order: 4
---

Start with the current operation's **Log** and receipt. For an interrupted companion copy, worker failure or save error, open **Settings → Diagnostics** and export the retained session.

| Symptom | Check and recovery |
| --- | --- |
| Add-in commands missing | Check registration/DLL path, adjacent dependencies, enabled add-in and active assembly; restart SolidWorks after DLL changes |
| Python command fails immediately | Select the real interpreter and run the calibration worker's `doctor` action |
| Saved geometry cannot resolve | Open the saved configuration, resolve suppressed/lightweight geometry, and explicitly repair invalid references |
| Tree item highlights but assignment is empty | Select actual body geometry; a tree highlight can differ from the native selection list |
| Component has no bodies | Reference-only planes/sketches cannot be assigned as a physical mesh |
| Duplicate ownership | Separate independently moving owners and remove overlapping assignments |
| Missing material or surface mass | Assign real material data and sheet thickness, or explicitly choose appropriate visual-only treatment |
| `stale_project` while saving an edit | Another window or client changed the saved project. Preserve any unsaved values, reopen the current project, review the changed inputs and reapply the edit. |
| Hull acceptance is disabled | Selection, parameters or source changed; prepare a fresh preview |
| Stale frame or mount-plan hash | Prepare/calibrate again with the reviewed current mounting plan |
| Native mate cannot be imported | Check supported motion, ownership and requested hardpoints; a solved CAD mate is not automatically a supported physical joint |
| Appearance remains old | Saving an assignment does not package it; use **Package saved appearances** |
| `VY node not found` | Inspect mesh/node binding and noncollinear basis; refresh with the appropriate rigid-prop/flexbody representation |
| Blank/missing capture | Inspect the saved image, camera framing and capture diagnostics |
| Installed ZIP looks correct but vehicle is old | Check active user mods folder, unpacked conflicts and currently spawned vehicle; reload/restart |
| Calibration completes but status is limited | Inspect independent qualification fields and rendered-review requirements |
| Vehicle drifts or alignment changes | Compare native motion to the same CAD linkage before altering physical inputs |

## A sensible recovery order

1. Confirm you are using the intended assembly configuration and project.
2. Check inputs and ownership before tuning numerical settings.
3. Refresh/export changed CAD.
4. Regenerate any affected frame or vehicle artifacts.
5. Repeat the failed pilot with the same defined scope.
6. Run the full acceptance suite after resolving failed checks.

Never reuse old geometry just because an STL exists. Do not use example hardpoints or an alignment change to conceal a mismatch to captured CAD.

## Export companion diagnostics

1. Install a development build or release that includes **beamng.cad → Settings → Diagnostics**. Diagnostics begin when the add-in loads.
2. After the affected operation, open **Settings → Diagnostics → Refresh status**. If SolidWorks exited, reopen it and load the add-in first.
3. Choose **Export Diagnostics...** and save the ZIP outside the logs folder before making further attempts. **Open Logs Folder** also lets you inspect the local records.
4. Review the ZIP before sharing it with the action you attempted, the add-in build and the SolidWorks version/service pack. Nothing is uploaded automatically.

Sessions normally live in `%LOCALAPPDATA%\BeamNG.cad\Logs`. If the `BeamNG.cad` application-data directory is a junction or directory symbolic link, new sessions use `%LOCALAPPDATA%\BeamNG.cad.Diagnostics\Logs`. **Open Logs Folder** opens the location selected for the current add-in session. Settings and other data remain in the redirected application-data directory; existing logs are not moved. Restart the add-in after changing the directory layout. Diagnostics remain unavailable if the selected logs path has a redirected ancestor, cannot be written, or has no available session slots.

Each session has a random identity and rolling JSONL files. Defaults retain up to 16 sessions, four 1 MiB segments per session, and remove inactive sessions older than 14 days when a new session starts. Live sessions are preserved. If diagnostics are unavailable, authoring continues and Settings shows that state.

The export contains timestamps, operation identities, fixed stage names, anonymous group/body and appearance/entity/property indices, native return codes, HRESULTs, durations, assembly version/module identity, available source revision, numeric SolidWorks revision, OS version and runtime version. Exception stack context uses module IDs, metadata tokens and IL offsets. It excludes exception text, CAD geometry, component names, persistent references, project/file paths, credentials, worker output and arbitrary files. Old `companion-progress.log` files are not included.

To investigate a worker failure, find the `WorkerProcess` records in the exported session and follow one `operation_id` in sequence. The first stage identifies the launcher or worker family. For a gated Python worker, `WorkerRunning` marks the attempt to release its start gate. A missing `WorkerExit` means the add-in did not record an exit. Check whether the task is still running before retrying.

The `error_code` on `WorkerExit` is the process exit code. A zero exit alone cannot confirm a valid package or a passing vehicle test. Check the build receipt, installation record or job result. A `ProgressFailed` record means the progress callback threw. Its code is an HRESULT and the worker can still succeed.

For a `SavedFileWrite` failure, look for `OpenTemporaryFile`, `SerializeFile` or `PublishFile`. A separate `CleanupTemporaryFile` entry means a temporary file may remain. Keep the original and any backup until you verify the saved project. These records cover the shared file writer during an active add-in session. Separate command-line runs and multi-file transactions can have their own evidence.

A flushed `native_enter` without a matching return identifies a last attempted call. It does not establish the cause of an interruption. A session without a shutdown record may reflect termination, an add-in unload failure or unavailable logging. Rotation can remove earlier context; the ZIP summary flags truncated or omitted records.

## What to include in a report

Include the sanitized diagnostic ZIP, operation, visible error, add-in build and SolidWorks version/service pack. Keep the original project, CAD, manifest and receipts locally so the same inputs can be revisited. Review screenshots and any additional attachments for private data before sharing them.
