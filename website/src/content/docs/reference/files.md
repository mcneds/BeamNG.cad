---
title: "Project files and build receipts"
description: "Find the editable CAD inputs, the calibrated frame and the receipts for a specific package revision."
sidebar:
  order: 2
---

## Back up the editable project

Keep the SolidWorks assembly, its referenced parts and the configuration used for the export. Save the preparation and vehicle project files with the export directories and other files they reference. A project JSON file stores references that need their targets when you reopen the project.

If another client changes the seat camera or limit straps, reopen the project before saving an older draft.

| File | What it preserves |
| --- | --- |
| `<project filename>.companion.json` | Points to the companion's current working-folder receipt. |
| `working-assembly.json` | Records the source assembly and project and the current companion assembly and project. The Project page shows these paths. |
| `<assembly>.truemesh-prep.json` | Frame selections and preparation settings for the assembly configuration. |
| `*.beamng-project.json` | Vehicle ownership, CAD references, joint definitions, mounts and physical parameters. Keep a separately imported template if you intend to edit or import it again. |
| `<project filename>.profile.json` | The saved display name, configuration, brand and preview-image reference. Opening an older project with no profile uses built-in defaults without creating this file. |
| `<project filename>.inventory.json` | Role, ownership and material inventory from the last refresh. The suffix follows the complete project filename. |
| `geometry.json` and `material-snapshot.json` | Exported body identities and transforms, and the captured mechanical properties and their source. Keep them with the geometry files they describe. |

Per-assembly project choices live in
`%LOCALAPPDATA%\beamng.cad\settings.xml.projects.xml`. New choices retain the
project ID and namespace as well as its path, so a replacement at that path
requires an explicit selection. Older path-only and ID-only records remain
readable. Use **Open saved project** to select a moved project; keep its profile
beside it.

## Keep the calibration inputs

The frame generation directory contains `snapshot.json`, which fingerprints the prepared inputs, and `review.json`, which records the graph and fixture approval. Keep the generation directory if you need to inspect or reproduce the calibration. The frame's body ownership, geometry, material assignments and mounting plan all affect reuse. If one changes, prepare the current frame, review its fixtures and calibrate again. See [frame calibration](/guides/calibration/).

## Identify the package you tested

Keep the completed build directory together. Start with its receipt, then follow the evidence for that revision.

| File | What to look for |
| --- | --- |
| `static_frame_build.json` | Build receipt used for both calibrated frames and vehicle packages. `zip_file` locates the ZIP relative to the build directory. `zip_sha256` identifies its bytes. |
| `manifest.json` | Vehicle contract consumed by scenario verification. Its SHA-256 must match `component_manifest_sha256` in the vehicle build receipt. |
| `main.materials.json` | BeamNG render materials in the package. For mechanical properties, use the CAD material snapshot. |
| `study/quick-verification.json` | Quick frame screening results in the frame generation directory. |
| `archive-spawn.json` | Exact ZIP spawn result. Follow `latest_archive_spawn.path` in the build receipt to find the run. |
| `pilot-verification.json` and `tests/acceptance.json` | Scenario pilot and full vehicle acceptance evidence. Match `manifest_sha256` in the result to the build you are reviewing. |
| `installation.json` | Receipt for an installation of the packaged ZIP. |

A display-name or image revision can preserve the physics while producing a new archive and manifest. Use the parent receipt to trace earlier evidence. When diagnosing a run, keep its build, reports and captures together. Request a full report before recording if you need the raw samples from successful runs. See [verification and retention](/guides/verification/#read-evidence-and-recover).
