# Automation API campaign

Import external telemetry, compare saved responses, and prepare replay controls or sweeps with the [offline experiment workflow](offline-experiments.md). The complete synthetic example also runs through the existing MCP server.

Start each continuation with [the goal prompt](GOAL.md), the active milestone, and the [decision-changing insights](key-insights.md).

The first six milestones in [checkpoint.json](checkpoint.json) cover one engineering workflow, from CAD capture through three revision-linked driving recordings. Each row has an acceptance criterion. The dashboard counts each verified row once. The fraction measures milestone completion. Milestones can take different amounts of engineering time.

Read the shipped `FramePipeline/api_operations.json` or run `python -B vehicle_capture.py describe` to discover execution hosts, live context, required inputs and accepted provenance before starting SolidWorks or BeamNG.

## Harness jobs, clients and capability intake

Use the calibration Python interpreter for planning and execution. From the shipped `FramePipeline` directory, these PowerShell commands run one test. Supply the actual paths and values for the capitalized variables. The job store and owned game profile belong under the development run directory.

```powershell
python -B harness_jobs.py test.plan $Package --revision $Revision --scenario acceleration --repeats 1 | Set-Content -Encoding UTF8 $Plan
$job = python -B harness_jobs.py test.run --store $Store --plan $Plan --package $Package --game $Game --profile $Profile --request-id $RequestId | ConvertFrom-Json
python -B harness_jobs.py job.status $job.jobId --store $Store
python -B harness_jobs.py test.result $job.jobId --store $Store
```

Submission returns a durable job ID. Use `--wait` for terminal execution, or `job.cancel JOB --store STORE` from another process. The default Drive startup allowance is 180 seconds. Override it with `--startup-timeout SECONDS` for a cold profile. Reissue an interrupted submission with exactly the same arguments and request ID to reconcile its committed receipts. An incomplete attempt retains its evidence and returns a failure. Inspect its session before starting a fresh request. The result distinguishes recording completion, scenario score and qualification. For an agent with the optional official Python MCP SDK (`mcp>=1.12,<2`), launch [harness_mcp.py](harness_mcp.py) over stdio with `--store STORE`. Its status and result tools open that store read-only.

New plans record the Python and NumPy versions used by the scorer. Execution checks those versions before launching Drive. Version 1 receipts retain the plan fields originally submitted.

To check whether a revision settles after spawning, use `--scenario settle` at planning time. From the repository root, an engineer with the MCP SDK can retrieve the scored repeats through the read-only server.

```powershell
python -B tools/api_campaign/review_settle.py --store $Store --job $job.jobId --revision $Revision
```

Exit 0 means every requested repeat passed the settle scenario. Exit 1 accompanies a report with a failed scenario. An invalid job, revision or incomplete review returns an error. Read `failedChecks` and the scorer's reason for each repeat. A pinned limit is shown when the original plan recorded it. The settled relative node speed and vehicle drift are separate checks. The report carries the observed vehicle identity, recording and qualification status, and receipt and telemetry hashes.

The [wishlist](wishlist.json) is a versioned, transferable backlog. Add one item per engineering decision under [its schema](wishlist.schema.json). Give it a stable ID, consumer, owning layer, data direction, required inputs, expected result, existing source, milestone and an acceptance case that can fail. The states are candidate, planned, implementing, available and deferred. Keep the ID when refining an entry and document a scope restriction in its acceptance case. The shipped operation catalog and the evidence-backed dashboard establish availability and progress independently of wishlist size.

## Using the in-game variant client

Copy the contents of the shipped `FramePipeline/game_ui` folder into `current/mods/unpacked/beamng_cad_api` in the chosen Drive profile. Add **BeamNG.cad variants** from the game's UI Apps menu and load a revision-marked vehicle. Start the companion with the calibration interpreter in `FramePipeline`:

```powershell
python -B game_variant.py --parent $ParentPackage --capture $CaptureManifest --snapshot $CaptureSha --outputs $NewBuildDirectory --mailbox "$Profile/current/settings/cad-variants" --cgal $CgalPython
```

The operation catalog's `parameters` section names each supported field and its inspect, preview, offline build and save operations.

Each `--parent` registers one exact build. The companion also resolves children it has built in its own output directory. Inspect shows the live vehicle's device and revision. Try ratio changes the shaft reduction on the stopped vehicle and recalculates the powertrain inertia. Saving asks the headless builder to regenerate the complete drivetrain from the parent's pinned capture, including derived clutch and parking-lock settings. Preview is temporary. The initial save operation accepts direct ratio builds from the same capture. A parent with unrelated package edits requires a build contract that can reproduce those edits. Load child mounts the returned package and waits for revision confirmation from the new instance. The companion's mailbox and job store are local to the selected profile.

Use `node tools/api_campaign/check_variant_app.cjs GAME_DIRECTORY` from the repository root to exercise the app with Drive's AngularJS and Chromium. The separate `check_game_variant.py` verifier exercises the game operations against two registered package revisions and checks the child observed after activation.

## Capture contract v1

The capture directory contains a UTF-8 `capture.json`. Its format is `beamng.cad.capture`, its integer version is 1, and its identity is SHA-256 over the **exact manifest bytes**, including whitespace. The manifest identifies the existing 32-character project ID and source configuration. Each file has a case-sensitive artifact ID, a kind, a portable relative path, and the SHA-256 of its raw bytes. Paths resolve from the manifest directory. The inventory includes each file separately, including sidecars. Keep schema changes to the saved vehicle project independent of the capture envelope.

The [fixture](../../tests/fixtures/capture-v1/capture.json) contains a version 3 project, a geometry index, and a binary triangular mesh. The C# and Python readers verify the declared files. Build readiness also requires a vehicle-specific dependency inventory and the existing frame, joint and driveline checks. One example is the calibration record's generation path. The current frame compatibility check reopens both `cad_source.dae` and `material-snapshot.json` there. Other inputs include reviewed definitions, member and coilover geometry, texture files and any referenced numerical mass plan. A relocatable build needs explicit bindings for each applicable dependency while preserving original receipt bytes.

`python -B beamng.cad/FramePipeline/capture_manifest.py publish INVENTORY NEW_DIRECTORY` copies the declared inputs, verifies the staged bytes, and publishes the complete directory. `verify NEW_DIRECTORY/capture.json --snapshot SHA256` checks the pinned manifest and every listed input. Both commands return JSON and a nonzero exit on failure. This low-level command accepts a prepared inventory. In SolidWorks, the Build page and the native automation entry point prepare the inputs from the active document and publish the verified capture.

When refreshing a component that records native CAD moments, the add-in reads its live geometry and material assignments. An unassigned solid can use its current part-document density and native volume. For a sheet with no CAD density, a saved provisional density applies only to its listed body IDs. The geometry record identifies the source. The calibrated frame uses its existing geometry and material compatibility checks.

## Reproduce the portable contract check

From the API worktree in PowerShell, run:

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName api-capture-contract
$output = Join-Path $env:BEAMNG_CAD_RUN_ROOT bin
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$output/"
if ($LASTEXITCODE) { throw 'Add-in build failed.' }
& .\tools\Test-PortableCapture.ps1 -AssemblyPath "$output/beamng.cad.dll"
```

## Record a decision

[Control routes](control-routes.json) traces the 167 entries awaiting review on `fe1ec28`. Search by stable button ID and follow each `sites` entry to `beamng.cad/<owner>.cs` and the text following the colon. The joint workspace and driveline share `bind-reviewed-joint` but bind different objects. Keep both contexts. Each `check` describes the comparison still required or a regression to preserve after promotion.

For the editor checks, run `tools/Test-Driveline.ps1` and `tools/Test-CoiloverAssignments.ps1` in separate Windows PowerShell STA processes. Supply the registration-disabled build with `-OutputDirectory` and a different new fixture folder with `-Destination` for each. Opening and cancelling **Name and settings** must preserve the selected device, graph draft, write count and project bytes. **Keep current values** must preserve manual edits, both saved springs and the project file. The original CAD pick was saved before review. Cancelling the review cannot undo that save.

Use [button help](../../beamng.cad/UI/button_help.json) for current coverage. A trace records where to look and what to test. Only a public mapping identifies a supported operation. Keep historical links outside the live inventory and retain a route after its implementation changes. Update the owner and check when the caller changes. Run `python -B -m unittest discover -s tests -p test_button_reference.py` to catch missing planned IDs, invalid sites and retired controls returning to discovery.

The [automation reference](../../website/src/content/docs/reference/automation-api.mdx) covers request direction, execution hosts, expected inputs, receipts and client entry points. In SolidWorks, focus a workspace button and press F1 for its handbook entry. Ctrl+F1 copies the direct link. Ctrl+click a native command bar action for its entry.

The MCP server exposes read-only results by default. Configure `--executor-python` to submit builds or prepare tests, and `--game` with `--profile` to submit tests and sweeps. Supply `--cgal` when generating a package that requires it. On Windows, pass the development storage environment, including `BEAMNG_CAD_DEV_ROOT`, `BEAMNG_CAD_RUN_ROOT`, `TEMP`, `TMP` and `LOCALAPPDATA`, to the stdio process. Batch MATLAB callers can add the `matlab` directory to the path and call `beamngJob(python,"job.status",jobId,"--store",store)`. Each adapter returns the public job receipt.

For a full saved vehicle, use `python -B beamng.cad/FramePipeline/vehicle_capture.py capture PROJECT --configuration CONFIG --output CAPTURE`. For an offline build, use `build CAPTURE/capture.json --snapshot SHA256 --output REVISION --cgal CGAL_PYTHON` on the same entry point. The build privately stages the pinned files, binds frame, material, geometry and texture references, and calls the normal vehicle worker. The private capture can contain historical CAD provenance and machine paths. Each geometry index must identify the requested assembly configuration. Recapture a missing or mismatched index in SolidWorks before publishing or building.

The add-in Build page exposes **Publish vehicle capture**. Automation hosts use `SolidWorksCaptureApi.PublishAsync` on their SolidWorks STA with a running message loop, the specific project and assembly paths, expected configuration, fresh output directory and cancellation token. Native validation uses an owned read-only SolidWorks session and a copied project. To exercise the publisher on its owning STA, initialize development storage and run `Test-NativeCapture.ps1 -InProcess -BuildDirectory BIN -ProjectPath PROJECT -Configuration CONFIG` in Windows PowerShell STA. The harness launches a read-only assembly in an owned SolidWorks process and verifies the branch DLL path, native PID and wrong-context outcomes. It removes its temporary per-user test class when the operation returns. The checkpoint records current verification coverage.

For the tagged CAD refresh fixture, initialize development storage and use `python -B tools/api_campaign/check_tagged_refresh.py prepare SOURCE RUN/input.json` with the archived vehicle project identified by `sourceFixtureSha256` in the gate receipt. Supply that input to `Test-NativeCapture.ps1 -BuildDirectory BIN -ProjectPath RUN/input.json -Configuration Default -TaggedCadSwitchDocument SECOND_ASSEMBLY`. Use a second saved assembly for the live switch. The harness launches an isolated, read-only session and invokes the button and API on its owning STA. Run `check_tagged_refresh.py compare RUN SOURCE RUN/comparison.json` to verify the retained geometry, six native mount positions, inventory and historical package.

Use the same two-component input with `Test-NativeCapture.ps1 -BuildDirectory BIN -ProjectPath RUN/input.json -Configuration Default -EstimateComponent HOOD_ID` for component estimates. The normal Hull preview button and the native client each write a receipt beside the exported geometry. The check exercises cancellation and a concurrent edit after CAD export. The private worker must also reject the hood project if its geometry directory is replaced with the halfshaft’s.

Resume from the checkpoint's next check. Use an isolated output directory and profile. Save the full log locally. When the evidence satisfies a milestone's acceptance criterion, add a compact decision under `evidence/` with the gate ID, fixture, runtime, checks and run or receipt identity. Reference it from that milestone and advance the checkpoint time and next check. On a blocker or regression, update the next check and retain historical evidence. Remove the active evidence reference if the current result no longer meets the criterion.

Preview the projected report with `python -B tools/api_campaign/report.py`. Publish a reviewed change with `.\tools\api_campaign\Publish-Checkpoint.ps1`. The branch sends labels, verified states, checkpoint time and next check to the existing owner-authenticated dashboard. The Worker acknowledges the digest read back from its architecture record. Driving reports use a separate record and publisher. Anyone with the owner's dashboard session sees the new checkpoint on the next 30-second refresh. Updating a milestone requires publishing a checkpoint. Only changes to the dashboard code require a Worker deployment.

Maintain the dashboard Worker and assets on the branch that includes the architecture route when deploying UI changes. Before integrating with the driving branch, reconcile any later edits to its dashboard against the shared dashboard source baseline.

The Build page also offers **Build final-drive variant from capture**. Select the manifest and enter the stable reduction device ID and ratio. The managed entry point is `CapturedVariantApi.BuildAsync`. The equivalent CLI operation is `vehicle_capture.py build CAPTURE/capture.json --snapshot SHA256 --device DEVICE_ID --ratio RATIO --output REVISION --cgal CGAL_PYTHON`. Each successful request publishes `capture-build.json` in its revision directory. For reproducible packages, invoke the CLI with the calibration Python interpreter selected in the add-in settings, the same CGAL worker, and matching solver environment. The receipt includes Python and dependency versions.

For a runtime recording, use `runtime_record.py REVISION --revision REVISION_ID --scenario acceleration --game DRIVE_ROOT --profile OWNED_PROFILE --output NEW_RUN`. The recording API verifies the ZIP and extracts its listed assets into a private staging directory. The run receipt records the revision and ratio observed in the spawned vehicle. The checkpoint records current live coverage. A package editor such as appearance replacement writes the resulting revision to `manifest.json` under `api_variant.revision`. Read that value before recording the edited package. Historical API packages with version 1 physics snapshots require their original `capture-build.json` to identify the ZIP. Rebuild a historical derivative whose archive has no matching receipt.

For the complete acceptance run, close SolidWorks after publishing the capture. In a development storage session, run `Test-RecordedSweep.ps1` with the capture path and SHA-256, stable reduction device, three ratios, calibration and CGAL Python executables, game directory, and the shipped `FramePipeline` directory. It builds all three packages, runs the same scenario for each in its own recordings directory and checks their receipts against the immutable capture. It writes the results to `sweep/sweep.json` in the run directory. To retry recordings in a fresh run, pass `-PackageRoot` with the directory containing the three completed `ratio-*` packages. Each receipt must match the requested pin, stable device ID and ratio. The runtime verifies the exact ZIP before loading it.

### How the dashboard scores evidence

The progress bar counts completed milestones. Portable capture, runtime identity and the recorded sweep require pinned checker receipts in `receipts/`. The runtime identity receipt contains the two recording receipts, the mismatch check and its completion. Its workstation path is omitted. For recording milestones the checkpoint also pins the original build receipts in `receipts/builds/`. The publisher checks the revision, ZIP, capture, authored device ID, runtime device name and signed effective ratio against the build. The sweep checker compares the requested ratio with the positive build input and the compiled and observed ratios with the signed build output. A failed driving score is retained independently of recording completion.

Offline vehicle inputs, native capture and the headless variant sweep combine multiple experiments and engineering review. The dashboard labels those decisions manually reviewed. Missing or contradictory machine evidence displays as failed, and milestones awaiting evidence display as pending.

### Compare saved removals

Run `Test-ProjectRemoval.ps1 -BuildDirectory BIN -Destination NEW_FOLDER` on
a private Windows PowerShell STA desktop with a registration-disabled build.
Check the three receipts, selected IDs, saved and backup bytes. Compare
the surviving group's physical and appearance references, body ID, source
documents and configurations with the original after each caller. Filter to
two groups and rename the second out of the filter. Click Remove component
and accept the pending edit. Require only the rename to persist, with both
groups, their points and their fasteners intact. Verify a
bound automatic point survives removing its fastener and that removing
the point itself is refused. The same fixture opens both copied-body
confirmations and accepts and cancels each. This exercises the decision
boundary only. Run the following four native cases for current-build
evidence of actual visibility, backup and recovery.

### Reproduce component assignment and companion exclusion checks

For source assignments, prepare the saved hood fixture with `python -B tools/api_campaign/check_physical_assignment.py prepare SOURCE RUN/input.json`. In an isolated development run, call `Test-NativeCapture.ps1 -BuildDirectory BIN -ProjectPath RUN/input.json -Configuration Default -EditAssignmentComponent 26ecfbb6cd714a50a73292a605624bee -PickFixture SOURCE`. Compare the six reopened saves with `check_physical_assignment.py compare RUN RESULT.json`.

For copied bodies, run `tools/Test-WorkingAssembly.ps1` from Windows PowerShell STA. Supply the branch build directory, a fresh destination, and either `-BodyRemovalTest` or `-BodyRemovalRecoveryTest`. Run each mode once with `-BodyRemovalClient button` and once with `-BodyRemovalClient api`, one native host at a time. Use destinations `RUN/button/BodyRemovalTest`, `RUN/button/BodyRemovalRecoveryTest` and their `RUN/api/` equivalents. The fixture creates its own CAD, preserves a native mate and sketch, and reopens the saved assembly. Compare the four runs with `python -B tools/api_campaign/check_companion_exclusion.py RUN RESULT.json`. The output contains stable body IDs and file hashes. Raw CAD and backups stay in the development run.

To compare named group creation, pass `-CreateNamedGroups -GroupWorkingProject WORKING_PROJECT` to `Test-NativeCapture.ps1` with the archived hood and halfshaft project, branch DLL and Default configuration. Supply a working project from the companion fixture for the source-only blocker. The external client exercises the managed operation before the fixture starts SolidWorks. The native caller uses the actual New component dialog. Compare the four reopened projects and receipts with `python -B tools/api_campaign/check_group_creation.py RUN RESULT.json`.

For visual assignments, use the same archived hood and halfshaft project. Pass `-VisualAssignment -TaggedCadSwitchDocument SECOND_ASSEMBLY` with the Default configuration. The fixture selects the halfshaft body for the hood's visible mesh in two identical project copies and inspects both saved assignments after reopening. Run `python -B tools/api_campaign/check_visual_assignment.py RUN RESULT.json` to check physical ownership, the stale package data, both callers' project hashes and the reopened native body identities.

For appearance alignment, use a reopened project from the visual assignment fixture with the hood's saved visible mesh. Pass `-AppearanceAlignment` to `Test-NativeCapture.ps1`. The external PowerShell caller exercises a mixed-axis rotation, an absolute reset and the input blockers. The native host opens the alignment dialog for those same poses and checks dismissal and a concurrent save. Compare the project bytes, transforms and raw receipts with `python -B tools/api_campaign/check_appearance_alignment.py RUN RESULT.json`.

For appearance packaging, use `python -B tools/api_campaign/check_appearance_package.py prepare ALIGNED_PROJECT INPUT.json` to apply the verified visual edit to its physical baseline snapshot. Pass the resulting project to `Test-NativeCapture.ps1 -PackageAppearances -Configuration Default` in an isolated run. After the native host exits, run `python -B tools/api_campaign/check_appearance_package.py compare RUN RESULT.json`. The checker reads the saved projects, all ZIP members and the actual rigid prop binding. It compares transformed STL vertices with the packaged COLLADA positions in metres and verifies the recovered worker run.

For template reset, use `python -B tools/api_campaign/check_template_reset.py prepare TEMPLATE_RECEIPT INPUT.json` with the reviewed Mochi template. Pass the resulting project to `Test-NativeCapture.ps1 -ResetTemplate -Configuration Default`. The external PowerShell client exercises the operation before the fixture opens the dedicated SolidWorks process. After the button run, use `python -B tools/api_campaign/check_template_reset.py compare RUN RESULT.json` to verify every component, hardpoints, project backups, ZIP member payloads and JBeam after reversing the namespace change.

For template import, use `tools/Test-VehicleTemplateUI.ps1 -ImportOnly` with the reviewed template receipt, unregistered branch build and a fresh destination under the run. The picker fixture dismisses, retries after an intervening edit and chooses the actual template on its final attempt. From a separate PowerShell process run `Test-OfflineTemplateImport.ps1 -RunDirectory DESTINATION -BuildDirectory BIN -TemplateReceipt RECEIPT`. Keep the picker log at `result.log` in the destination's parent directory and run `python -B tools/api_campaign/check_template_import.py DESTINATION BIN RESULT.json` to check the reopened projects, inputs and package payloads.

### Compare a saved frame

In isolated development storage, build with registration disabled into BIN.
Run `tools/api_campaign/Test-SavedFrame.ps1 -BuildDirectory BIN -Destination NEW`
from Windows PowerShell STA on an inactive desktop. The managed fixture checks
the real Frame editor, command handler, Components button and a separate public
client. Retain the four receipts in NEW. The test assembly has no native CAD.
For all three highlight callers, simulate a missing and a mismatched occurrence.
Require refusal and the original selection. For assignment, start with a
lightweight component and require zero loads on a rejected project revision,
identity, working copy or saved owner. Compare the project and backup bytes.

In a release-owner SolidWorks slot, use disposable copies with two configurations
and repeated occurrences. Record the host version, document, configuration,
update stamp, saved preparation and project digests privately. Compare panel
and command-bar highlights with the public call, including selected persistent
references, item count and expanded body IDs. Start with a lightweight part
and compare Load frame data and the client, including load state, restored
selection, material digest and density in kg/m³. Check that stale input cannot
resolve it. Restore the input project for each
caller. Assign once, then change the saved selection and repeat. Reopen after a
restart and compare role, component and body IDs, grid, distances in metres,
orientation, symmetry, ratios and both file digests. Confirm the preparation
and other configuration are intact. Repeat with a working copy, stale pins,
a foreign body and changed configuration. Require unchanged project and backup
and restored selection on failure. Keep calibration and Drive acceptance open.

### Compare graph drafts

From a development run, build with registration disabled and substitute the output directory for BIN. Use an unused directory under the run for CASE. Run each caller in its own Windows PowerShell STA process on a separate, inactive Windows desktop. Use a window station that supports Windows Forms dialogs. A noninteractive station blocks the pending-changes prompt.

```powershell
python -B tools/api_campaign/check_driveline_draft.py prepare CASE
foreach ($caller in 'Client','Panel') {
    powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/api_campaign/Test-DrivelineDraft.ps1 -BuildDirectory BIN -Destination CASE -Caller $caller
    if ($LASTEXITCODE) { throw $caller }
    python -B tools/api_campaign/check_driveline_draft.py preserve CASE
    if ($LASTEXITCODE) { throw 'Unexpected input write' }
}
python -B tools/api_campaign/check_driveline_draft.py compare CASE
```

The editor opens real dialogs on the fixture thread. Leave that thread's dialogs to the fixture. The client uses only the public assembly. Compare the complete draft receipts, selected records, graph digests, metre values and hashes of every input file. Only newly allocated IDs may differ. Require a one-to-one mapping and the same references on every port, shaft and connection. Retain the separate Apply, live CAD resolution and runtime checks.

### Compare Check graph

Use a registration-disabled build in BIN. Run on a separate inactive Windows desktop with Windows Forms dialog support. The development Python environment must be able to import the component worker dependencies. Use a fresh CASE under the development run.

```powershell
python -B tools/api_campaign/check_driveline_routes.py prepare CASE
if ($LASTEXITCODE) { throw 'Fixture failed' }
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/api_campaign/Test-DrivelineRoutes.ps1 -BuildDirectory BIN -Destination CASE
if ($LASTEXITCODE) { throw 'Graph check failed' }
python -B tools/api_campaign/check_driveline_routes.py compare CASE
if ($LASTEXITCODE) { throw 'Route comparison failed' }
```

The managed assembly fixture supplies the document and generated points. The production button and public client use the real worker. Compare the four report files, route direction, ordered sections, owner, project and graph hashes, positions in metres and backups. Check that exchanging output indices, shaft lists or targets fails. The locked-project case must leave no published report. Cancellation and a proposed clutch repair must stop before execution.

For native acceptance, the SolidWorks session owner opens a disposable assembly copy with a saved graph and persistent centre and axis references. Record its path, configuration, update stamp and project hash privately. Move a referenced occurrence by a known distance and rebuild. From identical starting bytes run the button and then the client on the owning STA. Compare resolved coordinates in metres, refreshed anchor IDs, route contents and report digests, project bytes and backups. Change configuration during the worker, then repeat with a suppressed reference. Require an actionable refusal, unchanged project and no new report in each case. Check hover, F1 and Ctrl+F1 on the graph command. Record the build and fixture revisions. Retain separate generation and Drive checks.

### Compare moving body classifications

Build with registration disabled in development storage and run
`tools/api_campaign/Test-MovingMembers.ps1 -BuildDirectory BIN -Destination DIRECTORY`
in Windows PowerShell STA on an inactive desktop. Restore the same saved
project before clicking through Components, coilover setup or the steering
rack editor. Check the public client against each editor for the inspected
body IDs, selected occurrences, zoom request, draft rows and saved members.
Compare the backup, project revision and repair flags. Verify refusal for
changed CAD or project, mismatched owner and a locked project. Preserve the
scan on unchanged membership.

With the release owner, repeat on a disposable saved assembly with a
multi-body coilover and rack. Record the build, configuration and stamp.
Use two occurrences of the same part. Highlight and zoom to each and verify
the actual occurrence and camera. Change the classification, reopen and
compare the same member IDs with the restored client trial. Check stale
references and a suppressed occurrence. Reserve separate evidence for
companion creation, native mate compilation and physical acceptance.

### Compare frame attachment batches

Run `tools/api_campaign/Test-FrameAttachments.ps1 -BuildDirectory BIN -Destination DIRECTORY`
on an inactive desktop with a registration-disabled build and an unused
destination. Compare the managed checklist and public client after restoring
the fixture. Check the duplicate labels, hidden drafts, project revision,
backup, changed groups, modes and weld review after reopening. Refuse a
mixed invalid batch, a stale revision and a locked project without writes.
Verify both callers reject attaching only the parent or releasing only its
dependent child. Follow a separate-mode save from a second client with an
unrelated edit in the first and check that both changes survive.

For native acceptance use a disposable assembly and the release owner's
SolidWorks session. Record the add-in revision, project ID and digest,
active configuration and model stamp. Assign a frame, accessory and CAD
mass panel. Give two groups matching labels, connect a pair of points
and record their identities and separation in metres. Use the attachment
checklist and repeat through the public client from restored inputs.
Verify saved group identities, inactive fasteners in fixed mode and
reactivation when separate, pending weld review and unchanged geometry.
Repeat with a multi-body plate and a housing that owns only a wheel.
Confirm the unavailable modes, then assign a single CAD-mass panel body
and a non-wheel device in the authored fixed-axis graph and repeat.
Switch configurations and projects while a draft is pending. Check both
files and backups. Verify contact, approval and downstream behavior separately.

### Compare joint decisions

Run `tools/api_campaign/Test-JointDecisions.ps1 -BuildDirectory BIN -Destination DIRECTORY`
with a registration-disabled build on the background desktop in Windows PowerShell
STA. Use an unused directory. Compare production clicks with the independent
client, including the midpoint, retained anchor ID, whole groups and moving
members, limits, saved parameters, project and backup. Check rejection before
writes for stale scans, wrong owners, shared datums, invalid input and locks.

For native acceptance have the SolidWorks owner use disposable copies of the
same assembly and project with a reviewed mate pair and a mount request.
Record build, input hashes, document, configuration, stamp and selected
persistent references. Capture the same two points, approve the scanned
joint and replace the non-rack table by each route, reopening after each save.
Compare point and motion in SI units, component, member, mate and binding IDs,
effective parameters, saved and backup hashes, and receipts. Highlight a
captured point, a mate pair and a physical group. Repeat with two placements
of the same subassembly and a grounded assembly datum. Confirm each nested
selection resolves in the intended instance and the datum selects assembly
geometry while its physical owner remains the fixed frame. Rescan older
records that lack root references. Verify zoom and restoration of a marked
selection after one entity fails. Test one scanned angular limit in radians
on a hinge and one distance limit in metres on a slider. Swap the limit types,
change the bounds, add a second limit and reassign one occurrence to a moving
member without rescanning. Both routes must refuse each edit. Rebuild the model
between scan and approval, then try a shared mount and a foreign selection.
Require actionable refusals and unchanged project, backup and CAD. Exercise
hover and F1 on each control and verify the operation and reverse links.

### Compare reviewed joint bindings

Start an isolated development run. Build the add-in with registration disabled.
On an inactive desktop in Windows PowerShell STA, create an empty fixture
directory and run `tools/api_campaign/Test-JointBindings.ps1 -BuildDirectory BIN -Destination DIRECTORY`.
A public client and the production editors each start from the same project bytes.
The test reopens the saved data and compares both hashes, the backup, the
receipt, SI centre and axis, point mode, owners and retained links. It also
exercises cancellation, unsupported and unresolved joints, ownership errors
and stale revisions. Use the development Python environment. The script runs
the production hardpoint resolver on all eight saved snapshots and the
driveline resolver on the full endpoint graph. Compare the retained and
reflected sites with the receipt and distinguish the effective port axis
from the reviewed joint axis. Require refusal before saving for off-axis
sites, coincident axis points, stale or foreign members and a source change
that would invalidate another mirror. Keep fixture files and receipts private.

For live qualification, coordinate a SolidWorks slot. Use disposable copies of
an assembly and saved project with a reviewed native mate, paired hardpoints
and a driveline port with an assigned moving member. Record the build,
configuration and update stamp. Verify both binding pickers, a captured point,
the joint centre, a mirrored point, both batch directions and removal. Repeat
through a separate client on a restored copy. Reopen and compare bindings,
selected owners, saved revisions, metres, axis direction and preflight results.
Reassign the member and suppress a mate in separate trials. Refresh the scan
and confirm the stale binding cannot be saved. Retain generation and runtime
acceptance separately.

### Compare port and shaft measurements

Run `tools/api_campaign/Test-DrivelineDatums.ps1 -BuildDirectory <registration-disabled-build> -Destination <unused-folder>` with Windows PowerShell STA on an inactive desktop in development storage. Compare endpoint owner highlights, both torque ends, centres, midpoint, axis, reaction point and optional clearing. Capture the cylinder and caps in torque order. Compare metres against the editor in millimetres, inspect new IDs on reload and match all other project fields. Reject changed selections, stale geometry, coincident points, foreign bodies, ambiguous shaft ownership and locked saves. Move, suppress or reassign the retained centre before setting an axis. Repeat with a retained axis point when replacing a centre. After selecting all three shaft datums, switch to a fork of the same assembly with the same shaft ID. Require an empty measurement editor and refusal of the old save. Compare both projects and their backups byte for byte.

For native acceptance use a disposable assembly with two assigned housings and a separate physical shaft. Pin the document, configuration, project, graph and torque direction and record the update stamp. Restore the same files and selections before each caller. Verify persistent references after reopening, including the positions of both caps transformed from the CAD placement. Repeat the retained-point and fork checks above in the standalone editor. Suppress the shaft, exchange owners, change configuration and move a cap after capture. Require refusal without a write. Repeat on the halfshaft with a template hub. Recheck torque connectivity separately before claiming a generated or running result.

### Compare driveline Apply

Run `tools/api_campaign/Test-DrivelineGraph.ps1 -BuildDirectory BIN -Destination NEW_FOLDER` under Windows PowerShell STA with a registration-disabled build. The client submits JSON to `DrivelineEdit.Apply`. The fixture restores the same project bytes, opens the production Components workflow against a managed assembly and clicks the editor's Apply button. Compare the saved project, both receipts, port directions, connection and endpoint IDs, ratio, shaft travel, reference ownership, migration backups and retry after a blocked canvas write. Run `tools/Test-Driveline.ps1` separately for editor interactions.

For the native check, use a disposable copy with a measured shaft. Record the document, configuration, update stamp, project hash, shaft ID and ordered cylinder and cap IDs. Edit a ratio in the panel and apply. Replay the same graph against a restored copy through the client. Compare both receipts and reload the projects before running Check graph. Add and remove a moving member while keeping the same capture. Verify that both callers reject a reversed cap pair in either direction. Reassign a body or change the active configuration before a new measurement and confirm the stale picks cannot commit. A saved graph does not establish native resolution, compilation or Drive behavior.

### Compare profiles for future builds

Prepare an unused delivery fixture as below. Use two new Windows PowerShell STA processes with the same registration-disabled assembly and fixture. Run `tools/api_campaign/Test-PackageProfile.ps1 -BuildDirectory BIN -Fixture FIXTURE -Caller Client` first and repeat with `-Caller Manager`. Compare the two `observations.json` files in the fixture's `profile-Client` and `profile-Manager` folders. Only the caller folder in the profile path may differ.

Check the project, backup and saved profile bytes, the JPEG hash, the six saved fields and the installed ZIP. Removing a thumbnail changes the draft only. A refused save must retain the complete file inventory and hashes, including any competing edit. The manager uses a real Save button. No file picker, SolidWorks view or game process is required.

The same two processes run `Check-SelectorPreview.ps1`. Compare `previews.json` in each output folder. Expect two distinct managed paths per source, identical JPEG bytes and matching project, source and receipt hashes. Check the padding on the square input and the original JBeam digest at the legacy parent. Reject a foreign parent, changed archive, receipt cycle, stale project or profile, missing image and malformed mesh without creating a thumbnail. Picker cancellation must leave the draft empty. This fixture supplies the picker response and gives no credit for native viewport capture.

### Compare saved CAD material inspection

Use a new development run, a Debug build with `XCadRegDll=false` and a private
desktop. Run Windows PowerShell in STA mode with
`tools/api_campaign/Test-CadMaterials.ps1 -BuildDirectory BIN -Destination EMPTY_PATH`.
Supply an unused path. Keep the resulting audit JSON private. The managed fixture
executes the three Refresh buttons and the workspace Show command. It compares
complete receipts with public calls and checks unchanged files and material
writes, selection restoration and changed owners. It does not start SolidWorks.

For native acceptance, coordinate a separate slot with the release owner.

1. Copy a saved assembly, project, preparation file and parts to a disposable
   directory. Use repeated occurrences, direct and inherited assignments, a sheet
   and a coilover override. Record their initial digests, configuration, update
   stamp, persistent references, database and material names.
2. Run Refresh materials in Materials, Components and Frame. From the same
   owning STA, compare with `CadMaterialAudit.ReadAsync` and both `ReadGroup`
   roles. Match every group and body, source and entry digest, density in kg/m³,
   moduli and strengths in Pa, override, thickness flags and unresolved issues.
3. Show an inherited row and repeat with `CadMaterialAudit.Show`. Resolve the
   selected body and occurrence back to both persistent references. Hide the
   occurrence and exercise a failed selection. Check the previous selection.
4. Change the active configuration, then the saved group and frame in separate
   trials. Check that stale Show requests leave selection unchanged. Compare
   material readback, dirty state and digests before and after each inspection.
   Retain the CAD version, receipts and any discrepancy. Assignment and native
   readback after writing require a separate test.

### Compare reviewed CAD material assignments

The same managed fixture drives both Materials actions, both component
actions and the frame picker. It also repeats current selection on a sheet
and with a failed readback. Compare each private `*-button.json` and
`*-client.json` pair, the resulting project and backup digests, the modeled
body overrides and inherited part material. The fixture restores the project
between callers. It exercises cancellation before and during assignment,
a changed selection, expanded sheet scope, database edits, a changed frame,
and a concurrent project edit after a possible CAD write.

Keep `material-assignment-native` pending until the release owner provides a
SolidWorks slot. Follow the saved inspection procedure above, then use two
independent copies restored to the same paths for the editor and public client.

1. Record saved project and frame hashes, application and add-in versions,
   assembly configuration and stamp, occurrence IDs, part configurations,
   dirty flags, selections, body overrides, part materials, appearances and
   registered database and entry digests. Include repeated occurrences and a
   sheet sharing its part configuration with an unselected inheritor.
2. For each of the five scopes in the operation reference, compare the review
   with the picker. Cancel and verify no changes. Repeat after changing the
   active configuration, saved project, selected body, inherited set, frame
   or database entry separately. Require refusal before a material write.
3. Restore each input. Choose the same entry in both callers. Read explicit
   body overrides and inherited part assignments directly from SolidWorks,
   including all affected occurrences. Check unrelated parts, preserved
   appearance, restored selection, rebuild count and active document.
   Compare confirmed, already assigned and unconfirmed targets and verify the
   resulting saved project groups, revision and backup. Recheck frame preview.
4. Cancel after one confirmed write, then exercise an unavailable target.
   Reconcile partial results with actual part state and invalidated geometry.
   Save only the disposable documents, reopen and audit again. Preserve the
   measured comparison and any unresolved differences in private evidence.

### Compare a saved frame definition

Build with registration disabled in a development storage run. On an inactive
desktop in Windows PowerShell STA run
`tools/api_campaign/Test-FrameDefinition.ps1 -BuildDirectory BIN -Destination DIRECTORY`
with a fresh fixture directory. Restore identical preparation bytes before
each client and editor trial. Compare the full capture, hull reset and removal
receipts, saved revisions, body IDs, SI settings and backups. Check the other
configuration and project bytes. Exercise first capture, cancellation,
changed selection during confirmation and both CAD and file changes during
the save delay. Verify refused edits leave the original files alone.

For live qualification, arrange a SolidWorks slot and two disposable copies
of the same saved assembly, preparation and project. Restore the same paths
between trials. Record the build and configuration, select the same solid
bodies and compare the editor with a separate owning-thread client. Reopen
each file to verify the assignment and alternate configuration. Repeat after
changing the selection, reopening CAD during an edit and switching the
configuration. Verify no stale save. Keep hull preparation and runtime
acceptance separate.

### Compare frame body moves

Build with registration disabled in a fresh development storage run. Use an
inactive desktop and Windows PowerShell STA. Run
`tools/api_campaign/Test-FrameBodyMove.ps1 -BuildDirectory BIN -Destination DIRECTORY`
with a fresh fixture directory. Compare the editor and client in both directions
on restored preparation and project files. Reopen the saved assignments, verify
body and group identities, SI weld distance, unaffected configuration and both
backups. Check cancellation, changes during confirmation and protected bodies.
For the rollback check, stage both files and lock the project before publishing.
Require the original contents of all four files after the failed replacement.

For native acceptance, reserve SolidWorks with the release owner. Use a disposable
source assembly with two configurations, a saved frame, fixed Tabs and a vehicle
project. Record build, configuration, update stamp and both initial hashes.
Select the same solids in the active configuration for the editor and an
independent client, restoring original files at the same paths between trials.
Compare receipts, restored CAD selection, persistent occurrence identities and
both reopened groups. Repeat for a suppressed occurrence and a weld support.
Place a datum on a component and try transferring its last body. Compare
the retained datum when a body remains. Try splitting a scanned occurrence
and emptying a Tabs group with saved mate and placement records. Confirm
each refusal leaves both files and backups intact. From a fresh preferences
store, cancel a transfer and check for unintended project or profile creation.
Require refusal without partial changes. Reprepare and calibrate separately.

### Compare viewport capture and independent project copies

Run `Test-PackageCopy.ps1 -BuildDirectory <unregistered-build> -Destination <unused-run-folder>`
in Windows PowerShell STA on an isolated desktop. Compare the camera, bitmap and
JPEG digests, source profile, copy, settings and per-document selection after
normalizing each new identity, destination and verified digest. Keep both
receipts. Check the prior files and backups on every refusal. Run both callers
with no selected project and a private defaults path. Confirm a concurrent
profile creation refuses the stale request and leaves the pending image intact.
Repeat with a camera change, profile edit and cancellation during JPEG publication.
Check the complete file inventory and the manager's image path. Use the configured
development Python environment to reopen both relocated calibration files through
`vehicle_calibration.load`. Compare their bytes with the source. Replace, hide and
restore the source record, reserve the destination record, then lock the choices
file during staging. Require unchanged files and selection after each refusal.
Then let both callers publish the complete copy. Reopen the new selection,
verify each published file and backup, and reject the copy before commit.
Compare the before and after inventory digests in `calibrated/rollback.json`.
Require the original selection and backups, no temporary or destination files
and an unchanged manager draft, including its image pin and dirty flags.

For native acceptance the SolidWorks owner first runs `tools/Test-ViewportThumbnail.ps1`
against the release test session and an isolated build. From the connected STA
repeat the defaults capture with its active model and isolated profile path.
Compare the two thumbnails and confirm neither caller saved the profile.
On a disposable saved assembly,
record path, configuration, update stamp, scale, translation, orientation, save flag and
selection. Use Delivery's capture button, then `ViewportThumbnail.Capture` on the
same STA and unchanged view. Compare both camera receipts, bitmap hashes, visible
content and 1024 by 576 JPEGs. Confirm manager restoration, intact selection,
no profile edits and no temporary bitmap. Switch documents and submit the old
request. Require a document refusal and no new asset. Repeat with changed
configuration. Restore the first view and create independent copies on reset
fixture profiles. Reopen each selected project. Check new IDs, empty build
references, matching component IDs, retained source build and unchanged ZIPs.
Repeat from a calibrated project to a different directory. Reopen each copy in
Build and verify the calibration name and digest against its own adjacent record.
Check the original source record and both profiles. Loading a record leaves
input validation and physical qualification outstanding.

### Compare workstation settings

Run `tools/api_campaign/Test-WorkstationPreferences.ps1 -BuildDirectory <registration-disabled-build> -Destination <unused-folder>` on an inactive Windows desktop under development storage. Use Windows PowerShell STA. The fixture replaces diagnostic controls and uses an isolated XML file, managed document and injected folder choice.

Compare Apply settings and Choose build directory with a separate client. Match complete receipts, effective values, settings, previous bytes and per-assembly selection. Check the unrelated build receipt survives. Reload preferences in Frame and choose two different build directories in sequence. Have another editor change that field and verify the original Frame choice is refused. In both apply modes, reject build destinations at and below the settings and selection XML or their backups, including through directory junctions. Compare the panel and client for a mods junction inside the resolved game folder. Accept a junction named destination that points to an external mods folder. Reject a junction named mods that points to packages. Compare both receipts on success and all file hashes on refusal. Verify invalid version, damaged store, locked file, failed directory probe and cancellation with no partial saves. On a disposable Windows profile separately check the real picker, legacy fallback, detected defaults and actual folder permissions before claiming interactive acceptance.

### Compare project mass edits

Run `tools/api_campaign/Test-MaterialMass.ps1 -BuildDirectory BIN -Destination NEW_FOLDER` in Windows PowerShell STA with the unregistered add-in. The offscreen production workspace uses a managed assembly and supplied audit rows. The test clicks the bulk thickness dialog and each menu action, changes the active row while the menu is open, and compares saved project and receipt bytes with a public client. Separate cases inspect stale stamps, ownership, cancellation, unit conversion and the earlier draft save. For native acceptance, refresh the actual material audit, compare body references and CAD material readback before and after each project-only edit, then invalidate the CAD stamp and verify refusal. Keep CAD material assignment and mass export checks separate.

### Reproduce package delivery inspection

The two clients below also exercise Apply, selection and Install. Keep the same
fixture between calls. Use a fresh directory for a new run. The game directory
contains an inert marker. No game process starts.

Both callers start with identical profiles and save the same edits. Repeat
the preparation in a new directory with `--preview-jpeg PATH` pointing to
the image from the selector check. The reducer verifies both JPEG entries
in the child and checks that the original profile survived in the backup.

Compare the selected parent, saved profile, child receipt, project, installed
file and backups. The reducer checks each archive against its own raw hash
and compares all ZIP bytes across clients except the DOS timestamp fields.
Inspect the refusal traces for changed inputs and the recovery case with a
locked project backup. Each caller must reuse the completed child after the
lock clears. Install that child in the same manager, then edit a field and
verify the next install is refused. Compare replacement, unchanged retry
and forced reinstall with each saved installation record. These checks
cover files on disk only.

After reducing both clients on Windows, run
`tools/api_campaign/Test-DeliveryJunctions.ps1 -BuildDirectory BIN -Fixture FOLDER -PythonExecutable PYTHON`
once on the disposable fixture. It creates four NTFS junctions under the
fixture. Check the resolved parent, child, game and mods paths and the
actual backup and installation hashes in `junction-check/verified.json`.

For the saved choice, prepare a fresh fixture as described below. In a new Windows PowerShell STA process, run `tools/api_campaign/Test-BuildSelection.ps1 -BuildDirectory BIN -Fixture FIXTURE`. The client calls `PackageBuildSelection.Commit` on an explicit review. The manager clicks **Choose build** with the file picker response supplied by the fixture. Compare the retained projects and receipts in `selection/proof`. Both callers begin with project and installed revision A. After selection the project points to B and the installation remains A. Refusals must leave the complete fixture file inventory and hashes unchanged. Only the manager updates the two recent paths in its isolated preferences.

Build the add-in with COM registration disabled. Run `python -B -S tools/api_campaign/check_delivery_inspection.py prepare NEW_FIXTURE_DIRECTORY` to create two synthetic package revisions and an unrelated project. The installed archive starts at revision A while the saved project can select B. The fixture uses the maintained package customizer and needs only Python's standard library.

Run `tools/api_campaign/Test-DeliveryInspection.ps1 -BuildDirectory BIN -Fixture FIXTURE -Mode api` and then `-Mode ui` in separate Windows PowerShell STA processes. Both clients inspect explicit and latest selections; stale receipt and wrong-project requests must preserve the fixture files. Run `python -B -S tools/api_campaign/check_delivery_inspection.py check FIXTURE` to compare the observations against the actual ZIP members and fingerprints. The comparison records the tested assembly digest. No SolidWorks or BeamNG session is required.

The **Choose build** fixture calls the manager's selection handler immediately after the file picker boundary. It supplies a receipt whose ZIP hash and vehicle identity match but whose selector metadata is missing. Both callers must return `missing_selector` without changing the twelve fixture files. The manager must also preserve its displayed revision and saved settings. It then remembers B, compares its display against the explicit API inspection, and restores A before exercising **Follow latest package**. The independent inspection only reads the package. Automation of the saved selection remains a separate capability.

The UI fixture also clicks **Apply to selected build** and **Install selected build** through their normal busy state, using the shipped Python worker and a separate project, profile and mods directory. It verifies the new metadata revision, installed bytes and retained installation backup. A missing-build action must preserve the selected receipt and every action-fixture file. Pass `-PythonExecutable PATH` to select the worker interpreter; otherwise the fixture discovers `python.exe` on `PATH`.

The committed delivery evidence records the original accepted run. Keep those bytes and dates intact; a new comparison verifies the current build separately.

### Reproduce saved-project opening

For saved-project reopening, call `BeamNG.Cad.Preparation.SavedProjectOpening.Open(path)` on the shipped .NET assembly. Pass the reviewed ID, namespace, project SHA-256, profile SHA-256 and source document to require a specific revision and association. `Resume(document, settingsPath)` reads the saved per-assembly selection and returns the same receipt shape. The receipt distinguishes a saved profile from the built-in defaults used by older projects with no sidecar. The workspace can open a detached project for inspection. Standalone Components requires its bound source assembly.

Run `Test-SavedProjectOpening.ps1 -BuildDirectory BIN -RunDirectory NEW_DIRECTORY` to exercise the compiled operation with synthetic saved inputs and source-path placeholders. It creates selections through the actual settings writer, runs the shared offline client fixture and checks replaced IDs/namespaces, missing and changed profiles, stale saves, compatibility with older selections and refusal without writes. The result records the tested assembly digest in `managed-open-saved.json`. This fixture needs Windows PowerShell and the unregistered add-in build; it does not open SolidWorks.

To reproduce the comparison, run `Test-OpenSavedProject.ps1 -BuildDirectory BIN -ProjectA FIRST -ProjectB SECOND` with two distinct fresh-project fixtures in a new development run. In a separate PowerShell process run `Test-OfflineOpenSaved.ps1 -BuildDirectory BIN -RunDirectory RUN`. Then run `python -B tools/api_campaign/check_open_saved.py RUN` to compare each caller's receipt with both project/profile pairs and their source assemblies.

The committed saved-project evidence records the original accepted build and SolidWorks runtime. Keep those bytes and dates intact. Current native acceptance requires the maintained two-assembly fixture to exercise the actual workspace and Components pickers, detached selection, assembly switching, cancellation and missing/replaced selections, followed by the independent client comparison. A managed fixture result does not replace that native gate.

### Linked companion opening

The recovered `companion.openLinked` source comes from `d8820b9`. Its committed
native evidence retains the original SolidWorks build, add-in digest and source
runs. The current source preserves the public source-selection, replacement and
missing-link recovery behavior. `companion.createCopy` remains separate because
its original first-link-only publication contract does not cover those existing
replacement choices.

Run `tools/Test-CompanionState.ps1 -OutputDirectory BIN -Destination NEW_FOLDER`
against the current compiled add-in for the managed saved-input boundary. It
uses synthetic projects and CAD filename placeholders, never opens SolidWorks,
and exercises source/current/previous associations, an independently selected
working family, legacy member-split history, wrong identity, stale pins,
unrelated and missing links, wrong working-project association, read locks and
saved-file preservation. Its managed Components window also checks that a
refused open retains the selected identity without notifying the docked owner
to reload a replaced path. The same fixture retains its existing promotion,
replacement, missing-destination and companion-control checks.

The managed caller check uses separate simulated CAD hosts on the test window's
owning thread. The worker selects **Vehicle setup → Companion** before clicking
**Open companion**. For the source and previous revision, compare the working
project remembered by the button and its complete receipt with the public
client's result. The fixture retains both JSON files under `managed-source` and
`managed-previous`. A copied link on an unrelated project must leave the active
document, remembered project and fixture files unchanged. The simulated host
cannot verify SolidWorks document activation or persistent selections.

For actual CAD activation parity, coordinate the SolidWorks slot with the release
owner. Stage a small completed companion with a saved working profile and a
previous revision using `prepare_companion_open.py RECEIPT NEW_FOLDER`. Use the
same relocated fixture and registration-disabled build for three separate
Windows PowerShell STA runs. Initialize development storage for each run.
Read `source` from the relocated `fixture.json` and use the source assembly's
configuration. Run `Test-NativeCapture.ps1 -BuildDirectory BIN -ProjectPath SOURCE
-Configuration CONFIG -CompanionFixture NEW_FOLDER/fixture.json -OpenCompanionMode MODE`
once each for `source-button`, `previous-button` and `api`. Keep all three run
directories and the fixture unchanged. Run
`check_companion_open.py SOURCE_BUTTON_RUN PREVIOUS_BUTTON_RUN API_RUN RESULT.json`
to compare the activated assembly, working project and profile with their saved
revisions and the rejection observations. Require all four activations to agree
with the active CAD path and configuration read directly from SolidWorks, the
working assembly hash, and the saved project and profile receipts. Each run
must preserve and report the same ten file hashes as the relocated fixture
(three projects, their three links, both revision receipts, working assembly
and working profile). Keep those path-bearing reports private. The mod
profile's configuration label is separate from the CAD configuration. Both
stale-receipt and unrelated-link refusals must preserve selection, activation
and saved files. The [managed result](evidence/companion-open-managed.json)
leaves this native comparison open. Preserve the historical receipt when
recording a new result.

### Verify a saved companion choice

Run `tools/Test-CompanionState.ps1 -OutputDirectory BIN -Destination NEW_FOLDER`
in Windows PowerShell STA with the registration-disabled add-in. The
[attachment evidence](evidence/companion-attachment.json) records the assessed
revision. The `attachment` folder holds `workspace.json`, `components.json` and
`client.json`. Compare their exact bytes. For each caller, hash the retained
`-source.json`, `-working.json` and `-previous.json` files and compare them with
`SourceLinkSha256`, `WorkingLinkSha256` and `Review.PreviousSourceSha256`.
The fixture copies these files before restoring the original links, so each
caller starts with the same project paths and previous choice.

The two production controls invoke the same dialog. The managed fixture supplies
the filename and confirmation, then exercises the actual click handlers. Check
the original source link in the backup, the matching new links, project and
profile hashes and the source and working assembly paths. No engineering values
are converted. Repeat with a replacement receipt for a different valid pair, an
unrelated project, an edited selection, a new working link, cancellation and a
locked source link. The file list and hashes must match the state immediately
after each intervention. The separate late lock case forces a failure between
staging and final replacement. It must restore the working link and prior backup.

This operation saves links without opening CAD. For a native UI check, the
release owner should use a disposable saved pair, open each Locate dialog and
cancel both the picker and confirmation before accepting the same reviewed
choice. Retain the two task logs and compare the saved links with the independent
client. Confirm the active assembly, configuration and selected references never
change. Keep this separate from activating a linked companion.

### Workspace source and current companion

Run `tools/Test-CompanionState.ps1 -OutputDirectory BIN -Destination NEW_FOLDER`
in Windows PowerShell STA against a registration-disabled build. Keep the
`workspace-*` subdirectories. Each accepted case contains independent `api.json`
and `button.json` receipts. Keep the sibling `workspace-inputs` directory too.
Each project, saved profile and family or selected receipt is stored there
under its SHA-256 from the review. Rehash that copy when comparing the
receipts after the suite finishes. Later recovery cases deliberately replace
or remove files at the original paths. Check the actual target and saved
settings as well as receipt equality. The fixture exercises the Project page and header against
simulated hosts. It checks for changed settings, backups, selections and fixture
bytes after refusal. A simulated unavailable configuration must restore the
original document, leave an existing target open and close a newly opened clean
target. These are managed checks only.

For native acceptance the release owner needs disposable copies of a source,
family A with a previous revision, and family B for the same source. Keep a
separate unlinked source. Record the DLL hash, SolidWorks revision, document
paths, active configurations, selected object references, project and profile
hashes and both family receipts before each run. Use isolated settings per caller.

1. Select B on the source. From A's earlier revision use the header and then,
   after resetting the initial state, the Project page's **Open current companion**.
   From B use **Open source project**. Repeat each with a separate client using
   `CompanionOpening.ReviewWorkspace` and `OpenWorkspace` on the owning STA.
2. Compare the logged receipts and the actual active assembly and configuration
   for each pair. Check that the UI remembers only the reviewed destination.
   Repeat source opening for an unlinked project and with the working CAD file
   absent from the isolated fixture.
3. Between display and click, and between client review and activation, switch
   the source choice to A. Repeat with a changed target project, a changed
   profile and a link copied onto an unrelated project. Require an actionable
   refusal, unchanged active document and selected object references, unchanged
   remembered choices and no file changes beyond the injected edit. Restore
   the fixture between runs. Retain receipts and before/after hashes privately.
