---
title: "Install and register the add-in"
description: "Download the Windows installer, enable the SolidWorks add-in, and choose whether to install the offline handbook."
sidebar:
  order: 3
---

## Windows installer

**[Download BeamNG.cad for Windows (64-bit MSI)](https://github.com/mcneds/BeamNG.cad/releases/latest/download/BeamNG.cad-x64.msi)**

The installer registers the add-in for **64-bit SolidWorks on Windows**. The download follows the published release selected as latest. To install a specific release, open its [GitHub release](https://github.com/mcneds/BeamNG.cad/releases) and choose **BeamNG.cad-x64.msi** under **Assets**. Newer development builds are available separately from Actions, as described below.

:::caution[Check your SolidWorks version before installing]
**SolidWorks 2023 is the only tested major version; its exact service pack is unknown.** Other majors are untested and may have API or stability problems. Check the release's compatibility notes and the [version matrix](/reference/solidworks-compatibility/).
:::

1. Save your work and close SolidWorks.
2. Run the downloaded MSI and approve the installation for all users. To include a searchable local copy of this handbook, select **Offline handbook and local web server** in the feature list.
3. Start SolidWorks and open **Tools > Add-Ins**. Enable **beamng.cad** and select its **Start Up** checkbox if you want it to load each time.
4. Open **Settings** on the beamng.cad tab. Choose **Detect tools**, review the Python and Blender paths it finds, then choose **Apply settings**. See [tool paths and output folders](/start/settings/) to set a path manually.

If you installed the offline handbook, open **BeamNG.cad Handbook** from the Windows Start menu or **Open offline handbook** from add-in Settings. The local server opens the bundled pages in your browser. Search and diagrams work offline. Close the server window when you finish.

### Open a prepared vehicle without SolidWorks

The **BeamNG.cad Desktop** development installer includes the Windows viewer, Python runtime and vehicle workers. In a successful [Windows installer run](https://github.com/mcneds/BeamNG.cad/actions/workflows/installer.yml), download the artifact beginning `BeamNG.cad-Desktop-`. Extract it, run `BeamNG.cad.Desktop.msi` and open **BeamNG.cad Desktop** from Start.

1. Choose **Open capture** and select the prepared vehicle's `capture.json`. Keep the capture folder and its contents together. For the sample vehicle, extract the included `capture.zip` to a new folder first.
2. Choose **View and edit**. Pick a component in the tree or the view. **Hide selected** and **Show all** control visibility. Turn on **Named points** and choose between overlapping points by name and owner.
3. For the Analytic Roadster, select the accessory, choose **Seat camera**, then **Use selected component**. Enter the height in millimetres. Choose **Save copy and close** and name a new folder beside the original capture. The desktop reopens the saved copy.
4. Choose **Export vehicle** and name a fresh export folder. Wait for the ZIP path or choose **Cancel**. The folder also contains the build receipt `capture-build.json`. If a source file changed, reopen the capture before trying again.

### Try a development build

Open the [Windows installer workflow](https://github.com/mcneds/BeamNG.cad/actions/workflows/installer.yml), choose a successful packaging run for the commit or pull request you want, and download its **Artifacts** entry beginning `BeamNG.cad-development-`. Extract the archive and run its MSI. Artifact and MSI names include `pr-N`, `main` or `manual`, the run number, attempt and shortened built commit. A manual run remains a development build even when it targets a release tag.

These packages install as **BeamNG.cad Development**. They can contain changes newer than the latest published release. CI verifies packaging and offline checks; native SolidWorks compatibility and physical accuracy require separate evidence. Check the run and its changes before installing. The installed `build-info.json` beside `beamng.cad.dll` identifies the channel, version, actual built commit and CI run. The downloaded copy also records the MSI SHA-256. Include it when reporting a problem; pull request merge and source-head commits are identified separately.

### Update, change features, or uninstall

Close SolidWorks and the handbook server before making changes. To update within your current channel, check the new build's tested hosts, dependency changes and project migration notes, then download and run its MSI. Keep a backup of the complete CAD/project pair before opening it with a new host or add-in version. A higher MSI version upgrades the installation; an older package or different rebuild with the same version is blocked. Use the original MSI for **Repair** or **Change**, including adding or removing the offline handbook.

**To switch between release and development**, run the MSI for the channel you want. Setup replaces the installed add-in and keeps your offline handbook selection. The channels use different version numbers, so you can switch even if the new MSI has the same or a lower number. Your saved settings, CAD projects, mods and separately installed tools are kept.

Older installers, including the published v0.2.0 MSI, still require you to uninstall the other channel first. If setup displays that message, use a newer installer or remove the current app in **Settings > Apps > Installed apps**. An intentional downgrade within the same channel also requires removal first.

### Switch from a developer checkout

A per-user developer registration takes precedence over the machine-wide MSI copy. The **Developer registration** page appears before the final installation or repair confirmation. Choose **Yes** to allow setup to back up an existing developer registration and register the MSI copy. The default **No** cancels installation only if a developer registration would be replaced; ordinary MSI upgrades continue normally. **Cancel** leaves setup without applying changes. The backup contains registry settings; keep the developer build folder and dependencies if you want to return to it.

During a normal interactive uninstall, the **Restore developer registration** page appears before the final removal confirmation, with **No** selected by default. Choose **Yes** to restore an eligible backup, **No** to uninstall while retaining backups, or **Cancel** to keep the MSI installation. A newer developer registration is preserved rather than overwritten by an older backup. Per-user backups remain associated with their original Windows account. Upgrades retain the backups without restoring developer overrides between versions.

The original MSI or Windows Settings can still remove the installed product when its DLL is missing. For unattended migration and restoration, see the [installer options](https://github.com/mcneds/BeamNG.cad/blob/main/installer/README.md#developer-registration-and-restoration). Older installers that display a blocking developer-registration message need a new build or a separately backed-up developer unregistration; an existing download does not acquire the new installer behavior.

If setup fails, include its Windows Installer log and the downloaded `build-info.json` with your report. Setup saves a log automatically; registration-planning errors display its location and the failed step. To choose a log location yourself, run `msiexec /i package.msi /L*V setup.log`.

## Prerequisites

| Tool | Purpose |
| --- | --- |
| 64-bit SolidWorks on Windows | Native body selection, persistent references, materials and mates. Only the 2023 major version has been tested; see the [compatibility matrix](/reference/solidworks-compatibility/#current-compatibility-matrix). |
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

The package manifests supply the numerical and wizard dependencies. The hull
worker needs the CGAL alpha-wrap binding; if unavailable for your interpreter,
configure a separate **CGAL Python** environment. Select its executable in
Settings, and install/configure Blender separately.

## Build from a developer checkout

From the project root, run:

```powershell
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false
```

This compiles without machine-wide registration. Keep all dependencies and the copied `FramePipeline` directory beside `beamng.cad.dll`.

To package a local development MSI, follow the [installer build instructions](https://github.com/mcneds/BeamNG.cad/blob/main/installer/README.md). Packaging additionally requires Python 3.11+, the website toolchain, Go and WiX.

## Register a developer checkout

A first installation needs the machine-wide SolidWorks add-in entry. Close CAD, then reserve the workstation for the registering build from an administrator PowerShell terminal:

```powershell
& .\tools\Invoke-WithSolidWorksSlot.ps1 -Purpose 'First add-in registration' -Action {
    dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=true --disable-build-servers
    if ($LASTEXITCODE) { throw 'Registration build failed.' }
}
```

The add-in GUID is `CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60`. The build's xCAD registration creates the native entry.

For an existing installation, point this user's COM registration at the current build:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/Register-CurrentUser.ps1
```

Use 64-bit Windows PowerShell. The script reserves the session, requires the machine-wide entry to exist and backs up prior per-user registration keys. For a different output directory, pass `-OutputDirectory 'C:\path\to\net472'`. Ordinary builds keep registration disabled. The Windows installer retains its own installation workflow.

## Load and confirm

Save CAD work and restart SolidWorks after replacing the DLL. Toggling the add-in cannot reliably unload its managed assembly. Enable **beamng.cad** in the SolidWorks add-ins dialog, then open a saved top-level assembly.

Look for **Frame**, **Mod** and **Settings** actions on the beamng.cad CommandManager tab. Set up [tool paths and output folders](/start/settings/) before preparing geometry.

If activation fails, check the effective DLL path, adjacent dependencies and [troubleshooting](/reference/troubleshooting/).
