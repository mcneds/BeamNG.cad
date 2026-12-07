# Windows installer

Build on x64 Windows with the project's .NET and website toolchains, Go 1.20+ and WiX 6 with its matching `WixToolset.UI.wixext` extension. Install the website dependencies with `npm ci` in `website` if needed. The finished package runs without the build toolchains. SolidWorks and the add-in's external workflow tools are installed separately.

**SolidWorks 2023 is the only tested major version; its exact service pack is unknown.** Other majors are untested. Follow the [compatibility matrix, verification suite and release policy](../website/src/content/docs/reference/solidworks-compatibility.md) before extending coverage.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName installer
.\installer\Build-Installer.ps1 -Version 0.1.0
```

The script writes the MSI under the run directory and builds without registering the DLL. Supply a higher three-part product version for each upgrade. The package uses the same UpgradeCode across versions. For unattended installation use `msiexec /i package.msi /qn`. To include the handbook, add `ADDLOCAL=Addin,Handbook`. Use the graphical feature tree for interactive installation or maintenance.

The optional Start menu shortcut launches a read-only HTTP server bound to an available IPv4 loopback port. The production pages, Pagefind index, and assets are embedded in its executable. Each launch owns its console and stops when the console closes. The add-in's Settings panel also exposes the launcher when it is installed.

The [Windows installer workflow](../.github/workflows/installer.yml) builds and tests the MSI. Push a version tag such as `v1.2.3` on the release commit to build that product version and attach the tested MSI as `BeamNG.cad-x64.msi` to its GitHub Release. Use a new version tag for each build.

Prepare the [required compatibility notes](../website/src/content/docs/reference/solidworks-compatibility.md#release-and-versioning-policy) before tagging, and add them to the GitHub Release before announcing the download. The workflow preserves existing release notes or creates an automatic change list. Include tested hosts and evidence, untested hosts, limitations, dependencies and project/package migrations. Retain the 2023-only warning until further native verification is reviewed.

Before distributing a release, verify installation, add-in activation, repair, feature changes, upgrade and removal in a disposable Windows environment with SolidWorks. Keep development COM registrations out of this environment. Verify that uninstall preserves saved projects, user settings, installed vehicles and external tools.
