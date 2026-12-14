---
title: "Project files and build receipts"
description: "Find the editable CAD inputs, the calibrated frame and the receipts for a specific package revision."
sidebar:
  order: 2
---

## Back up the editable project

Keep the SolidWorks assembly, its referenced parts and the configuration used for the export. Save the preparation and vehicle project files with the export directories and other files they reference. A project JSON file stores references that need their targets when you reopen the project.

If another client changes the seat camera or limit straps, reopen the project before saving an older draft.

Before removing a component or mount, clear any seat camera or limit strap that still uses it. If a save refuses a changed strap, edit it in suspension setup so the add-in can resolve both CAD mounts. To replace a caliper contact measurement, select the contact faces again in Components.

| File | What it preserves |
| --- | --- |
| `<project filename>.companion.json` | Points to the companion's current working-folder receipt. |
| `working-assembly.json` | Records the source and companion files, copied body mappings, and whether detailed appearances were included. The Project page shows the file paths. |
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

Each candidate's `calibration.json` identifies its generated vehicle and offline `report.json`. New artifacts include `report_sha256`; historical artifacts require the original `calibration-study.json` to pair the report with its pinned artifact. Keep these files together when moving or backing up a generation. The packaged receipt also records the verified report hash.

## Identify the package you tested

Keep the completed build directory together. Start with its receipt, then follow the evidence for that revision.

| File | What to look for |
| --- | --- |
| `static_frame_build.json` | Build receipt used for both calibrated frames and vehicle packages. `zip_file` locates the ZIP relative to the build directory. `zip_sha256` identifies its bytes. |
| `manifest.json` | Vehicle contract consumed by scenario verification. Its SHA-256 must match `component_manifest_sha256` in the vehicle build receipt. |
| `main.materials.json` | BeamNG render materials in the package. For mechanical properties, use the CAD material snapshot. |
| `study/quick-verification.json` | Quick frame screening results in the frame generation directory. |
| `archive-spawn.json` | Exact ZIP spawn result in the archive-spawn evidence store. The store's `latest-*.json` index identifies the receipt for the selected ZIP and manifest. |
| `scenario-suite.json` and `acceptance.json` | Full vehicle acceptance evidence in the scenario run directory. Match `zipSha256` and `manifestSha256` in the suite receipt to the build you are reviewing. |
| `attachment-check.json` and `component-verification.json` | Packaged attachment checks and individual attempt results in the attachment run directory. The receipt pins the ZIP, manifest and saved project. |
| `pilot-verification.json` | Pilot evidence written beside the manifest by the development command. Match its `manifest_sha256` to the build you are reviewing. |
| `installation.json` | Receipt for an installation of the packaged ZIP. |

A display-name or image revision can preserve the physics while producing a new archive and manifest. Use the parent receipt to trace earlier evidence. When diagnosing a run, keep its build, reports and captures together. The add-in's pinned package checks keep evidence in separate stores under the configured build output directory and retain raw telemetry. See [verification and retention](/guides/verification/#read-evidence-and-recover) for pilot-command retention.

## Keep a capture and its variants

[Publish vehicle capture](/guides/install-package/#build-from-a-pinned-capture)
collects the saved project, geometry, material inputs, referenced assets and
calibrated frame into one directory for offline builds. Keep the whole directory
and its snapshot hash when moving it.

| File | What it identifies |
| --- | --- |
| `capture.json` | The project, assembly configuration and hash of each captured input. The snapshot SHA-256 covers the exact manifest bytes. |
| `capture-build.json` | A completed build from that snapshot, with the ZIP hash and worker environment. Ratio variants also record the requested reduction and generated revision. Keep it with `static_frame_build.json`, `manifest.json` and the ZIP in the revision directory. |
| `run-receipt.json` | The requested and observed package revision and reduction ratio, recording completion, scenario status and qualification status. A completed recording also identifies its telemetry and units. |

Keep the manifest bytes unchanged when relocating a capture. Editing a captured
input invalidates its hash; refresh the source project and publish a new capture
before rebuilding. Captured CAD paths and provenance describe the original
source; the offline builder resolves the copied inputs through the manifest.
