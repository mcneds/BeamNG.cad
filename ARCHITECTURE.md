# Where to change BeamNG.cad

[![SolidWorks-to-BeamNG vehicle flow and a file-count treemap of the five main project directories](assets/architecture/project-map.svg)](assets/architecture/project-map.svg)

The [add-in project](beamng.cad/beamng.cad.csproj) defines what ships beside the SolidWorks DLL. Follow the caller for the action you are changing. A script that reproduces an experiment can establish evidence for a change, but the normal add-in action must also reach the verified behavior.

Use the [project map](PROJECT_MAP.md) for path roles and the table below for workflow entry points. Edit [project-map.json](project-map.json) to change a path's registration.

## Architectural philosophy

BeamNG.cad is designed to minimize the amount of implicit project-specific knowledge required to make correct contributions. Wherever practical, implementation requirements are expressed through typed objects, explicit construction contracts, standardized registration mechanisms and defined ownership boundaries, rather than relying on contributors to discover conventions through documentation or retrospective test failures.

See the [contributor guide](CONTRIBUTING.md#development-philosophy) for the project's development rationale and conventional or optional AI-assisted workflows.

| Task | Start here | Follow the boundary |
| --- | --- | --- |
| Change CI scope or contribution review | [Trusted verification scope](tools/campaigns/verification_scope.py) and [PR policy](tools/campaigns/github_pr.py) | Path profiles live in the [canonical project map](project-map.json). Classify from the base revision, combine mixed requirements and keep privileged reporting on trusted main. |
| Package the Windows add-in and optional offline handbook | [Installer build](installer/Build-Installer.ps1) and [WiX package](installer/Package.wxs) | The [handbook launcher](installer/handbook/main.go) embeds the production website. [Tool discovery](beamng.cad/UI/ToolDiscovery.cs) runs in the user's Settings panel. |
| Publish or verify a portable capture inventory | [Python capture CLI](beamng.cad/FramePipeline/capture_manifest.py) and [add-in reader](beamng.cad/Preparation/CaptureManifest.cs) | Both readers use the [capture contract fixture](tests/fixtures/capture-v1/capture.json). The [API campaign](tools/api_campaign/README.md) tracks complete vehicle inputs, native capture, variants and runtime identity. |
| Capture, build and record a vehicle via the automation APIs | [Native STA publisher](beamng.cad/Preparation/SolidWorksCaptureApi.cs), [vehicle capture and build](beamng.cad/FramePipeline/vehicle_capture.py), [runtime recording](beamng.cad/FramePipeline/runtime_record.py) | The normal native Build page and automation publisher share CAD intake. The offline worker binds pinned artifacts and compiles ratio overrides. The [vehicle controller](beamng.cad/FramePipeline/runtime/cadApiRevision.lua) observes the spawned instance. Check the [milestones](tools/api_campaign/checkpoint.json) for live coverage. |
| Change saved CAD inputs or project state | [Preparation contracts](beamng.cad/Preparation/) and [saved vehicle project](beamng.cad/Preparation/VehicleProject.cs) | Trace the field through its owning [native UI workflow](beamng.cad/UI/) and into the worker arguments. |
| Change frame preparation or calibrated generation | [Frame workflow](beamng.cad/UI/FrameWorkflow.cs) | Follow the relevant action to [preparation](beamng.cad/FramePipeline/prepare_frame.py) or the [calibration worker](beamng.cad/FramePipeline/calibration_worker.py). Geometry routines live in [generation](beamng.cad/FramePipeline/generation/). |
| Change component, joint or whole-vehicle assembly | [Component workflow](beamng.cad/UI/ComponentWorkflow.cs) or [joint review](beamng.cad/FramePipeline/JointReview.cs) | The [component worker](beamng.cad/FramePipeline/component_worker.py) dispatches whole-vehicle builds to the [vehicle builder](beamng.cad/FramePipeline/full_vehicle_worker.py). Follow the selected operation to its owner. |
| Validate, customize or install a completed package | [Package actions](beamng.cad/FramePipeline/ModPackage.cs) | Inspect the invoked operation in [build_static_frame.py](beamng.cad/FramePipeline/build_static_frame.py). |
| Change shared calibration or wizard behavior | [Vendored calibration source](dependencies/cad-calibration/) | Selected source and resources from the Test Harness and Vehicle Wizard ship in the add-in bundle. Check the project copy rules and the [parity procedure](.agents/skills/generator-addin-parity/SKILL.md). |
| Reproduce a regression or verify a campaign gate | [Test suite](tests/), [application testing guide](website/src/content/docs/contributors/testing.md), [Mochi procedure](tools/mochi_campaign/README.md) | Reusable development checks belong in [tools](tools/). For a specific campaign run, start from its checkpoint and linked evidence. |
| Change the published handbook or its evidence | [Website guide](website/README.md) and [maintenance procedure](website/src/content/docs/contributors/documentation.md) | Maintain reviewed extracts and selected assets under `website/`. |
| Change the private Mochi progress dashboard | [Dashboard and workstation publisher](tools/mochi_campaign/dashboard/README.md) | The publisher reads campaign evidence independently. The Worker serves the latest report to the configured Discord owner. |
| Change native run artifact retention | [Session lifecycle](dependencies/cad-calibration/Test%20Harness/frame_harness/session.py) and [profile artifacts](dependencies/cad-calibration/Test%20Harness/frame_harness/profile_artifacts.py) | The session owns temporary profile meshes and staged frozen packages. The [scorer's retention policy](dependencies/cad-calibration/Test%20Harness/frame_harness/retention.py) owns recording evidence. |

## Campaign operations

For campaign ownership, branch routing, merge review or resume cost, use the [campaign operations and manifest guide](tools/campaigns/README.md). Domain procedures and checkpoint references live in each area's manifest.

To resume from a clean checkout, run `python tools/campaigns/campaign.py resume AREA`. It verifies the checkpoint's selected score against its recorded digest.

## Placement of experimental work

To find a reusable Python or PowerShell check by scenario, use the [find-tool skill](.agents/skills/find-tool/SKILL.md) or run `python tools/find-tool.py "steering load"`. Describe a new tool’s use case in its Python module docstring or PowerShell `.SYNOPSIS`.

When the source of a past finding is unknown, use `python tools/find-evidence.py --read "question"` to retrieve a cited report summary. Use `--limit 3 --details` for alternative matches, the original context and supporting paths. Known scores and active checkpoints have direct commands in the [campaign procedure](tools/mochi_campaign/README.md).

The [campaign placement check](tools/mochi_campaign/archive_placement.py) flags new scripts and raw logs under the historical evidence archive. The [campaign procedure](tools/mochi_campaign/README.md) lists the maintained commands for promoted tools.

Put single-use scripts, profiles, logs and intermediate packages in the run directory created by the [development storage launcher](tools/Enter-DevelopmentStorage.ps1). Existing `artifacts/` and `docs/` archives hold local evidence. Application `bin/` directories contain generated bundles. If a probe becomes a repeatable verification procedure, keep its reusable code under `tools/` and its run data under the development root. Integrate verified generator behavior into the shipped source and check add-in parity.
