---
title: "Development setup and source layout"
description: "Development setup and source layout — beamng.cad documentation."
sidebar:
  order: 1
---

The application is a Windows SolidWorks add-in with external Python workers. The documentation is an independent static website.

For contribution guidance, engineering evidence requirements, pull requests and optional AI-assisted workflows, read the [BeamNG.cad contributor guide](https://github.com/mcneds/BeamNG.cad/blob/main/CONTRIBUTING.md). The repository guide is the canonical source.

## Software license

Original BeamNG.cad software uses **GPL-3.0-or-later** with a scoped exception allowing integration with SOLIDWORKS and BeamNG.drive. Distributed modifications must comply with the GPL, including its source requirements. The exception applies only to original project software; external dependencies retain their own terms.

This grant covers software, including documentation-site code, but excludes documentation prose, the Mochi team's model and derived meshes, vehicle/calibration datasets, screenshots, renders and other non-software assets unless separately licensed. Generated geometry does not automatically become GPL; copied runtime software in a generated vehicle package retains its license and applicable host exception.

Read the [license scope in the repository](https://github.com/mcneds/BeamNG.cad#license), the [GNU GPL text](https://github.com/mcneds/BeamNG.cad/blob/main/LICENSE), the [host-linking exception](https://github.com/mcneds/BeamNG.cad/blob/main/LICENSE-EXCEPTION.txt), and the [third-party notices](https://github.com/mcneds/BeamNG.cad/blob/main/THIRD-PARTY-NOTICES.md) before redistributing software or assets.

## Application layout

| Area | Responsibility |
| --- | --- |
| `beamng.cad/MainSwAddIn.cs` | Native commands and add-in entry point |
| `beamng.cad/UI/` | WinForms workflow, selection, materials, joints and mod management |
| `beamng.cad/Preparation/` | Persistent CAD state, native mates, appearance and companion assembly handling |
| `beamng.cad/FramePipeline/` | Worker orchestration, geometry, templates, packaging and numerical models |
| `dependencies/cad-calibration/` | Integrated Test Harness and Vehicle Wizard sources |
| `tests/`, `tools/` | Regression tests, native fixtures, diagnostics and maintenance helpers |
| `website/` | Maintained handbook, selected public assets and website tooling |

The add-in targets .NET Framework 4.7.2, C# 8 and xCAD 0.8.0. Follow [installation](/start/install/) for build and registration. Refresh registration only when appropriate, and restart the native host after replacing managed assemblies.

## First portable check

You can check a public checkout on Windows, Linux or macOS with Python 3.11+ using the repository map and saved joint fixtures. Start at the project root and create an environment with `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in bash/zsh. If you do not activate it, replace `python` below with `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on Linux/macOS.

Install the dependencies for these focused checks, then run:

```sh
python -m pip install -r tools/requirements-project-map.txt "numpy>=1.26" "scipy>=1.15"
python tools/check-project-map.py
python tools/generate-project-map.py --check
python -m unittest discover -s tests -p test_project_map.py
python -m unittest discover -s tests -p test_joint_authoring.py
```

The map checks confirm path registration and the generated reference without rewriting it. The joint tests exercise constraint classification, ownership, saved review state and attachment-release boundaries. They replay the published spherical, revolute and prismatic [joint snapshots](https://github.com/mcneds/BeamNG.cad/tree/main/tests/fixtures/native-joints) and report `OK` when the selected tests pass. No SolidWorks, BeamNG, Blender, CGAL or private vehicle model is needed for these checks.

To follow a concrete implementation, use the [architecture map](https://github.com/mcneds/BeamNG.cad/blob/main/ARCHITECTURE.md) to find joint review. [`JointReview.cs`](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/FramePipeline/JointReview.cs) captures native mates and invokes the worker's `joint-scan` action; its offline classification lives in [`joint_authoring.py`](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/FramePipeline/joint_authoring.py). Compare that implementation with [`test_joint_authoring.py`](https://github.com/mcneds/BeamNG.cad/blob/main/tests/test_joint_authoring.py), make a focused change and rerun the matching tests. These results verify software behaviour on saved inputs. Fresh CAD capture and vehicle behaviour still require the appropriate [native checks](/contributors/testing/).

For handbook work, follow [website setup and checks](/contributors/documentation/#local-setup). Run `npm run docs:check` before editing to establish the checkout's existing source-review state. It can report stale implementation hashes even on an unchanged checkout; report that baseline separately from failures introduced by your change. Follow the [documentation review procedure](/contributors/documentation/#changing-implementation-details) rather than refreshing hashes merely to make the check pass.

## Python environment

Use Python 3.11+ for the harness and numerical workers. From the project root:

```powershell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -e 'dependencies/cad-calibration/Test Harness' -e 'dependencies/cad-calibration/Vehicle Wizard'
& .\.venv\Scripts\python.exe beamng.cad/FramePipeline/calibration_worker.py doctor
```

CGAL bindings and Blender are separate preparation requirements; configure their paths in Settings. Do not assume that installing the numerical harness supplies either.

## Boundaries to preserve

Native references and assembly-space capture belong to the CAD thread. Python workers consume saved snapshots. Ownership must be explicit, and independent moving parts need independent physical owners.

Preserve sealed calibration and package provenance. Changes to physical inputs need fresh generations; appearance revisions must leave the full physical snapshot unchanged.

Use [Testing](/contributors/testing/) to choose checks that match the changed subsystem. Updating website prose alone does not require launching SolidWorks or the game.
