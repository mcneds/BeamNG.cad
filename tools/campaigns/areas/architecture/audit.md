# Engineering contract admission

The audit identifies the owner of a fact when a caller begins to rely on it: a saved project becomes an edit, a native selection becomes a capture session, or a verified request becomes a queued job. Editable drafts and saved records remain compatible. The operation consuming them still establishes their identity and validity.

## Current scope

The source inventory covers 29 routes in `ARCHITECTURE.md`, 28 scenario families, 103 public operations and 22 executable Python workers. The Windows build checks 83 saved CLR types and 15 factory methods across thirteen session and inspection types. The two additional methods are the existing `SavedProjectOpening.Resume` and `PackageDeliveryInspection.Latest` variants used by ProjectWorkspace and ModManager.

The draft controls call `driveline.prepareDraft` and `driveline.editDraft` for in-memory edits. The panel and client comparison preserves input files, scoped identities and connection direction.

The Check graph command uses `driveline.checkGraph` on the owning STA. A comparison with a public client checks refreshed points, report paths and hashes, and refuses incomplete or exchanged routes.

The joints-driveline scenario checks `driveline.applyGraph` at the save boundary. Its toolbar command reaches the public operation through the production Components workflow. The client and button comparisons in `Test-DrivelineGraph.ps1` cover revisions, ownership, retained anchors and independent layout retry.

The saved-project scenario also registers `companion.reviewWorkspace` and `companion.openWorkspace`. The Project page keeps the review it displayed. The owning thread revalidates the requesting family and the source-selected destination before it activates CAD. Check both current-companion buttons and source recovery in `Test-CompanionState.ps1`.

The combined inventory assigns `project.openSaved` and its `SavedProjectOpening.Open` factory to saved-project, and `package.inspectDelivery` and its `PackageDeliveryInspection.Open` factory to package-build. Their Resume and Latest variants share the same operation owners. `companion.openLinked` and its `CompanionOpening.Open` factory also belong to saved-project and require the owning SolidWorks thread. The headless `companion.attach` factory `CompanionAttachment.Review` admits a reviewed pair for `Commit`. Both Locate buttons recheck the selected receipt and prior links before replacement. These additions declare no new saved `DataContract` type. The Drive frame profiler remains development tooling and supplies no public operation or native acceptance receipt.

In package-build, `package.selectBuild` commits an explicit `package.inspectDelivery` review. Choose build and `PackageBuildSelection.Commit` recheck the project, receipt and ZIP before remembering the selection. Only the manager updates recent preferences. Both callers leave the installed ZIP in place.

The package-build scenario owns `package.createPreview` and `package.saveProfile`. The additional `ModIdentityExport` reader checks the original JBeam digest at the transition to an older package with no vehicle owner. `ModParentPins` reads the frame and baseline receipt hashes. `ModCalibrationInputs` reads the recorded OFF digest. Profile saves use the reviewed project and previous profile revision.

The saved-project editor uses `material.setSheetThickness` and `material.setCoiloverMaterial` for project mass inputs. Only the application checks live model and configuration context. Both callers pass the saved revision and check body ownership. The operations leave physical CAD materials untouched.

`package.applyProfile` uses the saved profile on the parent build's project. It holds the reviewed files open while customizing and returns an explicit inspection of the new child. Both callers use `package.selectBuild` separately. A blocked selection can be retried using the same child.

`package.install` uses the reviewed mods path and installed SHA-256 or absence. The worker checks the destination under its folder lock. The manager and automation client both verify the existing version 1 installation record, installed file and any backup. Disk installation gives no evidence about the vehicle loaded in Drive.

Each [scenario](scenarios.json) names its production owner, required fact, current boundary, refusal case and a maintained fixture. A fixture path is a verification route. It does not assert that every operation in the family has passed that fixture or that native CAD and vehicle behavior are qualified.

| Boundary | Admission check | Remaining responsibility |
| --- | --- | --- |
| Public operations and executable Python workers | Each operation and recognized worker belongs to one scenario. Reviewed operation targets must match the catalog, including the managed alternative for `variant.build`. | Matching names cannot verify a handler body. Check actual arguments, external state and the resulting receipt in the owner fixture. |
| Saved CLR records | Every compiled `DataContract` type appears in a scenario inventory. | Readers preserve compatibility and validate the fields they consume. Registration does not validate live CAD references. |
| Project configuration | Save checks component identity, new or changed seat and brake settings, and edited strap bindings against the locked revision. Contact replacement and strap definition edits also need the matching live validation for this save attempt. | A previously saved record can be incomplete. Unchanged measurements remain historical data. Resolving existing references after CAD edits still requires the native owner. |
| Owner-issued sessions and inspections | Each registered factory returns its sealed declaring class, with private constructors and no externally writable instance fields or property setters. Session helper methods must be private. The compiled public method inventory includes instance actions and counts overloads. | Getters may still expose mutable objects. Session owners must recheck external facts at use. Ordinary output receipts and editable drafts retain their existing construction. |
| Durable jobs | The write boundary requires a `PreparedBuild`, `PreparedSweep` or `VerifiedVehiclePlan`. It rechecks new inputs, compares exact retries and rejects conflicting request IDs. Each executor loads the stored request for its own running job type. | The [job fixtures](../../../../tests/test_api_extensions.py) exercise an indirect caller, changed ZIPs and wrong dispatch. The cooperative boundary assumes a trusted SQLite store and normal Python object construction. External files can still change after insertion and must be checked at use. |
| Public engineering controls | The generated factory binds a private route to a sealed view or a dialog confirmation. The [catalog](../../../../beamng.cad/UI/button_help.json) supplies its help and ordered operation IDs. | The original operation owner still validates selections, revisions and commits. |

## Public command inventory

[commands.json](commands.json) records the migration. Look up an anchor in `routes` to find its factory, source file (defaults to the view), placement count (defaults to one), automation name, adapter target and any event subscriber. Match each operation ID to its execution host and entry point in `operations`. The build compares these expectations to both shipped catalogs. The [adapters](../../../../beamng.cad/UI/RegisteredButton.cs) use the view's existing guard. Capture receives `MountPointCapture.Begin` directly. Dialog confirmation returns OK to the enclosing workflow, which retains the pin acquired before showing the dialog.

| Surface | Placement and dispatch | Required host acceptance |
| --- | --- | --- |
| Overview, Project and template setup | Reuse the same factory on both pages. Resume has a second destination. Import and Continue switch identity and callback together. | Reopen, cancel and change active documents. Check layout selection, template backup and stale receipt refusal. |
| Components, brakes, straps and mounts | Direct task guards, inspection and companion events, named assignment fields and dialog confirmations. Next step uses the explicit companion state. | Verify configuration, selections, midpoint, edit versus remeasure, strap removal, source versus copied-body removal and rollback on refusal. |
| Build and appearance | Both packaging placements use one adapter. The variant dialog has its own Build anchor. | Compare saved appearance, calibration, native capture and pinned variant receipts. Check cancellation and changed inputs. |
| Verify, delivery and jobs | Package checks branch by artifact. Submit plans before running. Query and cancel retain distinct operation IDs. The manager keeps explicit and latest receipt modes. | Exercise the pinned ZIP, scenario and attachment routes, stale revisions, job cancellation and result identity on the appropriate host. |
| SolidWorks command bar | `bar` pins each group member, numeric ID and handbook anchor. Navigation, folder opening and the planned frame highlight have no public API binding. | In SolidWorks confirm command availability, hover, Ctrl-click and normal dispatch on a valid document and a switched document. |

Use `count` for identical placements and `variantOf` for a distinct placement with the same public identity. A new public action requires a canonical route. Use `alternateFor` for a navigation state of the same control. A caption alone never changes the registered operation. Interface and planned controls may still use ordinary WinForms constructors. The planned attachment-draft Capture and named Materials highlight remain separate from the registered component actions. The API campaign owns promotion of pending operations.

The source checks cover catalog admission, direct factory calls, known button helpers, registered task wiring and declared subscriptions. They do not infer arbitrary program behavior from C# text. Add a refusal fixture when introducing a new construction pattern. In the [reference procedure](../../../../website/src/content/docs/contributors/api-reference.md), follow the compiled control and reciprocal link checks before publishing.

## Scope and exceptions

New vehicle repeat credit requires a [score replay](../../../../beamng.cad/FramePipeline/harness_jobs.py). The original result, submitted receipt and replay must agree on telemetry, identity, metrics, checks, verdict and qualification. Replay uses the selected package manifest and a temporary copy because motion analysis can write reports. If the scorer acquires a new file dependency, include it in the replay inputs and extend the [independent client](../../../../tests/fixtures/architecture/vehicle_score_refusal.py). Keep previously credited receipts readable under their existing pins. This check establishes internal consistency. It cannot attest that an entire recording was produced by a live application.

The [project revision tests](Test-ProjectRevision.ps1) cover direct drafts, snapshots, forks and concurrent edits. The [brake fixture](Test-SavedBrakeContact.ps1) changes a saved area and every contributing face together. Consistent arithmetic alone cannot authorize the new measurement. The [managed fixture](../../../../tests/fixtures/architecture/ManagedContracts/Program.cs) resolves two synthetic occurrences with the production strap and mount owners. It changes a valid stiffness, offset and occurrence reference independently before save. A new save attempt cannot reuse the result.

An unchanged strap can follow a mount geometry refresh. The save guard checks the changed mount's shape, physical owner and installed span. Only live resolution can establish what the persisted CAD references denote. A template reset can clear a binding, a fork copies the reloaded source, and an unrelated edit can preserve a previously saved inconsistent contact. The offline measurement receipt still refuses that contact.

Session owners keep nested helpers private because those types can access the owner's private state. The inspector rejects extra fields or accessors issuing that session, including generic and array results, by-reference returns and explicit interface implementations. The fixture uses the installed .NET SDK compiler with Windows Framework references to exercise C# 8 syntax. Ordinary value getters remain available. Type erasure, mutable collections and indirect side effects still require behavioral review.

For saved projects, [companion state](../../../../tools/Test-CompanionState.ps1) tests pinned project and receipt identity and preserved bytes on refusal. [Configuration capture](../../../../tests/test_configuration_capture.py) covers older saved settings. [Project revision](Test-ProjectRevision.ps1) exercises concurrent edits. The public linked operation requires its owning STA before it acquires the saved link. The private activation helper consumes that link.

The compiled check compares declared public static methods and ordinary public instance methods on visible types. It permits the two existing `SolidWorksCaptureApi.PublishAsync` overloads for callers with and without progress reporting. The add-in host owns `MainSwAddIn.OnConnect` and `OnDisconnect`. The fixture editor serializes an editable `GenerationReview` through `Load` and `Save`. These four named helpers have no public operation ID. Loading the draft grants no frame qualification. Session property accessors still support inspection, including the workspace's internal project getters.

The [Blender adapter](../../../../beamng.cad/FramePipeline/alpha_worker.py) reads a job from the command line and invokes the wrapping routine directly. The [preparation fixture](../../../../tests/test_preparation.py) checks the handoff without launching Blender. The audit parses the pipeline sources and checks module-level main guards, argument reads, common entry calls and package entry files. It can miss dynamic calls or a new launcher convention. Add a discovery case with the first caller using that convention. Of the 22 workers, 21 ship with the add-in. The benchmark uses [synthetic_vehicle.py](../../../../beamng.cad/FramePipeline/synthetic_vehicle.py) only in the source checkout.

A shipped Python operation must name a registered worker in [RuntimeFiles.props](../../../../beamng.cad/RuntimeFiles.props). The same runtime inventory covers Lua entry points. A repository-only operation must point to an existing script. Specify the script path directly with an optional action. Several scenarios can share the same dispatcher.

Method counts cannot detect a replacement with the same name and count, the meaning of a method body, or changes to objects accessible through getters. Dynamic Python dispatch and custom launch conventions may escape static discovery. The job import check covers direct access patterns and leaves dynamic imports, indirect aliases and database access outside its guarantee. A fixture path establishes discoverability only. The [compiled fixture](../../../../tests/fixtures/architecture/Construction.cs) and [admission tests](../../../../tests/test_engineering_contracts.py) independently exercise positive and negative builds.

## Running the checks

From the repository root:

```console
python tools/campaigns/areas/architecture/audit.py
python tools/campaigns/areas/architecture/audit.py --lookup component.captureMountPoints
python tools/campaigns/areas/architecture/audit.py --report
python -B -m unittest discover -s tests -p test_engineering_contracts.py
python -B -m unittest discover -s tests -p test_button_reference.py
```

Normal Windows add-in builds generate the registered factory before compilation and inspect the resulting DLL after the build. `ActionGeneratorPython` can select an explicit Python executable. To inspect an existing build:

```console
python tools/campaigns/areas/architecture/audit.py --assembly beamng.cad/bin/ci/beamng.cad.dll
python tools/check-project-map.py --output beamng.cad/bin/ci
```

Check a fresh build directory. The [add-in project](../../../../beamng.cad/beamng.cad.csproj) must copy [replay.html](../../../../dependencies/cad-calibration/Test%20Harness/frame_harness/replay.html) beside [report.py](../../../../dependencies/cad-calibration/Test%20Harness/frame_harness/report.py). The [inventory](../../../../tools/check-project-map.py) checks that destination. Run full verification with report retention through the built calibration worker to exercise the template. A source checkout can hide an omission from the bundle.

Read the study status and each original result before packaging. A worker can exit successfully after saving an instrument failure. The [qualification reader](../../../../dependencies/cad-calibration/Test%20Harness/frame_harness/acceptance.py) checks the original recordings and the reviewed image hashes before granting a qualified package. See the [checkpoint](checkpoint.md) for the native runs and [publication tests](../../../../tests/test_frame_qualification.py) for refusals.

The Windows CI fixture compiles independently authored saved records, helpers and closed or writable sessions, then runs the same assembly inspector and admission check. Run `powershell.exe -NoProfile -STA -File tools/Test-ButtonHandbook.ps1 -BuildDirectory beamng.cad/bin/ci` against that build. It checks concrete factory delegates, clicks the compiled controls with isolated command receivers, exercises dialog results and intercepts F1 and menu navigation before browser or clipboard access. These checks do not launch SolidWorks or BeamNG. Existing compiled workspace and handbook panel gates remain required.

## Adding a contract

In [scenarios.json](scenarios.json), map each operation ID to its reviewed `entryPoint` under `operations`. Use `managed` for an additional managed target. Under `factories`, map the namespace-relative factory name to its consuming instance method or `null` for a read-only result. For a session with several actions, list every instance method by name. The compiled check requires each method exactly once, including preview and cancellation. Keep any alternate selector with the same owner. Run the commands above and test an invalid caller through the real boundary. A new public overload needs explicit review of both its caller and its admission checks.

An ordinary helper or editable draft can be constructed normally. Register a new serialized record with the scenario that owns its consumer. Register a public operation or executable worker before introducing a caller that relies on it. If creating a value requires reading CAD state, verifying bytes or acquiring a resource, let that owner issue it and retain the consuming operation's external-state checks.

Keep the distinction between source admission, native evidence and physical qualification. The recovered #58 contracts cover staged coilover and mount edits, validated template intake, shared calibration-report ownership, and evidence-backed recording and qualification admission. The [checkpoint](checkpoint.md) records the current refusal, compatibility and bundle evidence, protected integration handoff, and remaining native acceptance queue. Actual CAD ownership and editing, fresh Drive recordings and physical strap qualification require their own evidence; source-linked fixtures and compilation do not establish those outcomes.
