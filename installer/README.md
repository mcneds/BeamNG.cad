# Windows installer

Build on x64 Windows with the project's .NET and website toolchains, **Python 3.11+**, Go 1.20+ and WiX 6 with its matching `WixToolset.UI.wixext` extension. Install the website dependencies with `npm ci` in `website` if needed. The finished package runs without the build toolchains. SolidWorks and the add-in's external workflow tools are installed separately.

**SolidWorks 2023 is the only tested major version; its exact service pack is unknown.** Other majors are untested. Follow the [compatibility matrix, verification suite and release policy](../website/src/content/docs/reference/solidworks-compatibility.md) before extending coverage. MSI checks cover packaging and Windows installation; native compatibility and physical qualification need their own evidence.

## Channels and build identity

The [Windows installer workflow](../.github/workflows/installer.yml) distinguishes these packages:

| Trigger | Channel and Windows app name | Download |
| --- | --- | --- |
| Pull request into `main` or `integration/**` | PR preview — **BeamNG.cad Development** | Actions artifact labelled `development-pr-N` |
| Push to `main` | Development snapshot — **BeamNG.cad Development** | Actions artifact labelled `development-main` |
| Manual run, including one targeting a tag | Manual development build — **BeamNG.cad Development** | Actions artifact labelled `development-manual` |
| Push of an exact `vMAJOR.MINOR.PATCH` tag | Release — **BeamNG.cad** | GitHub Release, published after the tested assets are verified |

The shared [verification policy](../CONTRIBUTING.md#pull-requests-and-review) can omit installer packaging for plain Markdown edits. Tag and manual runs always build the installer; other runs provide a download only when their `package-build` job succeeds.

Development artifact names are `BeamNG.cad-development-{pr-N|main|manual}-rRUN-aATTEMPT-g12SHA-windows-x64`; their MSI uses the same identity with an `-x64.msi` suffix in place of `-windows-x64`. Release artifacts use `BeamNG.cad-release-vMAJOR.MINOR.PATCH-rRUN-aATTEMPT-g12SHA-windows-x64`. `RUN` is the workflow run number, `ATTEMPT` its attempt, and `12SHA` the first twelve characters of the built commit. The public release MSI keeps the stable asset name **BeamNG.cad-x64.msi**. A development build does not advance the [latest release download](https://github.com/mcneds/BeamNG.cad/releases/latest/download/BeamNG.cad-x64.msi).

Installed `build-info.json`, beside `beamng.cad.dll`, records the channel, product version and actual built commit, plus the workflow run URL and identifiers for CI builds. A pull request's built merge commit and source head are recorded separately. The distribution copy adds `msi_sha256`, the digest of the packaged MSI. Keep that receipt with the download when reporting a problem; local builds identify their source as local. Diagnostics can read this public build identity independently of vehicle capture, package and recording identities; its presence grants no engineering qualification.

Development MSI versions use `(run_number // 256).(run_number % 256).run_attempt`. Both counters must be in `1..65535`; overflow fails rather than wrapping. A rerun has a higher version than its earlier attempt, while every later run remains newer than an earlier run's reruns. These counters come from [GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/variables). Release versions must be greater than `0.0.0`, with each component within Windows Installer's [ProductVersion limits](https://learn.microsoft.com/en-us/windows/win32/msi/productversion): major/minor at most 255 and patch at most 65535. Suffixes, fourth components and leading-zero variants are not release tags.

## Build locally

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName installer
.\installer\Build-Installer.ps1 -Version 0.1.0
```

This convenience command builds a **development** MSI with local provenance and the supplied product version. It writes under the run directory and builds without registering the DLL. Use a higher version for a local upgrade; a different rebuild at the installed version is blocked. A local version does not publish a release or make the package part of the release channel.

## Install, upgrade and switch channels

The channels have separate fixed UpgradeCodes and share one installation directory and COM registration. Only one channel can be installed. Within a channel, a higher MSI version upgrades the installation; older packages and different same-version rebuilds are blocked. Use the original MSI for **Repair** or **Change**.

To switch channels, close SolidWorks and the handbook server, then run the destination MSI. Setup replaces the other channel in the same Windows Installer transaction and carries over the offline handbook selection. The two version sequences are independent, so the destination version can be lower, equal or higher. Early CI packages labelled `0.0.1` used the release UpgradeCode and count as release installs.

Older installers, including the published v0.2.0 MSI, still require a manual uninstall when they are the destination. Uninstall first for a downgrade within the same channel. Saved settings, CAD projects, mods and separately installed tools are preserved.

For unattended installation use `msiexec /i package.msi /qn`. To include the handbook, add `ADDLOCAL=Addin,Handbook`; interactive setup offers a feature tree. The optional handbook shortcut starts a read-only server on an available IPv4 loopback port. Its executable embeds the pages, search index and assets; closing its console stops it. Add-in Settings also exposes the launcher when installed.

### Developer registration and restoration

An existing developer DLL or COM registration does not block the welcome or maintenance screens. Use the original MSI or Windows Settings to reach **Repair** or **Remove**, including when the installed DLL is missing.

The **Developer registration** wizard page appears before the final installation or repair confirmation. Choose **Yes** to allow setup to back up and replace an existing developer registration. **No** is selected by default: it cancels installation or repair if developer registration would be replaced; ordinary MSI installation and upgrade continue normally. **Cancel** leaves setup without applying changes. A detected earlier MSI is identified on the page and upgraded through the normal Windows Installer transaction.

The backup covers only BeamNG.cad's 64-bit machine registration and the installing user's per-user override. It does not copy the developer DLL, dependencies or CAD files. Keep the complete developer build if you want to use it again. Existing MSI-owned registration is not archived as a developer build.

Normal interactive uninstall shows **Restore developer registration** before its final removal confirmation, with **No** as the default. **Yes** restores eligible backups after removing the MSI-owned registration. **No** removes the MSI copy and retains the backups; **Cancel** leaves the installation in place. Setup preserves a newer registration rather than replacing it with an older backup. A per-user backup belongs to its original account and is not restored into another account. Upgrades never restore developer overrides between versions. Basic UI uses a confirmation prompt; quiet operations use the explicit properties below.

The embedded helper handles registration without loading the add-in DLL or invoking SolidWorks. Backups and ownership records are kept in a protected machine registry store, separate from the installed files. Failed transactions use rollback snapshots; repairs and upgrades retain developer archives. Closing setup before execution does not create a backup or change registration.

Unattended choices are explicit:

```powershell
# Permit backup and replacement of a conflicting developer registration.
msiexec /i package.msi /qn MIGRATE_DEV_REGISTRATION=1

# Remove this MSI and restore eligible developer registrations.
msiexec /x package.msi /qn RESTORE_DEV_REGISTRATION=1

# Remove this MSI while keeping backups for later recovery.
msiexec /x package.msi /qn RESTORE_DEV_REGISTRATION=0
```

Without a migration choice, quiet installation refuses a conflicting developer registration. Quiet uninstall defaults to no restoration. Migration and restoration use Windows Installer rollback; disabling rollback prevents a registration-changing transaction. Older MSI packages still use their original blocking messages; download a new build to use this migration path. See the [installation guide](../website/src/content/docs/start/install.md) for the developer workflow.

### Diagnose a setup failure

Setup writes a verbose Windows Installer log automatically. A registration-planning error identifies the failed step, its error code and the log location. Include that log and the downloaded `build-info.json` when reporting a failure. For a predictable log location, run `msiexec /i package.msi /L*V setup.log`. Logs can include local account and installation paths; review them before publishing them publicly.

## When to publish a release

Publish a coherent, tested set of changes that users should install. Release timing follows useful outcomes; there is no fixed schedule or release for every merge. Development Actions artifacts serve intermediate commits and pull request testing.

- **Patch**, such as `0.1.1`: a targeted compatible bug fix, installer repair or maintenance improvement. A useful fix need not wait for a larger milestone.
- **Minor**, such as `0.2.0`: a meaningful new capability or substantial improvement. During `0.x`, deliberate breaking changes also require a new minor release with prominent migration and downgrade notes. After `1.0`, removing a declared compatibility contract requires a major release.

Before tagging, the chosen commit must pass the applicable CI and installer lifecycle checks. Smoke-test affected workflows; CAD capture or generator changes need the relevant native SolidWorks or BeamNG checks. Complete the release notes with changes, limitations, compatibility and migration evidence. Record any unrun checks explicitly and resolve gaps required for the release's claims. A packaging change alone does not establish that a new application release is ready.

## Publish a release

1. Copy the [release notes template](release-notes-template.md) to `installer/release-notes/vMAJOR.MINOR.PATCH.md`, complete all six sections and commit it on the intended release revision. Follow the [compatibility and data-contract requirements](../website/src/content/docs/reference/solidworks-compatibility.md#release-and-versioning-policy); record unrun native checks explicitly. The tag workflow rejects missing notes, empty required sections and remaining `REPLACE BEFORE TAGGING` markers.
2. Push that exact version tag to intentionally publish the release. The workflow builds and tests the MSI, stages a draft, uploads **BeamNG.cad-x64.msi** and **build-info.json**, verifies both assets, then publishes automatically. It combines the checked-in notes with the source commit, MSI digest, CI run link and GitHub's generated change list. A failed upload leaves the draft unpublished for retry.
3. Check the published result. A new version becomes latest only when numerically higher than the current recommended release, so an older maintenance release preserves the existing latest download.

For an interrupted publication, rerun the failed release job so it reuses the successful packaging job's artifact. Existing release notes are preserved and an asset with an identical digest is reused. Rerunning the packaging job produces a new build identity and may produce different MSI bytes. Different bytes under an existing asset name fail; use a new version instead of replacing released bytes or moving its tag. Review the applicable installation, activation, capture, generation and physical evidence before tagging; report outstanding qualification in the release notes.
