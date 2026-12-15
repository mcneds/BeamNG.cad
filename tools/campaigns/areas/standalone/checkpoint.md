# Standalone BeamNG.cad

## Current decision

The Phase 1 viewer and builder pass on the extracted desktop MSI at the reviewed Roadster inputs. The final acceptance gate is the [Windows installer workflow](../../../../.github/workflows/installer.yml) on this revision. Require a successful `desktop-install` job with a fresh Windows runner, no checkout, no SolidWorks, the Start menu entry and the installed rebuild receipt. A staging test alone leaves the installation decision open.

## Next outcome

When the clean runner confirms installation, stop at Phase 1. [Unified automation](procedure.md#phase-2--unified-automation) requires a separate goal. Live CAD, release distribution and runtime qualification remain open.

## Phase 1 evidence

Phase 0 landed in [#163](https://github.com/mcneds/BeamNG.cad/pull/163) at `24a2f86`. Phase 1 started at `b1843cc` and incorporated [#168](https://github.com/mcneds/BeamNG.cad/pull/168) at `b154484`. The input is the sealed [Analytic Roadster](../../../../tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip) identified below. Its parent manifest SHA-256 is `5f28f78c141517cad646f0b8d9cc9c3e5bd5e62c39bf7943000139add3728e29`.

- **Viewing.** The extracted MSI loaded 33 components and 70 named points. The center pick resolved to the floor, hiding removed the hit and restoring returned it. Duplicate frame and floor names resolved by ID. The coincident left front hub and shaft required an explicit owner choice. The source workspace check covered all four coincident pairs and 62 bodies.
- **Editing.** A stale snapshot failed with `snapshot_mismatch` and a foreign owner failed with `missing_component`. The editor saved 650 mm on `accessory` in a child. A second desktop instance reopened it. Cancelling a build left the requested directory absent. The parent file inventory and reviewed definition bytes matched the originals.
- **Rebuilding.** The extracted worker used CPython 3.12.16, NumPy 2.3.5, SciPy 1.17.0 and Pillow 13.0.0. The local `capture-build.json` bound the parent to child `54f365aeee4395a919068d8a243c85bc3f5c43ff812e2f922d1aad7c95175cb0`. The archive matched the receipt and contained a Seat camera driven by a 0.65 m default. Compare each fresh ZIP with its own receipt. The [installed test](Test-Desktop.ps1) and [export comparison](check_export.py) run against the installed files using the same criteria.

Review of [#172](https://github.com/mcneds/BeamNG.cad/pull/172) exposed a saved camera with a foreign owner that initially reached the ready state. The updated desktop refused both this capture and a correctly re-pinned capture with a 3.5 m camera, preserving the prior selection. The first clean installation stopped at MSI 1619 on a mixed-separator path. The job now resolves the full Windows filename before invoking Windows Installer.

The registration-disabled add-in and offline camera checks matched all 41 packaged entries at both heights. Raising the setting from 400 to 650 mm moved the camera by [0, 0, 0.25] m within 0.000001 m per axis. The separate guided assignment check resolved the 46-row input in three actions.

The [desktop installer](../../../../installer/Desktop.wxs) owns its own directory and shortcut. The desktop stages output outside the source and uses the capture operations for validation, derivation and generation. The original add-in installer still owns COM registration and the optional offline handbook. For the development MSI and opening a prepared capture, follow the [handbook](../../../../website/src/content/docs/start/install.md#open-a-prepared-vehicle-without-solidworks).

## Phase 0 evidence

The seat-camera workflow passed the Phase 0 acceptance checks on Windows. The add-in and standalone workspace both reference the same WinForms control and engineering rule assemblies. Registration-disabled builds succeeded with .NET SDK 10.0.405. Each of the three CAD-independent projects rejected an injected interop reference at compile time with BCAD001.

The [source inventory](baseline.md) was taken at 2c57678. Phase 0 started from 856800a. The inventory identified 26 headless operations with managed add-in entry points and no declared live session. At abb5baa, the workstation settings change brought the catalog to 97 operations, including 28 headless managed entries with no declared live session. The 274 controls included 110 public, 92 planned and 72 interface actions. Extracting the seat rule leaves project persistence in the add-in assembly. The current installer still requires its Addin feature.

| Responsibility | Owner after Phase 0 | Verification |
| --- | --- | --- |
| Engineering rule | BeamNG.Cad.Application validates exactly one case-sensitive component ID and a finite height between 0 and 3 metres, inclusive. | Endpoints, foreign and ambiguous IDs, out-of-range and nonfinite inputs. |
| Shared UI | BeamNG.Cad.Controls owns the real seat editor. Both Windows hosts reference it. | Duplicate display labels, exact selection, millimetres to metres, Off, save and cancel. |
| Native host and persistence | VehicleConfiguration verifies the saved-project pin, locks, saves, and issues a receipt. Caliper measurement still accesses SolidWorks. | The compiled add-in accepted valid edits and refused stale or invalid edits with identical saved bytes. |
| Desktop, CLI and workers | The workspace submits a pinned capture edit to the existing Python derivation operation. Direct Python callers retain input validation. The calibrated worker builds the package. | A changed capture pin was refused. Reopening and building child captures succeeded. |
| Intake and distribution | Universal owns neutral geometry and reference authoring. The API catalog owns operation discovery and receipts. Installer and runtime qualification have their own campaign milestones. | See the [milestone prompts](procedure.md) for acceptance. |

The sealed Roadster capture has SHA-256 `9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`. Changing the editor from 400 mm to 650 mm moved the packaged camera by [0, 0, 0.25] m, within the 0.000001 m per-axis tolerance. The workspace reopened its edited capture and selected the expected floor body among 33 components and 62 bodies. Verification used the pinned Python 3.12.16 environment.

## Reproduce

Run the [Universal camera and workspace checks](../universal/procedure.md#offline-seat-camera) on a fresh Roadster output and the [saved project revision checks](../architecture/Test-ProjectRevision.ps1) on a registration-disabled add-in build. Run [Test-SeatBoundary.ps1](Test-SeatBoundary.ps1) in Windows PowerShell STA with `-BuildDirectory` pointing to that build and a fresh `-WorkDirectory`. After building the workspace, run [Test-IndependentBuild.ps1](Test-IndependentBuild.ps1) from the repository root with a fresh work directory. The Windows CI jobs invoke both tests. The standalone capture edit, configuration query and generated camera Python suites contain 19 additional checks.
