# Standalone product campaign

The product is BeamNG.cad. A Windows desktop, an optional SolidWorks add-in and automation clients share engineering behavior. A vehicle can come from a prepared capture, neutral inputs or native CAD. The same calibrated production pipeline builds it.

## Run one milestone

1. Run `python -B tools/campaigns/campaign.py resume standalone` from the repository root. Read the [checkpoint](checkpoint.md) and the selected milestone below. Check current main and relevant upstream decisions before writing code.
2. Use one quoted goal prompt at a time. Each goal includes the common verification and stopping rules below. A milestone can take several independently reviewed changes. Follow the [campaign workflow](../../README.md) for each change. Land setup before starting an implementation branch.
3. Record the revision, fixture and input identities, checks, first failing comparison or refusal, and decision in the checkpoint. Preserve historical evidence. If blocked, identify the exact missing check and owner. Stop at the selected milestone. Start the next milestone only under its own goal.

This campaign owns end-to-end acceptance and the gaps between clients, shared code and distribution. Reuse [Universal](../universal/checkpoint.md) for the viewport, shared editors and neutral authoring, [Automation API](../../../api_campaign/architecture-spec.md) for operation contracts and jobs, and [Architecture](../architecture/procedure.md) for admission checks. Coordinate shared changes with those owners. Credit an upstream result only for the scope its fixture proves. Keep [#26](https://github.com/mcneds/BeamNG.cad/issues/26), [#105](https://github.com/mcneds/BeamNG.cad/issues/105) and [#111](https://github.com/mcneds/BeamNG.cad/issues/111) as the shared authoring objectives.

## Common verification

Use the [project instructions](../../../../AGENTS.md) for isolated storage, registration-disabled builds, native reservations and review. Keep offline tests free of native launches. Preserve source projects, installed vehicles and the sealed Roadster. Compare normalized engineering inputs and generated physics under pinned producers with criteria fixed before comparison. Report build success, runtime identity, scoring and physical qualification separately. Keep one handbook workflow with host-specific steps. Maintain compatibility with saved projects, capture readers, script clients and receipts.

## Phase 0 — Application ownership

> Resume standalone and complete Phase 0 only. Audit the operation catalog, UI routes, build inputs and installer. Trace a representative edit from both hosts. Extract the smallest shared engineering rule and control needed to prove the boundary. Add a dependency check that fails on a forbidden reference. Preserve existing project storage and native behavior.

Start with the [baseline](baseline.md). Map the responsibilities of contracts, shared application code, shared UI, desktop, CLI, native and neutral providers, workers and packaging. Reuse current C#, WinForms/WPF and Python. Create assemblies only as concrete dependencies justify them. Pass when an isolated shared build and real editor tests work without SolidWorks interop, a negative fixture catches a leak, and the registration-disabled add-in build and compatibility checks pass. Track remaining mixed code explicitly.

## Phase 1 — Desktop viewer and builder

> Resume standalone and complete Phase 1 only. Install a minimal Windows desktop and its workers on a clean machine without SolidWorks or a source checkout. Open the prepared Analytic Roadster, select components and named points, hide and restore geometry, edit a supported setting, reopen the change and export a vehicle.

Verify stable selection even with coincident points and duplicate labels. Show validation, progress and cancellation. Confirm a stale pin or invalid owner leaves the parent unchanged and the exported package contains the requested change. Record viewing and rebuilding as separate results.

## Phase 2 — Unified automation

> Resume standalone and complete Phase 2 only. Provide the installed beamng-cad command over the existing operation catalog. Exercise discovery, project and capture inspection, validation, a supported edit, build, packaging and job control. Compare a desktop request with CLI, Python and MCP clients using one fixture.

Require stable exit codes, JSON output, identity, progress, cancellation, useful blockers and readable receipts. Test a refusal and a successful build through the supported adapters. Keep repository-only operations explicit. Extend the same command surface when later milestones add authoring and simulation.

## Phase 3 — Neutral authoring

> Resume standalone and complete Phase 3 only. Create a Roadster project from redistributable per-body STL, named CSV references and sourced physical properties. Assign components, materials, joints, suspension, driveline and frame references. Save, reopen, reimport, prepare, calibrate and generate through production operations.

Use the [Universal acceptance procedure](../universal/procedure.md). Preserve identities, units and transforms. Reject ambiguity and missing physical data. Invalidate affected calibration on change. Compare with the independent benchmark without copying prepared bindings or calibration into raw inputs. Exercise the supported automation route too.

## Phase 4 — Optional native integration

> Resume standalone and complete Phase 4 only. Finish separating native CAD retrieval, selection, mates, measurements, companion assemblies and associative refresh. Route a shared engineering change through both hosts and prove native capability checks and refusals.

Verify both clean builds, a common editor and matching operation results. Check live SolidWorks selection, document and configuration changes and refresh separately on an authorized native fixture. Standalone must explain unavailable actions and preserve saved state. Keep engineering rules, calibration and generation shared.

## Phase 5 — Simulation and analysis

> Resume standalone and complete Phase 5 only. Through the desktop and CLI, stage a selected vehicle revision in an isolated BeamNG.drive profile, run a scenario and parameter sweep, retrieve telemetry, compare variants, export results and reproduce a selected variant.

Verify job status, cancellation, revision acknowledgement, effective settings, units and result identities. Reject a mismatched loaded revision. Distinguish completed recording from numerical acceptance. Keep BeamNG.tech and BeamNGpy in isolated development tooling.

## Phase 6 — Independent distribution

> Resume standalone and complete Phase 6 only. Verify install, upgrade, repair and removal on clean Windows with and without the optional SolidWorks integration. Exercise the desktop, CLI, shipped workers, documentation and supported Python and MCP setup from the installed product.

Verify the standalone path never registers an add-in or requires CAD, repository tools or a developer environment. Check optional integration registration and maintenance on a dedicated test machine. Preserve user projects and existing installations. Repeat the prepared and neutral workflows and verify the release evidence and handbook before recommending shipment.
