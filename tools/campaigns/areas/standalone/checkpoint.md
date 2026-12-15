# Standalone BeamNG.cad

## Current decision

The seat-camera workflow passes the Phase 0 acceptance checks on Windows. The add-in and standalone workspace both reference the same WinForms control and engineering rule assemblies. Registration-disabled builds succeeded with .NET SDK 10.0.405. Each of the three CAD-independent projects rejected an injected interop reference at compile time with BCAD001.

## Next outcome

The next campaign goal is the [Phase 1 clean Windows install and prepared-vehicle workflow](procedure.md#phase-1--desktop-viewer-and-builder). Its acceptance requires installing the desktop and workers on a machine without SolidWorks or a source checkout, then viewing, editing, reopening and rebuilding the Roadster. Independent installation and live CAD qualification remain open.

## Phase 0 evidence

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
