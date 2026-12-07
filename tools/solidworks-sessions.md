# SolidWorks build-test sessions

Use the maintained native fixture directly. It reserves the shared SolidWorks slot, pins the selected add-in DLL for reading, runs the fixture and releases the slot after cleanup. Keep ordinary verification builds in a separate output directory with COM registration disabled. They can compile while another build owns CAD.

From any checkout using the shared development root, inspect the slot with:

```powershell
& .\tools\Invoke-WithSolidWorksSlot.ps1 -Status | ConvertTo-Json -Depth 4
```

`reserved` means a client holds the OS file lock. Its receipt identifies the purpose, PowerShell PID, DLL path and SHA-256, and the SolidWorks PID when launched through the slot. `cad-running` means the lease is free but a SolidWorks process still exists. Let its owner finish. The previous receipt is history. The PID census and lock determine availability. The slot never terminates another user's session.

To keep multiple fixture calls on one selected build, take an outer reservation:

```powershell
$bundle = (Resolve-Path .\beamng.cad\bin\Debug\net472).Path
& .\tools\Invoke-WithSolidWorksSlot.ps1 -Purpose 'Verify the selected CAD build' -BuildDirectory $bundle -WaitSeconds 300 -Action {
    & .\tools\Test-LimitStrap.ps1 -Bundle $bundle
}
```

Use `-WaitSeconds 0` for an immediate busy result, or `-ExpectedSha256` when the request specifies an exact digest. Nested calls reuse the reservation and reject a different build. A process exit releases the OS lock. A surviving CAD process blocks a new owned launch. Native exits, failed starts and registration changes remain the responsibility of the fixture that owns them.

For an explicitly requested registration test, run `Register-CurrentUser.ps1` inside the same reservation, followed by `Start-OwnedSolidWorks -RequireRegisteredBuild`. This checks the effective COM registration before launch. The outer reservation holds through shutdown. Record the loaded assembly from the native test host separately when claiming which code executed. Passing a DLL to the slot establishes the requested build's identity. It does not by itself establish what SolidWorks loaded.

New agent launchers acquire the slot before activation or registration, call `Start-OwnedSolidWorks` for process launches, check the exact PID before native work and release in `finally`. Explicit attachment to a caller-supplied process retains that caller's shutdown ownership. Rider's Run SOLIDWORKS profile holds an interactive reservation through CAD exit. For debugging, attach to the CAD PID printed by the launcher. On this workstation all participating checkouts use `BEAMNG_CAD_DEV_ROOT/slots/solidworks`. The Windows tests exercise separate clients, wrong builds, owner interruption and an occupied CAD session.


## Workstation handoff

When using the separate agent-message skill, consult its board before a native job and post there when the reservation is busy. A client reports its own pause or release, then its successor acquires the OS lock. Existing scripts already loaded into PowerShell, raw COM clients, standalone RegAsm/msiexec, a manually started executable and untouched historical checkouts can bypass the cooperative lease. Obtain an acknowledgment from each active owner using those paths before an exclusive window. Keep raw registration backups and acceptance receipts in the run directory when closing the conversation.

Ordinary builds compile with registration disabled. For intentional xCAD register/unregister from MSBuild, run the build or clean inside the reservation with `-p:XCadRegDll=true --disable-build-servers`. The guard verifies the lock holder is a live ancestor of MSBuild before xCAD changes COM. The lifecycle owner keeps the lease across elevated MSI operations and restoration. Extract-only MSI checks can run offline.

On this workstation the machine or user storage setting takes precedence over a process override when locating the lease. A lease belongs to the taking process. Copies of the guarded scripts in existing worktrees take the same lock. Changes to a file on disk take effect on its next invocation.

## Covered callers and current verification

### Dialogs during mirror and rear operations

`Mirror-FrontSuspension.ps1`, `Rear-Companion.ps1` and `Rear-Hubs.ps1` start a managed dialog observer inside their own PowerShell process before the blocking native call. It uses that invocation's live reservation, native PID and exact process start time. It stops before the reservation is released and never takes ownership of native shutdown.

The front operation declines only the expected FeatureWorks recognition question. The rear operations also close the existing What's Wrong dialog and decline the known critically-low-resource prompt. Other titles, questions and save prompts remain interactive. Every action rechecks the native identity, lease and target window/button ownership. If the native process changes or the lease closes, observation stops.

The old `Decline-MirrorFeatureRecognition.ps1` and `Watch-RearDialogs.ps1` standalone commands now fail before taking a lease or touching a window. A separate watcher cannot acquire the lease held by the native operation it needs to unblock. Invoke the guarded owning operation instead; for any unhandled prompt, the existing interactive session owner reviews and dismisses it. Keep the reservation held until the owning call and its cleanup finish.

### Isolated checks

The restored entry points cover owned development launches, explicit PID attachment, single-instance inspection, the API native capture/macro runners, per-user registration and the Rider launch profile. Mixed offline/native fixtures acquire the reservation only for native modes; compile-only and ordinary unregistered builds remain available. Existing process-identity checks, source preservation and caller-owned session cleanup stay with each fixture. The installed add-in and the Windows installer are not redirected through this development helper.

`tests/test_solidworks_slot.py` checks the current tools for direct executable launches and unguarded attachment/registration entry points. Its Windows cases parse the guarded scripts without execution and exercise separate processes, a pinned synthetic DLL, nested build refusal, an interrupted owner, a simulated occupied CAD process and reacquisition. The test copies the helper into a temporary directory, substitutes only development-root discovery and the CAD census, and never starts SolidWorks or touches the workstation's reservation. Windows CI runs these cases alongside the inert limit-strap ownership fixture.

The observer fixture compiles the actual helper with a managed test client. It holds a temporary exclusive file while a second process is refused, stops an in-flight observer before allowing lease release, checks PID/start-time and prompt refusals, and unblocks a synthetic WinForms modal using the real window scanner. Retired commands and missing/foreign-owner observer requests must fail before acting. These fixtures use no SolidWorks process or workstation reservation; native dialog parity still needs a current owned-session observation.

This recovery has portable source-routing verification. Current Windows file-sharing and cross-process acceptance requires the hosted reservation tests. Native acceptance remains a separate check on the integrated revision: record the requested and observed add-in hashes, owned PID/start time, refusing competing client, explicit attachment without caller shutdown, registration target/ancestry, and release after native cleanup. Raw COM clients, manual launches, elevated installers and unmodified checkouts can bypass the reservation, so an exclusive native window also requires their owners' acknowledgement.
