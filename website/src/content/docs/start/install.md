---
title: "Install and register the add-in"
description: "Install and register the add-in — beamng.cad documentation."
sidebar:
  order: 3
---

The add-in runs inside **64-bit SolidWorks on Windows**. Building the documentation website does not require SolidWorks; see [Website maintenance](/contributors/documentation/) for that separate setup.

## Windows installer

Each tagged release has its own installer containing that version of the add-in and handbook. Download the [latest BeamNG.cad-x64.msi](https://github.com/mcneds/BeamNG.cad/releases/latest/download/BeamNG.cad-x64.msi) or choose a version from [GitHub Releases](https://github.com/mcneds/BeamNG.cad/releases). To update, run the newer MSI. Before the first packaged release, or to try a development build, download the artifact from a successful [Windows installer workflow](https://github.com/mcneds/BeamNG.cad/actions/workflows/installer.yml) run and extract the MSI.

Close SolidWorks, open the x64 BeamNG.cad MSI, and approve the machine-wide installation. In the feature tree, select **Offline handbook and local web server** if you want a searchable local copy. Enable **beamng.cad** in the SolidWorks add-ins dialog and tick its startup box if you want it loaded automatically. Open **Settings** to detect the external tools used by the workflows below.

Open **BeamNG.cad Handbook** from Start or **Open offline handbook** in add-in Settings. It opens your browser and serves the bundled handbook on this computer. Closing the server window stops it. Search, pages and bundled diagrams work offline. External links open their original websites.

Use the installer's **Change** option to add or remove the handbook later. Close SolidWorks and the handbook window before upgrading or uninstalling. To remove BeamNG.cad, select it in Windows **Installed apps** and choose **Uninstall**. Your saved settings, CAD projects, mods and separately installed tools are kept.

The MSI checks for an existing developer COM registration. If setup reports one, back up your registration and unregister the developer build before switching. In particular, a per-user override created by the script below takes precedence over a machine-wide install.

## Prerequisites

| Tool | Purpose |
| --- | --- |
| SolidWorks | Native body selection, persistent references, materials and mates |
| .NET Framework 4.7.2 or compatible later 4.x runtime | Load the installed add-in |
| .NET SDK with solution-format support and .NET Framework 4.7.2 targeting support | Build from source |
| Python 3.10+ | Basic generation workers |
| Python 3.11+ with NumPy, SciPy and Matplotlib | Calibration and analysis |
| Blender and a CGAL-capable Python environment | Native hull/mesh preparation |
| BeamNG.drive | Native simulation verification and installed vehicle review |

The installed add-in includes the project-authored calibration and wizard workers. Keep the supplied `dependencies/cad-calibration` source tree when building from a checkout. No BeamNG.tech or BeamNGpy installation is required for the native verification path.

## Prepare Python dependencies

If Settings already finds compatible Python environments, use those. For an MSI installation on a machine with 64-bit Python 3.11, you can create a dedicated environment in PowerShell:

```powershell
$workerEnv = Join-Path $env:LOCALAPPDATA 'beamng.cad\python'
py -3.11 -m venv $workerEnv
$workerPython = Join-Path $workerEnv 'Scripts\python.exe'
& $workerPython -m pip install 'numpy>=1.26' 'scipy>=1.15' 'matplotlib>=3.8' 'vtk>=9.7' cgal
& $workerPython -c "from CGAL import CGAL_Alpha_wrap_3"
```

In Settings, choose **Detect tools**, then **Apply settings**. If CGAL requires a different Python version on your system, use a separate compatible environment for **CGAL Python**. Select the material/settings source folder for your project.

For a checkout-based installation, create an environment from the project root:

```powershell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -e 'dependencies/cad-calibration/Test Harness' -e 'dependencies/cad-calibration/Vehicle Wizard'
& .\.venv\Scripts\python.exe -m pip install cgal
& .\.venv\Scripts\python.exe -c "from CGAL import CGAL_Alpha_wrap_3"
& .\.venv\Scripts\python.exe beamng.cad/FramePipeline/calibration_worker.py doctor
```

The local package manifests supply their numerical and wizard dependencies.
The bundled hull worker specifically needs the CGAL alpha-wrap binding; a generic
Python installation is insufficient. If the binding is unavailable for your
interpreter, configure a separate compatible **CGAL Python** environment.
Select the actual environment executable in Settings, and install/configure
Blender separately. These commands prepare dependencies; they do not test native
CAD export or game behaviour.

## Build from a developer checkout

From the project root, run:

```powershell
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false
```

This compiles without machine-wide registration. Keep all dependencies and the copied `FramePipeline` directory beside `beamng.cad.dll`.

## Register a developer checkout

A first installation needs the machine-wide SolidWorks add-in entry. From an administrator terminal, build without the registration override:

```powershell
dotnet build beamng.cad.slnx -c Debug
```

The add-in GUID is `CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60`. The build's xCAD registration creates the native entry.

For an existing installation, point this user's COM registration at the current build:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/Register-CurrentUser.ps1
```

Use 64-bit Windows PowerShell. The script requires the machine-wide entry to exist and backs up prior per-user registration keys. For a different output directory, pass `-OutputDirectory 'C:\path\to\net472'`.

## Load and confirm

Save CAD work and restart SolidWorks after replacing the DLL. Toggling the add-in cannot reliably unload its managed assembly. Enable **beamng.cad** in the SolidWorks add-ins dialog, then open a saved top-level assembly.

Look for **Project**, **Components**, **Materials**, **Joints**, **Driveline**, **Frame**, **Build**, **Verify**, **Delivery** and **Settings** on the beamng.cad CommandManager tab. These SolidWorks commands open the corresponding workspace in the docked beamng.cad Task Pane. Focused review and file-selection dialogs open separately. The Frame and Mod shortcuts also open workspaces in the Task Pane.

The panel starts without selecting a project or running generation. Choose **New from CAD?** for a separate project with unassigned groups, or resume/open existing work. Set up [tool paths and output folders](/start/settings/) before preparing geometry.

If activation fails, check the effective DLL path, adjacent dependencies and [troubleshooting](/reference/troubleshooting/).
