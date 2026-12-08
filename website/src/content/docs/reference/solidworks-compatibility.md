---
title: "SolidWorks compatibility and release policy"
description: "Tested and untested SolidWorks versions, native verification requirements, and add-in release compatibility notes."
sidebar:
  order: 6
---

**SolidWorks 2023 is the only tested major version; its exact service pack is unknown.** Other majors are untested and may have API or stability problems.

## Current compatibility matrix

| SolidWorks host | Status | Evidence and limits |
| --- | --- | --- |
| 2023, 64-bit Windows | **Tested major** | [Maintainer's report](https://github.com/mcneds/BeamNG.cad/issues/61); exact service pack/build and release-specific coverage unrecorded. |
| 2022 and earlier | **Untested** | Requires API review and the native suite below for each candidate major/service pack. |
| 2024 and later | **Untested** | Requires API review and the native suite below for each candidate major/service pack. |

**Known-incompatible:** none documented. Add a combination only with a reproducible failure, affected add-in version, workflow and linked issue. Preview/beta builds remain untested until separately verified; test final releases again.

Coverage depends on available users, maintainers and test environments. Adding a tested version requires the verification record below and a reviewed documentation change.

## Choose and report a release

Use the [installation guide](/start/install/) and read the selected [GitHub Release](https://github.com/mcneds/BeamNG.cad/releases), including its host, dependency and migration notes. The latest download follows the published release selected as latest; development Actions artifacts may contain newer commits. Neither channel expands host coverage by itself. If a build has no more specific evidence, retain the matrix's 2023-only, service-pack-unspecified boundary.

For a compatibility report, give the add-in channel, tag or commit, installer filename and SHA-256, Windows version, exact SolidWorks major/service pack/build from **Help > About**, and the smallest reproducible workflow. New installers include `build-info.json` beside the installed DLL; the distribution copy adds the MSI digest, and CI builds also identify the run. Identify whether the failure occurs during registration, activation, capture, reopen, material/mate review or generation. Include the exception and native error codes after removing private paths and CAD references. A loading failure and an incorrect capture need different investigations.

## Implementation and API compatibility

### Build dependencies and registration

The [add-in project](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/beamng.cad.csproj) targets **.NET Framework 4.7.2** and references **Xarial.XCad.SolidWorks 0.8.0**. Its [NuGet package](https://www.nuget.org/packages/Xarial.XCad.SolidWorks/0.8.0) supplies the SolidWorks interops, copied beside the add-in DLL. Record the resolved xCAD, toolkit and interop versions from the release build.

[MainSwAddIn.OnConnect](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/MainSwAddIn.cs), derived from xCAD's `SwAddInEx`, registers commands. The [MSI](https://github.com/mcneds/BeamNG.cad/blob/main/installer/Package.wxs) writes the COM class and common SolidWorks add-in registry entries. Neither checks the host against the tested-version matrix.

Keep xCAD and its interops as a reviewed dependency set. Build without COM registration for routine checks; follow the installation guide for registration. With multiple SolidWorks versions installed, verify the running executable and loaded add-in DLL path.

### APIs, major versions and service packs

Managed interops describe COM interfaces; API availability depends on the running SolidWorks version. The [xCAD target-version guide](https://xcad.xarial.com/target-versions/) covers newer interops with older hosts through per-API checks and fallbacks. For each changed native call, check official API Help **Availability** and **Remarks**, including service-pack minimums. Verify any older equivalent preserves the workflow; otherwise report the operation as unavailable.

Record the host's raw [`ISldWorks.RevisionNumber()`](https://help.solidworks.com/2022/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISldWorks~RevisionNumber.html) alongside its readable version. It identifies the major and service-pack revisions; prereleases have negative minor values. xCAD provides [host version information](https://github.com/xarial/xcad/blob/a6daf5c2ffd20855867e78a5ca2690bdff63a885/src/SolidWorks/SwVersion.cs) and `IsVersionNewerOrEqual` checks with service-pack thresholds. Verify any new guard against the exact dependency version and revision thresholds, including hosts newer than its known version names.

[Service packs can change reliability and compatibility](https://help.solidworks.com/2024/english/SolidWorks/install_guide/c_product_update_admin.htm). Review the target build's API Help and release notes, then repeat the native suite before extending coverage. Document defects against the affected workflow and host/build.

### Native references, materials and mates

The add-in uses `GetPersistReference3` and `GetObjectByPersistReference3` to restore CAD identities. [Reference bytes can change](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.interop.sldworks~SolidWorks.interop.sldworks.IModelDocExtension~GetPersistReference3.html) across rebuilds and releases while lookup remains valid. After save/reopen, verify the resolved entity, component instance, configuration and transform.

[Material capture](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/Preparation/SolidWorksMaterials.cs) reads body and inherited part assignments in the active configuration, plus mechanical properties from the material database. [Mate capture](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/Preparation/NativeMateScanner.cs) reads definitions, geometry, suppression/error state and ownership. Check exported properties and compiled constraints on each candidate host.

## Minimum verification suite

Use the **same release artifact** on the candidate host and a 2023 comparison host; record both exact service packs. Use a disposable Windows environment, isolated outputs and synthetic or explicitly shareable fixtures. Back up original CAD and projects. Test installation with the actual MSI, plus developer registration separately if advertised.

| Check | Minimum exercise | Evidence needed to pass |
| --- | --- | --- |
| Installation and activation | Clean install, enable/startup, host restart, task pane/commands, repair, upgrade, removal and optional handbook. Check the loaded DLL path. | Correct host/artifact; no stale developer registration. Removal preserves projects, settings, external tools and installed vehicles. |
| CAD capture | Saved assembly/configuration with nested/repeated instances, transformed/mirrored bodies, overlapping selection and supported solid/surface ownership. Export and refresh after an edit. | Body counts, owners, units, transforms and geometry match the fixture; unsupported inputs produce diagnostics. |
| Persistent references and companions | Save/reopen, host restart, configuration switch and companion reopen. Resolve bodies, instances and joint/hardpoint references; delete or suppress one as a negative case. | Correct entities and positions restored; invalid references reported without selecting another entity or reusing stale captures. |
| Materials and appearance | Body override, inherited part and configuration-specific material; surface thickness; invalid/missing mechanical properties; appearance capture. | Density, elastic/strength inputs, source and mass match the fixture. Missing/unsupported properties produce errors. Appearance stays separate from mechanical properties. |
| Mates and hardpoints | Point/axis and compound constraints, locks/limits, subassembly mate, save/reopen, unsupported or unsolved mates. | Geometry, owners and freedom/limits match the fixture and reviewed joint output; unsupported motion produces diagnostics. |
| Representative generation | From fresh capture, prepare/review/calibrate a frame, generate a component and supported complete vehicle, package and run BeamNG.drive archive-spawn verification. | Receipts identify inputs and output ZIP/manifest. Counts, owners, mass and coordinates meet declared tolerances; record discrepancies. Archive spawn checks functional compatibility, not physical qualification. |

Use the [application testing guide](/contributors/testing/) and [`tools/Test-Cad.ps1`](https://github.com/mcneds/BeamNG.cad/blob/main/tools/Test-Cad.ps1) for regression entry points. The script attaches to an active SolidWorks COM server: control the host session before running it, and complete the remaining suite. Offline tests and CI do not exercise these native workflows.

### Verification record and acceptance

Retain a record with:

- Date, reviewer, add-in tag/commit, MSI and loaded DLL hashes, resolved xCAD/interops and worker dependencies.
- Windows and SolidWorks major/service pack/build, raw revision, installation method, BeamNG/runtime/tool versions.
- Fixture IDs/hashes, configurations, expected values/tolerances, observations and sanitized evidence for each row.
- **Pass**, **fail** or **not run** per check; workarounds, exclusions, failure issues and scope.

Set tolerances before comparison. All applicable rows must pass to add general host coverage; label partial results with their narrower scope. Review source/dependency changes against the last native record and rerun affected checks. Extending coverage to a new major/service pack or changing the native dependency baseline requires the full suite. Publish sanitized summaries and digests; keep native projects, persistent references, private material databases and full logs outside the handbook.

## Release and versioning policy

Official releases use a new exact `vMAJOR.MINOR.PATCH` tag and matching three-part MSI product version. Versions must exceed `0.0.0` and fit [Windows Installer's limits](https://learn.microsoft.com/en-us/windows/win32/msi/productversion): 255 for major/minor and 65535 for patch. Pull requests, `main` and manual workflow runs produce development artifacts with run-based versions; they do not require a release tag or advance the latest release download. See the [installer build and publication guide](https://github.com/mcneds/BeamNG.cad/blob/main/installer/README.md) for naming, provenance and version ordering, and the [installation guide](/start/install/#update-change-features-or-uninstall) for switching channels.

Use the [release timing policy](https://github.com/mcneds/BeamNG.cad/blob/main/installer/README.md#when-to-publish-a-release) to decide when changes are ready for users, choose patch/minor scope and check the required evidence. Release numbers identify the add-in release; they do not encode the SolidWorks year or project schema. A defect report can narrow a claim immediately without waiting for a version bump.

Before pushing a release tag, commit `installer/release-notes/vMAJOR.MINOR.PATCH.md` using the [release notes template](https://github.com/mcneds/BeamNG.cad/blob/main/installer/release-notes-template.md). The tag workflow validates these notes, combines them with build identity and a generated change list, and automatically publishes after verifying the tested MSI and receipt uploads. Its release notes must state:

- **Host coverage:** tested major/service-pack/build pairs and native records, or the historical 2023 result with SP unknown; untested hosts and known failures with issue links. Explain any carried-forward record's regression review.
- **Dependencies:** Windows architecture, .NET, resolved xCAD/toolkit/interops, Python/numerical packages, Blender/CGAL and BeamNG requirements or tested versions. Link installation instructions; identify bundled and external tools.
- **Compatibility changes:** verified/dropped hosts, per-operation API/service-pack minimums, dependency upgrades, workarounds and limits.
- **Data contracts:** project/preparation/companion schema versions read/written, migrations, backup/downgrade limits and package/manifest/receipt changes. State when unchanged.
- **Artifact and evidence:** tag/commit, MSI SHA-256, test date and verification summary, including skipped native checks.

Update this matrix, README, installation/prerequisites, capabilities and release/download notes together when reviewed coverage changes. Document support withdrawal and migration in the first affected release; preserve older releases' test history.

## Host, CAD files and project schemas are separate

The add-in release version, SolidWorks host version and saved project schema are independent. Native CAD files also have opening/editing limits: SolidWorks documents [reduced functionality for future-version components opened in the previous release](https://help.solidworks.com/2026/english/SolidWorks/sldworks/c_previous_release_interoperability.htm).

The [project loader](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/Preparation/VehicleProject.cs) checks schema versions and handles migration/backups. Before upgrading, preserve the complete [CAD/project and build-receipt set](/reference/files/) and verify supported migration or downgrade paths, CAD reference resolution and generated package behaviour.
