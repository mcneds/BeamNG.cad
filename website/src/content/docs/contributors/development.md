---
title: "Development setup and source layout"
description: "Development setup and source layout — beamng.cad documentation."
sidebar:
  order: 1
---

The application is a Windows SolidWorks add-in with external Python workers. The documentation is an independent static website.

For contribution guidance, engineering evidence requirements, pull requests and optional AI-assisted workflows, read the [BeamNG.cad contributor guide](https://github.com/mcneds/BeamNG.cad/blob/main/CONTRIBUTING.md).

## Software license

Original BeamNG.cad software uses **GPL-3.0-or-later** with a scoped exception allowing integration with SOLIDWORKS and BeamNG.drive. Distributed modifications must comply with the GPL, including its source requirements. The exception applies only to original project software; external dependencies retain their own terms.

This grant covers software, including documentation-site code, but excludes documentation prose, the Mochi team's model and derived meshes, vehicle/calibration datasets, screenshots, renders and other non-software assets unless separately licensed. Generated geometry does not automatically become GPL; copied runtime software in a generated vehicle package retains its license and applicable host exception.

Read the [license scope in the repository](https://github.com/mcneds/BeamNG.cad#license), the [GNU GPL text](https://github.com/mcneds/BeamNG.cad/blob/main/LICENSE), the [host-linking exception](https://github.com/mcneds/BeamNG.cad/blob/main/LICENSE-EXCEPTION.txt), and the [third-party notices](https://github.com/mcneds/BeamNG.cad/blob/main/THIRD-PARTY-NOTICES.md) before redistributing software or assets.

## Find the source owner

Use the [architecture map](https://github.com/mcneds/BeamNG.cad/blob/main/ARCHITECTURE.md) to trace a workflow across the add-in, workers and numerical models. The [project map](https://github.com/mcneds/BeamNG.cad/blob/main/PROJECT_MAP.md) lists path roles for packaging and verification. Open the [automation reference](/reference/automation-api/) for the operation's supported inputs, runtime and results.

Follow the [contributor build steps](https://github.com/mcneds/BeamNG.cad/blob/main/CONTRIBUTING.md#windows-add-in) for a Windows build with registration disabled. Use [installation](/start/install/) when intentionally registering the add-in for a native check.

## First portable check

To try the shared controls on Windows, [open a vehicle in the offline workspace](/contributors/vehicle-workspace/). The example includes a prepared Roadster and a shorter CSV for reviewing mirrored points.

You can check a public checkout on Windows, Linux or macOS with Python 3.11+ using the repository map and saved joint fixtures. Start at the project root and create an environment with `python -m venv .venv`. Use `python3 -m venv .venv` if that is how your installation names the executable. Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in bash/zsh. To run without activation, replace `python` below with `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on Linux/macOS.

Install the dependencies for these focused checks, then run:

```sh
python -m pip install -r tools/requirements-project-map.txt "numpy>=1.26" "scipy>=1.15"
python tools/check-project-map.py
python tools/generate-project-map.py --check
python -m unittest discover -s tests -p test_project_map.py
python -m unittest discover -s tests -p test_joint_authoring.py
```

The map checks confirm path registration and the generated reference without rewriting it. The joint tests exercise constraint classification, ownership, saved review state and attachment-release boundaries. They replay the published spherical, revolute and prismatic [joint snapshots](https://github.com/mcneds/BeamNG.cad/tree/main/tests/fixtures/native-joints) and report `OK` when the selected tests pass. No SolidWorks, BeamNG, Blender, CGAL or private vehicle model is needed for these checks.

Find the joint review row in the architecture map. [`JointReview.cs`](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/FramePipeline/JointReview.cs) captures native mates and invokes `joint-scan`. [`joint_authoring.py`](https://github.com/mcneds/BeamNG.cad/blob/main/beamng.cad/FramePipeline/joint_authoring.py) classifies the saved constraints. In [`test_joint_authoring.py`](https://github.com/mcneds/BeamNG.cad/blob/main/tests/test_joint_authoring.py), trace how the public revolute fixture constrains motion. For a classification change, add a focused reproduction, observe its baseline result and rerun the suite after the fix. Use the [review checklist](https://github.com/mcneds/BeamNG.cad/blob/main/CONTRIBUTING.md#pull-requests-and-review) to report the commands and fixture limits. A fresh CAD capture or vehicle behaviour claim needs its own [native check](/contributors/testing/).

For handbook work, follow [website setup and checks](/contributors/documentation/#local-setup). Run `npm run docs:check` before editing and report pre-existing stale hashes separately from failures introduced by your change. Follow the [documentation review procedure](/contributors/documentation/#changing-implementation-details); do not refresh hashes merely to make the check pass.

## Python environment

Use Python 3.11+ for the harness and numerical workers. From the project root, use the environment from the portable check or create it if needed. On Windows, with that version of Python on your path:

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -e 'dependencies/cad-calibration/Test Harness' -e 'dependencies/cad-calibration/Vehicle Wizard'
& .\.venv\Scripts\python.exe beamng.cad/FramePipeline/calibration_worker.py doctor
```

CGAL bindings and Blender are separate preparation requirements; configure their paths in Settings. Do not assume that installing the numerical harness supplies either.

## Boundaries to preserve

Native references and assembly-space capture belong to the CAD thread. Python workers consume saved snapshots. Ownership must be explicit, and independent moving parts need independent physical owners.

Preserve sealed calibration and package provenance. Changes to physical inputs need fresh generations; appearance revisions must leave the full physical snapshot unchanged.

Use [Testing](/contributors/testing/) to choose checks that match the changed subsystem. Updating website prose alone does not require launching SolidWorks or the game.
