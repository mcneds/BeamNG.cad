# Engineering contract admission

The audit identifies the owner of a fact when a caller begins to rely on it: a saved project becomes an edit, a native selection becomes a capture session, or a verified request becomes a queued job. Editable drafts and saved records remain compatible. The operation consuming them still establishes their identity and validity.

## Current scope

The source inventory covers 28 routes in `ARCHITECTURE.md`, 28 scenario families, 62 public operations and 21 executable Python workers. It declares 79 saved CLR types and nine owner-issued operation factories for comparison with the compiled add-in. Run the audit to obtain the counts for the current revision; the compiled inventories require a Windows build.

The combined inventory assigns `project.openSaved` and its `SavedProjectOpening.Open` factory to saved-project, and `package.inspectDelivery` and its `PackageDeliveryInspection.Open` factory to package-build. Their Resume and Latest variants share the same operation owners. `companion.openLinked` and its `CompanionOpening.Open` factory also belong to saved-project and require the owning SolidWorks thread. These additions declare no new saved `DataContract` type. The Drive frame profiler remains development tooling and supplies no public operation or native acceptance receipt.

Each [scenario](scenarios.json) names its production owner, required fact, current boundary, refusal case and a maintained fixture. A fixture path is a verification route. It does not assert that every operation in the family has passed that fixture or that native CAD and vehicle behavior are qualified.

| Boundary | Admission check | Remaining responsibility |
| --- | --- | --- |
| Public operations and executable Python workers | An operation or executable worker must belong to one scenario; operations describe their host, inputs, outputs, provenance and reply. | The owner validates actual arguments and external state. |
| Saved CLR records | Every compiled `DataContract` type appears in a scenario inventory. | Readers preserve compatibility and validate the fields they consume. Registration does not validate live CAD references. |
| Owner-issued sessions and receipts | Catalogued factories must exist in the compiled assembly. Their returned session is sealed, has private constructors and exposes no writable fields or property setters outside the owner. | The operation checks its external inputs again at use; native operations additionally verify their owning thread, document and configuration. |
| Durable jobs | Maintained Python workers may not reach through the verified job owner to its private persistence function. | Existing `PreparedBuild`, `PreparedSweep` and `VerifiedVehiclePlan` admission, retry identity, execution and receipt checks remain in their current owners. |
| Public engineering controls | The generated factory binds a private route to a sealed view or a dialog confirmation. The [catalog](../../../../beamng.cad/UI/button_help.json) supplies its help and ordered operation IDs. | The original operation owner still validates selections, revisions and commits. |

## Public command inventory

[commands.json](commands.json) records the migration. Look up an anchor in `routes` to find its factory, source file (defaults to the view), placement count (defaults to one), automation name, adapter target and any event subscriber. Match each operation ID to its execution host and entry point in `operations`. The build compares these expectations to both shipped catalogs. The [adapters](../../../../beamng.cad/UI/RegisteredButton.cs) use the view?s existing guard. Capture receives `MountPointCapture.Begin` directly. Dialog confirmation returns OK to the enclosing workflow, which retains the pin acquired before showing the dialog.

| Surface | Placement and dispatch | Required host acceptance |
| --- | --- | --- |
| Overview, Project and template setup | Reuse the same factory on both pages. Resume has a second destination. Import and Continue switch identity and callback together. | Reopen, cancel and change active documents. Check layout selection, template backup and stale receipt refusal. |
| Components, brakes, straps and mounts | Direct task guards, inspection and companion events, named assignment fields and dialog confirmations. Next step uses the explicit companion state. | Verify configuration, selections, midpoint, edit versus remeasure, strap removal, source versus copied-body removal and rollback on refusal. |
| Build and appearance | Both packaging placements use one adapter. The variant dialog has its own Build anchor. | Compare saved appearance, calibration, native capture and pinned variant receipts. Check cancellation and changed inputs. |
| Verify, delivery and jobs | Package checks branch by artifact. Submit plans before running. Query and cancel retain distinct operation IDs. The manager keeps explicit and latest receipt modes. | Exercise the pinned ZIP, scenario and attachment routes, stale revisions, job cancellation and result identity on the appropriate host. |
| SolidWorks command bar | `bar` pins each group member, numeric ID and handbook anchor. Navigation, folder opening and the planned frame highlight have no public API binding. | In SolidWorks confirm command availability, hover, Ctrl-click and normal dispatch on a valid document and a switched document. |

Use `count` for identical placements and `variantOf` for a distinct placement with the same public identity. A new public action requires a canonical route. Use `alternateFor` for a navigation state of the same control. A caption alone never changes the registered operation. Interface and planned controls may still use ordinary WinForms constructors. The planned attachment-draft Capture and named Materials highlight remain separate from the registered component actions. The API campaign owns promotion of pending operations.

The source checks cover catalog admission, direct factory calls, known button helpers, registered task wiring and declared subscriptions. They do not infer arbitrary program behavior from C# text. Add a refusal fixture when introducing a new construction pattern. In the [reference procedure](../../../../website/src/content/docs/contributors/api-reference.md), follow the compiled control and reciprocal link checks before publishing.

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
```

The Windows CI fixture compiles independently authored saved records, helpers and closed or writable sessions, then runs the same assembly inspector and admission check. Run `powershell.exe -NoProfile -STA -File tools/Test-ButtonHandbook.ps1 -BuildDirectory beamng.cad/bin/ci` against that build. It checks concrete factory delegates, clicks the compiled controls with isolated command receivers, exercises dialog results and intercepts F1 and menu navigation before browser or clipboard access. These checks do not launch SolidWorks or BeamNG. Existing compiled workspace and handbook panel gates remain required.

## Adding a contract

An ordinary helper or editable draft can be constructed normally. Register a new serialized record with the scenario that owns its consumer. Register a public operation or executable worker before introducing a caller that relies on it. If creating a value requires reading CAD state, verifying bytes or acquiring a resource, let that owner issue it and retain the consuming operation's external-state checks.

Keep the distinction between source admission, native evidence and physical qualification. The recovered #58 contracts cover staged coilover and mount edits, validated template intake, shared calibration-report ownership, and evidence-backed recording and qualification admission. The [checkpoint](checkpoint.md) records the current refusal, compatibility and bundle evidence, protected integration handoff, and remaining native acceptance queue. Actual CAD ownership and editing, fresh Drive recordings and physical strap qualification require their own evidence; source-linked fixtures and compilation do not establish those outcomes.
