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
| Durable jobs | The write boundary requires a `PreparedBuild`, `PreparedSweep` or `VerifiedVehiclePlan`. It rechecks new inputs, compares exact retries and rejects conflicting request IDs. Each executor loads the stored request for its own running job type. | The [job fixtures](../../../../tests/test_api_extensions.py) exercise an indirect caller, changed ZIPs and wrong dispatch. The cooperative boundary assumes a trusted SQLite store and normal Python object construction. External files can still change after insertion and must be checked at use. |
| Components Capture | The generated factory binds its stable handbook ID to `component.captureMountPoints` and passes the registered native entry point to the UI adapter. The ordinary constructor is private. | The existing `MountPointCapture` owner performs capture and commit validation. Other controls retain their current construction. |

The factory generator checks the registered adapter and requires its placement in the workspace. It does not impose a raw WinForms constructor ban across the rest of the UI. The later typed command catalog requires a separate migration of the current controls and their help identities.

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

The Windows CI fixture compiles independently authored saved records, helpers and closed or writable sessions, then runs the same assembly inspector and admission check. The managed button-handbook fixture verifies the real registered button's private construction, callback and stable hover/help identity after a caption change. These checks do not launch SolidWorks or BeamNG. Existing compiled workspace and handbook panel gates remain required.

## Adding a contract

An ordinary helper or editable draft can be constructed normally. Register a new serialized record with the scenario that owns its consumer. Register a public operation or executable worker before introducing a caller that relies on it. If creating a value requires reading CAD state, verifying bytes or acquiring a resource, let that owner issue it and retain the consuming operation's external-state checks.

Keep the distinction between source admission, native evidence and physical qualification. The recovered #58 contracts cover staged coilover and mount edits, validated template intake, shared calibration-report ownership, and evidence-backed recording and qualification admission. The [checkpoint](checkpoint.md) records the current refusal, compatibility and bundle evidence, protected integration handoff, and remaining native acceptance queue. Actual CAD ownership and editing, fresh Drive recordings and physical strap qualification require their own evidence; source-linked fixtures and compilation do not establish those outcomes.
