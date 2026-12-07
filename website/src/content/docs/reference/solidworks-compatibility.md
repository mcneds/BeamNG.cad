---
title: "SolidWorks compatibility and release policy"
description: "Tested and untested SolidWorks versions, native verification requirements, and add-in release compatibility notes."
sidebar:
  order: 6
---

**SolidWorks 2023 is the only tested major version.** Other major versions are untested and may encounter instability, API incompatibilities or unsupported behaviour. An untested version may work, but there is no recorded acceptance basis for recommending it as a tested host.

## Current compatibility matrix

This initial boundary comes from the maintainer's [compatibility report in issue #61](https://github.com/mcneds/BeamNG.cad/issues/61). That report does not identify an exact service pack, host build, add-in artifact or complete test record. It establishes the tested major, without retrospectively claiming that every check below passed on a particular release.

| SolidWorks host | Status | Evidence and limits |
| --- | --- | --- |
| 2023, 64-bit Windows | **Tested major** | The only major reported as tested. Exact service pack/build and release-specific coverage are not recorded in the initial report. No claim covers every 2023 service pack. |
| 2022 and earlier | **Untested** | No compatibility verification is recorded. API availability and native behaviour need review for each candidate major/service-pack pair. |
| 2024 and later | **Untested** | A newer host, a matching interop assembly or successful activation does not establish capture and generation compatibility. |

**Known-incompatible:** no specific major/service-pack pair is currently documented as known-incompatible. Add one only with a reproducible failure, affected add-in version, scope and linked issue. Do not turn an absence of testing into a failure claim. Preview/beta hosts are untested unless a separately identified build has its own evidence; a preview result does not qualify the final release.

The project selects versions according to available users, maintainers and test environments. There is no commitment to support every SolidWorks release. An additional tested version requires the verification record below and a reviewed documentation change. Historical results remain attached to the versions actually tested.

## Choose and report a release

Use the [installation guide](/start/install/) and read the selected [GitHub Release](https://github.com/mcneds/BeamNG.cad/releases), including its host, dependency and migration notes. The latest download follows the published release selected as latest; development Actions artifacts may contain newer commits. Neither channel expands host coverage by itself. If a build has no more specific evidence, retain the matrix's 2023-only, service-pack-unspecified boundary.

For a compatibility report, give the add-in channel, tag or commit, installer filename and SHA-256, Windows version, exact SolidWorks major/service pack/build from **Help > About**, and the smallest reproducible workflow. New installers include `build-info.json` beside the installed DLL; the distribution copy adds the MSI digest, and CI builds also identify the run. Identify whether the failure occurs during registration, activation, capture, reopen, material/mate review or generation. Include the exception and native error codes after removing private paths and CAD references. A loading failure and an incorrect capture need different investigations.

## Implementation and API compatibility

### Build dependencies and registration

The current [add-in project](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/beamng.cad.csproj) targets **.NET Framework 4.7.2**, references **Xarial.XCad.SolidWorks 0.8.0**, and copies package assemblies beside the DLL. The [0.8.0 NuGet package](https://www.nuget.org/packages/Xarial.XCad.SolidWorks/0.8.0) supplies the SolidWorks interop assemblies; this project does not independently select a host-year interop reference. Record the resolved xCAD, toolkit and interop assembly versions from each release build rather than guessing them from the installed host.

The entry point is [MainSwAddIn.OnConnect](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/MainSwAddIn.cs), derived from xCAD's `SwAddInEx`. It registers commands without a BeamNG.cad tested-host check. The [MSI](https://github.com/mcneds/BeamNG.cad/blob/main/installer/Package.wxs) writes the COM class and common SolidWorks add-in registry entries; it does not select or validate a tested major version. Successful registration and activation are only the first verification step.

Keep xCAD and its interops as a reviewed dependency set. Copying another installation's interop DLLs into a release is not a compatibility fix. Build without COM registration for routine checks, and follow the installation guide for intentional registration. With several SolidWorks majors installed, verify the executable actually hosting the add-in and the effective DLL path; a registered COM class alone does not identify the host under test.

### APIs, major versions and service packs

Managed interop assemblies describe COM interfaces; they do not add a missing API to an older SolidWorks executable. The [xCAD author's target-version guide](https://xcad.xarial.com/target-versions/) explains using newer interops with older hosts through per-API version checks and appropriate fallbacks. For each changed native call, consult the official API Help **Availability** and **Remarks**, including its service-pack floor. Use a documented older equivalent only when it preserves the workflow's contract and is verified; otherwise report that the operation is unavailable on that host. Compilation against a newer interop is not an API-availability audit of this add-in.

Record the running host's raw [`ISldWorks.RevisionNumber()`](https://help.solidworks.com/2022/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISldWorks~RevisionNumber.html). Its components identify the major revision and service-pack revisions; prereleases have negative minor values. xCAD exposes [host version information](https://github.com/xarial/xcad/blob/a6daf5c2ffd20855867e78a5ca2690bdff63a885/src/SolidWorks/SwVersion.cs) and `IsVersionNewerOrEqual` checks, including service-pack thresholds. Those facilities are available for future guards, but BeamNG.cad currently has no host support check using them. Verify any guard against the exact dependency version, including older/newer service packs and revision thresholds. Preserve the raw native revision alongside the human-readable version, especially for hosts newer than the dependency's known version names.

[Service-pack updates can change reliability and compatibility](https://help.solidworks.com/2024/english/SolidWorks/install_guide/c_product_update_admin.htm). Therefore a result on one service pack does not silently validate every other service pack of that major. Review the target build's API Help and release notes, record the exact revision, and repeat the native suite before extending a tested claim. A newly discovered defect should narrow the published claim to the affected workflow and host/build while its fix is investigated.

### Native references, materials and mates

The implementation calls `GetPersistReference3` and `GetObjectByPersistReference3` to restore saved CAD identities. Official [persistent-reference documentation](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.interop.sldworks~SolidWorks.interop.sldworks.IModelDocExtension~GetPersistReference3.html) says reference bytes can change across rebuilds and releases even while lookup remains valid. Verify the resolved entity, component instance, configuration and transform after save/reopen; byte-for-byte reference equality alone is not a sufficient compatibility test.

[Material capture](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/Preparation/SolidWorksMaterials.cs) resolves body and inherited part assignments in the active configuration and reads mechanical properties from the material database. [Native mate capture](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/Preparation/NativeMateScanner.cs) reads mate feature definitions, geometry, suppression/error state and ownership. Exercise both on the candidate host. Merely seeing a material name or a solved native assembly does not establish that the exported properties or compiled constraints are correct.

## Minimum verification suite

Run the suite against the **same release artifact** on the candidate host and a recorded 2023 comparison host. First record that comparison host's exact service pack; do not infer it from the historical major-only statement. Use an owned disposable Windows environment, isolated fixture/output folders and synthetic or explicitly shareable CAD fixtures. Preserve original CAD and saved projects. Install/registration tests need the actual MSI; developer registration is a separate route when the release advertises it.

| Check | Minimum exercise | Evidence needed to pass |
| --- | --- | --- |
| Installation and activation | Clean install, enable/startup, restart SolidWorks, task pane and commands, repair, upgrade and removal. Exercise the optional handbook if distributed; verify the loaded DLL path. | Installer/activation results identify the actual host and artifact. Saved projects, settings, external tools and installed vehicles survive removal. No stale developer registration masks the MSI. |
| CAD capture | A saved assembly/configuration with nested and repeated instances, transformed/mirrored bodies, overlapping selection and solid/surface ownership where supported. Export through the add-in and refresh after an edit. | Expected body counts, instance ownership, units, transforms and exported geometry agree with the fixture; unsupported inputs produce the documented diagnostic. |
| Persistent references and companions | Save, close and reopen documents; restart the host; switch configurations; reopen an owned companion. Resolve selected bodies, instances and joint/hardpoint references. Delete or suppress an owned fixture reference as a negative case. | Correct entities and positions are restored. Invalid references are reported and do not silently select another entity or reuse stale capture data. |
| Materials and appearance | Body override and inherited part material, configuration-specific assignment, a surface with explicit thickness, missing/invalid mechanical properties, and a representative appearance capture. | Density, elastic/strength inputs, material source and mass agree with the fixture. Missing or unsupported inputs remain explicit errors; appearance is not substituted for mechanical properties. |
| Mates and hardpoints | Supported point/axis and compound constraints, lock/limit state, a subassembly mate, save/reopen, and an unsupported or unsolved mate. | Captured geometry, ownership and intended freedom/limits agree with the fixture and reviewed joint output. Unsupported motion remains an importer diagnostic. |
| Representative generation | Prepare, review and calibrate a frame; generate a component and a supported complete vehicle from the candidate host's fresh capture. Package and run archive-spawn verification using the configured BeamNG.drive runtime. | Build receipts identify the fresh CAD/material inputs and output ZIP/manifest. Compare fixture counts, ownership, mass and coordinates against declared tolerances; report every discrepancy. An archive-spawn pass is functional compatibility evidence, not vehicle qualification. |

The [application testing guide](/contributors/testing/) and [`tools/Test-Cad.ps1`](https://github.com/mcneds/BeamNG.cad/blob/main/tools/Test-Cad.ps1) provide existing regression entry points. The CAD smoke script attaches to an active SolidWorks COM server, so identify and control the host session before running it. It covers part of the capture/reference work; it does not replace the rest of this suite. Offline/unit tests, installer CI and handbook builds do not run the native host workflows.

### Verification record and acceptance

Retain a record with:

- Date, reviewer, add-in tag/commit, MSI and loaded DLL hashes, and the resolved xCAD/interops and worker dependency versions.
- Windows and SolidWorks major/service pack/build, raw native revision, installation method, and BeamNG/runtime/tool versions used by the generation check.
- Fixture identities and hashes, configurations, expected values/tolerances, observed results and sanitized evidence references for every row above.
- A separate **pass**, **fail** or **not run** for each check; any workaround, excluded workflow, failure issue and the decision's scope.

Declare the tolerances before comparing results. All applicable rows must pass for a new general tested-host claim. A missing runtime or unrun workflow remains **not run**, with any narrower result labelled explicitly. Review a release's source/dependency changes against the last native record and rerun affected checks; a new major, service-pack claim or native dependency baseline requires the full suite. Do not extend coverage because a build, one smoke check or an unrelated vehicle recording passed. Publish only a concise sanitized summary and evidence digests; keep native project files, persistent references, private material databases and full logs outside the handbook.

## Release and versioning policy

Official releases use a new exact `vMAJOR.MINOR.PATCH` tag and matching three-part MSI product version. Versions must exceed `0.0.0` and fit [Windows Installer's limits](https://learn.microsoft.com/en-us/windows/win32/msi/productversion): 255 for major/minor and 65535 for patch. Pull requests, `main` and manual workflow runs produce development artifacts with run-based versions; they do not require a release tag or advance the latest release download. See the [installer build and publication guide](https://github.com/mcneds/BeamNG.cad/blob/main/installer/README.md) for naming, provenance and version ordering, and the [installation guide](/start/install/#update-change-features-or-uninstall) for switching channels.

Use the [release timing policy](https://github.com/mcneds/BeamNG.cad/blob/main/installer/README.md#when-to-publish-a-release) to decide when changes are ready for users, choose patch/minor scope and check the required evidence. Release numbers identify the add-in release; they do not encode the SolidWorks year or project schema. A defect report can narrow a claim immediately without waiting for a version bump.

Before pushing a release tag, commit `installer/release-notes/vMAJOR.MINOR.PATCH.md` using the [release notes template](https://github.com/mcneds/BeamNG.cad/blob/main/installer/release-notes-template.md). The tag workflow validates these notes, combines them with build identity and a generated change list, and automatically publishes after verifying the tested MSI and receipt uploads. Its release notes must state:

- **Host coverage:** tested major/service-pack/build pairs with their native records; the 2023 major-only historical boundary where applicable; untested hosts and known-incompatible combinations with linked issues. State when a record is carried forward and what regression review supports it.
- **Dependencies:** Windows architecture and .NET requirement, resolved xCAD/toolkit and SolidWorks interop versions, and the Python, numerical packages, Blender/CGAL and BeamNG runtime requirements or tested versions. Link the installation instructions and distinguish bundled components from separately installed tools.
- **Compatibility changes:** newly verified or dropped hosts, API/service-pack minimums for affected operations, dependency upgrades, workarounds and remaining limitations. A new dependency version does not automatically add a host to the matrix.
- **Data contracts:** project/preparation/companion schema versions read and written, migrations and backup/downgrade limits, plus generated package/manifest/receipt changes. State explicitly when these contracts are unchanged.
- **Artifact and evidence:** tag/commit, MSI SHA-256, test date and verification summary, including skipped native checks. Automated change lists and successful packaging jobs do not supply this information by themselves.

Update this matrix, the README, installation/prerequisites, capabilities and release/download notes together when reviewed evidence changes a tested-version claim. Record a deliberate support withdrawal and its migration path in the first affected release. Do not rewrite an older release's test history to match a newer build.

## Host, CAD files and project schemas are separate

Host support asks whether the add-in works inside a particular SolidWorks executable. Native CAD file compatibility asks whether that executable can open and edit the assembly and its parts. For example, SolidWorks documents [reduced functionality for future-version components opened in the previous release](https://help.solidworks.com/2026/english/SolidWorks/sldworks/c_previous_release_interoperability.htm). Being able to open a file does not establish that the add-in can capture or author everything it needs.

BeamNG.cad's JSON schemas and generated package contracts are a third boundary. The [project loader](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/Preparation/VehicleProject.cs) checks saved project versions and has migration/backup behaviour independently of the host. A tested host does not make an older add-in able to read a newer project; successful JSON migration does not validate CAD reference resolution or a generated package's runtime behaviour. Keep the complete [CAD/project and build-receipt set](/reference/files/) before an upgrade, and verify any migration or downgrade path that a release claims to support.
