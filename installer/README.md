# Windows installer

Build on x64 Windows with the project's .NET and website toolchains, Go 1.20+ and WiX 6 with its matching `WixToolset.UI.wixext` extension. Install the website dependencies with `npm ci` in `website` if needed. The finished package runs without the build toolchains. SolidWorks and the add-in's external workflow tools are installed separately.

**SolidWorks 2023 is the only tested major version; the exact tested service pack is not recorded.** Other major versions are untested and may exhibit instability or API incompatibilities. Untested does not mean known-incompatible. MSI lifecycle checks do not establish native CAD compatibility. Follow the [compatibility matrix, verification suite and release policy](../website/src/content/docs/reference/solidworks-compatibility.md) before making a wider support claim.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName installer
.\installer\Build-Installer.ps1 -Version 0.1.0
```

The script writes the MSI under the run directory and builds without registering the DLL. Supply a higher three-part product version for each upgrade. The package uses the same UpgradeCode across versions. For unattended installation use `msiexec /i package.msi /qn`. To include the handbook, add `ADDLOCAL=Addin,Handbook`. Use the graphical feature tree for interactive installation or maintenance.

The optional Start menu shortcut launches a read-only HTTP server bound to an available IPv4 loopback port. The production pages, Pagefind index, and assets are embedded in its executable. Each launch owns its console and stops when the console closes. The add-in's Settings panel also exposes the launcher when it is installed.

The [Windows installer workflow](../.github/workflows/installer.yml) builds and tests the MSI on pull requests into `main`, pushes to `main`, and manual runs. Push a version tag such as `v1.2.3` on the intended release commit to build the MSI with that product version and attach the tested bytes as `BeamNG.cad-x64.msi` to that tag's GitHub Release. Use a new version tag for a new build. Users can select the matching release or install the latest MSI offline.

Prepare the [required compatibility notes](../website/src/content/docs/reference/solidworks-compatibility.md#release-and-versioning-policy) before pushing a release tag, and include them in the GitHub Release before announcing the download. The workflow preserves an existing release's notes when it uploads the MSI; if it creates the release, its automatically generated change list does not supply host verification evidence. The maintainer must supply tested major/service-pack pairs and evidence, untested hosts, known limitations, dependency versions and project/package migration behaviour explicitly. Preserve the 2023-only warning until additional native verification has been reviewed.

Before distributing a release, verify installation, add-in activation, repair, feature changes, upgrade and removal in a disposable Windows environment with SolidWorks. Keep development COM registrations out of this environment. Verify that uninstall preserves saved projects, user settings, installed vehicles and external tools.
