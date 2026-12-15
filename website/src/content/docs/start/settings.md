---
title: "Configure tools and folders"
description: "Configure tools and folders — beamng.cad documentation."
sidebar:
  order: 4
---

Open **beamng.cad → Settings** before your first generation.

**Browse…** puts the selected file or folder into the editor. Cancelling the picker keeps the pending value. **Discard changes** restores the values shown when you opened Settings or last applied changes. Choose **Apply settings** to save your edits.

If another window changed the same preference, your edit stays in the panel. Note the value you wanted, discard the pending change and reopen Settings to compare it with the saved value. Changes to other fields are preserved.

Applying a new build path here saves it for later. **Choose build directory** in Frame creates the folder and checks write access before accepting it. Existing builds keep their original paths. Choose a folder outside the XML settings and project selection files, including their backups.

When tool paths are missing, opening Settings starts a background check. Use **Detect tools** to run it again. It checks configured paths, Python launcher entries, active virtual environments, common installation folders, PATH, and Steam libraries. Python candidates are tested for the worker packages they can load. A single interpreter can cover multiple roles. An existing selection that fails its check is reported so you can browse to its replacement. Check the suggested paths and choose **Apply settings** to keep them.

| Setting | What to select |
| --- | --- |
| Python | An actual Python executable, not an unconfigured Store alias |
| Calibration Python | Python 3.11+ with the numerical dependencies |
| Blender | The Blender executable used for external preparation |
| CGAL Python | An interpreter with the required CGAL bindings |
| Material/settings source | The source files required by the selected generation workflow |
| Build directory | A writable location with room for geometry, reports and recordings |
| BeamNG installation | The directory containing `BeamNG.drive.exe` |
| Mods directory | The active BeamNG **user profile's** existing mods directory |
| Harness profile | A separate profile for owned verification sessions |

Use the BeamNG launcher's **Manage User Folder / Open in Explorer** action to find the active profile. The destination must be named `mods` and sit outside the game installation. A junction can have a different name. Settings keeps the path you chose and checks the folder it points to.

When you change either BeamNG path, **Apply settings** checks the two folders together. If another window saved the other path, the check uses that newer value. It also accounts for a detected default mods folder. If the folders overlap, the editor keeps your draft and leaves the saved settings unchanged. Choose the active profile's `mods` folder outside the installation and apply again.

## Example local paths

Replace these example paths with your local folders:

```powershell
$calibrationPython = 'C:\BeamNGCad\venv\Scripts\python.exe'
$game = 'D:\SteamLibrary\steamapps\common\BeamNG.drive'
$profile = 'C:\BeamNGCad\harness'
$manifest = 'C:\BeamNGCad\builds\vehicle\manifest.json'
```

Check the calibration interpreter from the project root:

```powershell
& $calibrationPython beamng.cad/FramePipeline/calibration_worker.py doctor
```

Resolve missing dependencies before preparing a frame.

## Saved settings and project state

Settings live at `%LOCALAPPDATA%\beamng.cad\settings.xml`, with a backup of the preceding save. Legacy TrueMeshExporter settings are read if the new file is absent. Selected projects are tracked separately per assembly.

Each save uses its own temporary file. When a project selection changes, the add-in saves the per-assembly choices and settings together. If another program locks either destination or its `.bak` backup, close that program and retry. The existing files and backups stay in place. If the add-in reports a recovery error, inspect the retained files before retrying. A project saved separately can already contain earlier edits.

Keep the assembly's `.truemesh-prep.json` and `.beamng-project.json` companions with its CAD files. Build receipts and exported geometry live in the selected build directory; moving only the project JSON can leave its referenced files unavailable.

**Save full build report** is off by default. Passing runs keep compact measurements and necessary evidence; failed runs retain diagnostics. Enable it before recording when raw telemetry is needed later.

Frame verification defaults to **Quick** in the UI. For a complete vehicle,
open **Verify** and click **Verify scenarios** to run the repeated driving tests.

## Local diagnostics

**Diagnostics → Open Logs Folder** opens saved diagnostic sessions. **Export Diagnostics...** creates a sanitized ZIP for a support report; **Refresh status** checks for potentially interrupted sessions. Logging failures do not block authoring, and exports are never uploaded automatically. See [diagnostic contents, retention and recovery](/reference/troubleshooting/#export-companion-diagnostics).
