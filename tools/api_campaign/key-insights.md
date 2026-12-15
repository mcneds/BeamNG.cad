# API Campaign insights

- Check the saved hardpoint and the driveline endpoint independently. Both pickers offer reviewed joints, but only the hardpoint can retain a captured or reflected point. Removing a mirror must preserve its source anchor. [Decision](evidence/joint-bind-reviewed.json)
- A material write can succeed before readback or project invalidation fails. Preserve unconfirmed targets, compare the resulting project and backup bytes, and report the recovery action. [Decision](evidence/material-assignment-managed.json)
- A selected body can belong to a different occurrence of the same part. Verify its actual owner, restore prior selection on failure and refuse changed saved assignments before displaying material results. [Decision](evidence/material-cad-inspection.json)
- A route report can list every correct ID and still exchange the wheels. Follow each source port through its ordered shaft sections to the reported input before publishing the check. [Decision](evidence/driveline-check-graph.json)
- Compare new graph records by kind and follow their IDs through the ports and connections. Existing IDs must survive unchanged. Check an import against saved owners before offering to discard the current draft. [Decision](evidence/driveline-drafts.json)
- Keep the opened project hash while editing a graph. Once the graph commits, a failed canvas save can retry without changing physical state. [Decision](evidence/driveline-apply-graph.json)
- A child package can finish before its selection fails. Retry Choose build on that receipt. Check the previously installed hash under the mods lock and verify the backup independently of the selected revision. [Decision](evidence/package-actions.json)

- A selector image remains a draft until Save. Component and vehicle revisions pin frame or baseline receipts, while legacy exports pin the original JBeam. Check the recorded calibration hull hash before rendering polygons or fixed-graph beam pairs. [Decision](evidence/package-profile.json)

- A body can move to another coilover while an old override stays behind. A group reset checks every current owner and reports the retired entry without changing the new owner. [Decision](evidence/material-mass.json)

- Applying an earlier physical draft invalidates its material audit. Refresh the rows and project revision before changing a coilover override or sheet thickness. [Decision](evidence/material-mass.json)
- Choose build can save B while A remains installed. A blocked preferences update must restore the original project and backup so reopening agrees with the manager. [Decision](evidence/package-select-build.json)
- A working copy can still link to family A while its source selects family B. Components opens A. Both Project controls for the current companion follow B and refuse if the displayed selection changes. [Workspace acceptance](README.md#workspace-source-and-current-companion)
- Both Locate buttons commit the same reviewed pair. A changed receipt or previous choice requires a new review. A blocked second replacement must restore both the working link and the previous backup. [Attachment check](README.md#verify-a-saved-companion-choice)
- The 167 planned entries included eight editor or selection actions and two stale entries. Both capture confirmations already use the public mount operation. Joint binding requires separate driveline and joint workspace checks. [Control routes](control-routes.json)
- Opening device settings leaves the draft intact. Keeping spring dimensions leaves the captured CAD reference saved. Standalone Components / mounts can persist a project choice. [Control checks](evidence/control-inventory.json)
- Selecting the Project stage alone leaves Open companion hidden. Select the nested Companion tab before exercising the button in both the managed and live workers. [Caller comparison](README.md#linked-companion-opening)

- Both capture readers resolve the relocated three-file fixture and reject changed bytes, missing inputs and an incorrect pin. [Portable contract decision](evidence/portable-contract.json)
- The owner selected physical 2 mm 4130 for the archived nose sheet (1.884 kg). The archive supplies no physical nose attachment, so its successful zero-mass control cannot qualify relocation. [Control decision](evidence/archived-control.json)
- A 68-component CAD vehicle rebuilt with all 77 asset hashes matching while the generator and all 21 CGAL workers were denied reads from 89 original locations. Pin solver thread count and hash seed when comparing independent builds. [Relocation decision](evidence/vehicle-inputs.json)
- Moving the front-left upper shock mount by 10 mm in an independently pinned definition returned a stale-frame blocker before publication. [Mount compatibility check](evidence/changed-mount.json)
- BeamNG.drive reported the 7:1 ratio and revision on the spawned vehicle through 25 seconds of acceleration. Lateral drift and heading failed the driving checks. [Runtime receipt](evidence/archived-live-sweep.json)
- The spawned 7:1 and 8:1 vehicles reported distinct revisions; a same-model request holding the ratio at 7:1 still rejected the wrong revision. Correlate instance IDs with job and session because IDs recur between launches. [Runtime identity decision](evidence/runtime-identity.json)
- The 7:1, 8:1 and 9:1 recordings from the archived capture all passed a joint audit of package contents, unchanged calibrated frame, spawned ratio, telemetry hashes, units and clocks. The new native capture still needs its own end-to-end run. [Archived sweep](evidence/archived-live-sweep.json)
- The normal add-in retry matched all 78 CLI assets and the loaded 7:1 revision when the interpreter matched. Normalizing ZIP entry metadata also reproduced identical archive bytes. [Variant decision](evidence/variant-sweep.json)
- The 60 fresh frame meshes and material snapshot matched byte-for-byte; all 403 engine selections resolved in a new process. Verify whether the complete native export can hold its session through publication. [Native selection evidence](evidence/native-selection.json)
- The external capture lost its document after 159 engine meshes. Running the same add-in publisher on the native SolidWorks STA passed both wrong-context checks and exported beyond that point. [Native host evidence](evidence/native-selection.json)
- The normal add-in publisher exported all 403 engine bodies with complete appearance ranges over 543,661 triangles. The previously blocked face group has the same finish color as the archived body. [Native engine comparison](evidence/native-selection.json)
- All 12 legacy coilover pieces retain their assembly, configuration and exact selections in their geometry indexes. The managed recovery matched every binding and refused a changed body ID. [Legacy binding check](evidence/native-selection.json)
- The first fresh native capture verified 1,344 artifacts in both readers and reused the calibrated frame. A real-project save exposed lost mount, joint and component fields. The updated add-in round-trips those fields. [Capture and compatibility evidence](evidence/native-selection.json)
- The fresh mass inputs were present for all 1,000 bodies. One frame mesh reordered the same 384 oriented facets. A comparison that preserves winding and multiplicity accepted the real capture and rejected four geometry mutations. [Frame and mass checks](evidence/native-selection.json)
- SolidWorks published the 68-component Default capture with the original calibrated frame receipt. Both readers verified all 1,376 artifacts after shutdown. Four rear-wheel bodies now use live document density where the archive used provisional counterpart densities. [Native capture decision](evidence/native-capture.json)
- Both readers resolved every artifact under the moved fresh capture. Cancellation and retry through the add-in produced the same 78 assets and ZIP bytes as the fresh 7:1 CLI build. [Variant decision](evidence/variant-sweep.json)
- The same acceleration scenario completed at the observed 7:1, 8:1 and 9:1 ratios on three distinct spawned revisions. All three traces failed lateral drift and heading. [End-to-end recording decision](evidence/recorded-sweep.json)
- The publisher verified three milestone receipts and identified three decisions requiring manual review. A failed identity check overrides a passed summary. [Dashboard regression checks](../../tests/test_api_progress.py)
- The saved-capture publisher rejected a mismatched assembly configuration across the Mochi inputs. Publishing Default retained the original snapshot and all 1,376 artifacts. [Capture regression](../../tests/test_api_workflow.py)
- A visual edit now changes the package and controller revision while preserving the physical fingerprint, including for a historical API package. [Revision regression](../../tests/test_vehicle_revisions.py)
- Authored and runtime device names and signed effective ratios are checked against the pinned build for each recording. [Pinned build receipts](receipts/builds/)
- Native capture receives the caller's live SolidWorks COM session. Both the Build page and automation use the same CAD intake and Python packaging worker, but automation constructs the WinForms form that owns intake. For the architecture analysis, evaluate moving intake into a shared C# operation on the owning SolidWorks thread. Check that both callers produce the same capture and preserve cancellation and stale-document checks. [Native API entry point](../../beamng.cad/Preparation/SolidWorksCaptureApi.cs) and [capture workflow](../../beamng.cad/UI/ComponentWorkflow.Capture.cs)

- The Build page and automation can share the native workers on the SolidWorks owning thread. Comparing two captures requires resolving their portable paths and ephemeral appearance IDs before checking numerical equivalence. [Native intake evidence](evidence/native-intake.json)
- A finished harness job may carry a failed engineering score. All three acceleration revisions reproduced their scores from recorded telemetry. The settle protocol and independent MCP reader reused the same job contract. [Sweep](evidence/sweep-client.json) and [protocol and client](evidence/further-client.json)
- A temporary runtime reduction and a saved child have separate identities. With a second package registered first, the spawned parent retained its revision during the preview and the newly loaded child reported the saved ratio. [In-game receipts](receipts/runtime-ui.json)
- The 7:1 vehicle's settle recording passed the relative node speed check and failed vehicle drift. The MCP review retrieved that distinction by revision. Replaying the same bytes across NumPy versions also changed numerical results, so new job plans pin the scorer environment. [Settle client and replay evidence](evidence/settle-client-review.json)
- Components Capture saves mount anchors on a component. The button and automation matched every persistent reference and resolved position on a four-point fixture. Holding the picks across a document switch blocked the save. [Native mount capture](evidence/component-mount-capture.json)
- Overview's Verify package opens the Verify page. The fastener editor's identically named button runs attachment checks. Check archive spawn tests the ZIP in an owned session and currently records its latest result in the build receipt. Preserve that historical reader when adding the pinned operation. [Workspace routes](../../beamng.cad/UI/ProjectWorkspace.cs) and [spawn evidence writer](../../beamng.cad/FramePipeline/verification_receipts.py)
- A completed archive spawn can still have the wrong revision. The same-model fixture held the ZIP and signed ratio fixed and rejected the independently reported revision. Cold profiles needed more than three minutes on this workstation. [Archive-spawn evidence](evidence/package-archive-spawn.json)
- Choosing a vehicle calibration saves its reviewed bytes alongside the project. Clearing restored defaults through both clients while preserving those bytes. The parser's transient review was disposed on success and failures. [Calibration selection evidence](evidence/build-vehicle-calibration.json)

- The 78-mount package released 13 detached components. The fastener editor and CLI retained replayable telemetry after disposing their profiles. The measured force describes this simulated fixture; hardware strength is still unqualified. [Attachment evidence](evidence/package-attachment-checks.json)

- Two Drive settling recordings failed the same drift limit. Their relative-speed measurements fell on opposite sides of the settling threshold, and replay reproduced each result exactly. [Suite evidence](evidence/package-scenario-suite.json)

- Tagged CAD refresh reproduced five meshes byte for byte and restored six stale mount positions on both routes. One hood surface area differed by one floating-point step. [Refresh evidence](evidence/tagged-cad-refresh.json)

- The hood estimate used four exported bodies and returned 122.72 mm spacing through both clients. Substituting the halfshaft previously produced a plausible 85.83 mm estimate. The worker now rejects that assignment before writing a result. [Estimate evidence](evidence/component-estimate-cad.json)

- A refresh repeat exceeded the archived one-step surface-area comparison on one hood body. Direct SolidWorks reads returned three adjacent values in 128 calls, including both client measurements. The original comparison still reports the two-step difference. [Native area measurements](evidence/tagged-cad-area-repeatability.json)

- A preview with identical STL files can still depend on a workstation texture. Retaining that texture and the physical parent geometry for a visual part allowed offline replay to reproduce all five outputs for both hood representations. [Component preview evidence](evidence/component-preview-cad.json)

- A component can highlight a different body for appearance than it owns for physics. The native selection readback distinguished all four hood bodies from the single appearance body and confirmed zoom behavior in both clients. [Assignment inspection evidence](evidence/component-assignment-inspect.json)

- Comparing the full saved project caught Set to selected resetting the hood generation method even though the body IDs matched. All six corrected saves retain the generation method and match between clients. [Physical assignment evidence](evidence/component-physical-assignment.json)

- Two independent working copies assigned different local IDs to the retained body. Matching the persisted source body key and copied occurrence verified the same edit, and reopening each assembly verified the native mate and sketch. [Working-copy exclusion evidence](evidence/companion-body-exclusion.json)

- Creating a group allocates its own component ID. Comparing every other saved field verified the same panel and unassigned groups through the dialog and offline client, including the duplicate-name suffix. [Named group evidence](evidence/component-create-group.json)

- The hood could use the axle body for appearance while retaining four physical bodies. Both callers saved the same project bytes and resolved the same two body sets on reopening. [Visual assignment evidence](evidence/component-visual-assignment.json)

- A mixed-axis pose and a zero reset gave identical saved meshes' transforms through the SolidWorks dialog and offline API. The three basis vectors verified rotation order and millimetre-to-metre conversion. [Alignment evidence](evidence/component-align-appearance.json)

- Both package buttons, native automation and a corrected retry produced the same 68 archive members. The 288 hood mesh vertices matched the saved transform in assembly space within 5.0e-10 metres, and the original physics seal survived. [Package evidence](evidence/component-package-appearances.json)

- Template reset restored all 66 imported groups and the reviewed hardpoints through both clients. Reversing the namespace change reproduced the full JBeam, and each recovery backup matched the original edited project bytes. [Template reset evidence](evidence/project-reset-template.json)

- Template import pinned the empty project before its file picker opened. A concurrent edit survived rejection; the real picker and offline caller subsequently selected forks with identical ZIP member payloads. [Template import evidence](evidence/project-import-template.json)

- Fresh CAD projects from the workspace, standalone setup and offline caller reopened with matching layouts and profiles. Each caller received a new project identity. [Fresh project evidence](evidence/project-create-from-cad.json)

- Following the latest saved package selected revision B while the installed ZIP still matched revision A. The manager and the independent client compared the installed bytes with the selected archive. [Delivery inspection evidence](evidence/package-inspect-delivery.json)
- A matching ZIP hash can still hide missing selector metadata. Inspect before remembering a build. The [selection regression](README.md#reproduce-package-delivery-inspection) checks refusal without writes. A public command to persist that choice remains a [wishlist candidate](wishlist.json).

- The recorded saved-project comparison opened B detached while A was active and resumed each assembly's remembered identity. Missing and replaced selections were refused. Its original build/runtime remain pinned in the [saved-project reopening evidence](evidence/project-open-saved.json); current managed reopening and native picker parity are separate checks.

- Linked-companion opening is recovered from the accepted d8820b9 source and retains its original native evidence; current verification separates managed saved-link, legacy-history and refusal checks from the still-required owned SolidWorks activation comparison. Creation replacement and missing-link recovery remain on the existing public workflow. [Historical opening evidence](evidence/companion-open-linked.json) and [current procedure](README.md#linked-companion-opening)
- On 35ff25c the managed companion and saved-project checks passed. Compare each activation with the live CAD configuration independently of the mod profile label. [Managed evidence and coverage](evidence/companion-open-managed.json) · [pending native comparison](README.md#linked-companion-opening)
- Workspace `open-current-companion` follows the source project's choice, which may differ from the selected copy's own family. `open-source-project` can also reactivate an unlinked source. Preserve both distinctions when routing [OpenLinkedPair](../../beamng.cad/UI/ProjectWorkspace.Links.cs).
