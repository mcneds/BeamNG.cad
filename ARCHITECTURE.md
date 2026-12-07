# Where to change BeamNG.cad

[![SolidWorks-to-BeamNG vehicle flow and a file-count treemap of the five main project directories](assets/architecture/project-map.svg)](assets/architecture/project-map.svg)

The [add-in project](beamng.cad/beamng.cad.csproj) defines what ships beside the SolidWorks DLL. Follow the caller for the action you are changing. A script that reproduces an experiment can establish evidence for a change, but the normal add-in action must also reach the verified behavior.

The generated [project map](PROJECT_MAP.md) lists path roles and responsibilities. Its canonical source is [project-map.json](project-map.json); the architecture table below explains workflow ownership and entry points.

## Architectural philosophy

BeamNG.cad is designed to minimize the amount of implicit project-specific knowledge required to make correct contributions. Wherever practical, implementation requirements are expressed through typed objects, explicit construction contracts, standardized registration mechanisms and defined ownership boundaries, rather than relying on contributors to discover conventions through documentation or retrospective test failures.

These architectural decisions support long-term maintainability by both human and AI-assisted contributors. They are particularly important in student engineering environments where contributor turnover is frequent and continuity of technical knowledge cannot be assumed. The engineering campaign infrastructure complements conventional development workflows by preserving investigation context and verification evidence, but its use is not a requirement for contributing.

| Task | Start here | Follow the boundary |
| --- | --- | --- |
| Change CI scope or contribution review | [Trusted verification scope](tools/campaigns/verification_scope.py) and [PR policy](tools/campaigns/github_pr.py) | Path profiles live in the [canonical project map](project-map.json). Classify from the base revision, combine mixed requirements and keep privileged reporting on trusted main. |
| Package the Windows add-in and optional offline handbook | [Installer build](installer/Build-Installer.ps1) and [WiX package](installer/Package.wxs) | The [handbook launcher](installer/handbook/main.go) embeds the production website. [Tool discovery](beamng.cad/UI/ToolDiscovery.cs) runs in the user's Settings panel. |
| Change saved CAD inputs or project state | [Preparation contracts](beamng.cad/Preparation/) and [saved vehicle project](beamng.cad/Preparation/VehicleProject.cs) | Trace the field through its owning [native UI workflow](beamng.cad/UI/) and into the worker arguments. |
| Change frame preparation or calibrated generation | [Frame workflow](beamng.cad/UI/FrameWorkflow.cs) | Follow the relevant action to [preparation](beamng.cad/FramePipeline/prepare_frame.py) or the [calibration worker](beamng.cad/FramePipeline/calibration_worker.py). The shared [calibration evidence reader](dependencies/cad-calibration/Test%20Harness/frame_harness/generation.py) binds reports to their artifacts before verification or packaging; [report-binding tests](tests/test_calibration_report_binding.py) cover refusal and historical studies. Geometry routines live in [generation](beamng.cad/FramePipeline/generation/). |
| Change component, joint or whole-vehicle assembly | [Component workflow](beamng.cad/UI/ComponentWorkflow.cs) or [joint review](beamng.cad/FramePipeline/JointReview.cs) | The [component worker](beamng.cad/FramePipeline/component_worker.py) dispatches whole-vehicle builds to the [vehicle builder](beamng.cad/FramePipeline/full_vehicle_worker.py). Follow the selected operation to its owner. |
| Validate, customize or install a completed package | [Package actions](beamng.cad/FramePipeline/ModPackage.cs) | Inspect the invoked operation in [build_static_frame.py](beamng.cad/FramePipeline/build_static_frame.py). |
| Change shared calibration or wizard behavior | [Vendored calibration source](dependencies/cad-calibration/) | Selected source and resources from the Test Harness and Vehicle Wizard ship in the add-in bundle. Check the project copy rules and the [parity procedure](.agents/skills/generator-addin-parity/SKILL.md). |
| Reproduce a regression or verify a campaign gate | [Test suite](tests/), [application testing guide](website/src/content/docs/contributors/testing.md), [Mochi procedure](tools/mochi_campaign/README.md) | Reusable development checks belong in [tools](tools/). For a specific campaign run, start from its checkpoint and linked evidence. |
| Change the published handbook or its evidence | [Website guide](website/README.md) and [maintenance procedure](website/src/content/docs/contributors/documentation.md) | Maintain reviewed extracts and selected assets under `website/`. |
| Change the private Mochi progress dashboard | [Dashboard and workstation publisher](tools/mochi_campaign/dashboard/README.md) | The publisher reads campaign evidence independently. The Worker serves the latest report to the configured Discord owner. |

For human-facing contribution guidance, including conventional development and optional AI-assisted workflows, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Campaign operations

For campaign ownership, branch routing, merge review or resume cost, use the [campaign operations and manifest guide](tools/campaigns/README.md). Domain procedures and checkpoint references live in each area's manifest.

To resume from a clean checkout, run `python tools/campaigns/campaign.py resume AREA`. The checkpoint owns the choice of score and measurements. The resume command verifies that score against the checkpoint's digest.

## Placement of experimental work

To find a reusable Python or PowerShell check by scenario, use the [find-tool skill](.agents/skills/find-tool/SKILL.md) or run `python tools/find-tool.py "steering load"`. Describe a new tool’s use case in its Python module docstring or PowerShell `.SYNOPSIS`.

When the source of a past finding is unknown, use `python tools/find-evidence.py --read "question"` to retrieve a cited report summary. Use `--limit 3 --details` for alternative matches, the original context and supporting paths. Known scores and active checkpoints have direct commands in the [campaign procedure](tools/mochi_campaign/README.md).

The [campaign placement check](tools/mochi_campaign/archive_placement.py) flags new scripts and raw logs under the historical evidence archive. The [campaign procedure](tools/mochi_campaign/README.md) lists the maintained commands for promoted tools.

Put single-use scripts, profiles, logs and intermediate packages in the run directory created by the [development storage launcher](tools/Enter-DevelopmentStorage.ps1). Existing `artifacts/` and `docs/` archives hold local evidence. Application `bin/` directories contain generated bundles. If a probe becomes a repeatable verification procedure, keep its reusable code under `tools/` and its run data under the development root. Integrate verified generator behavior into the shipped source and check add-in parity.
