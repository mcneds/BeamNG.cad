---
name: generator-addin-parity
description: Integrate a verified BeamNG.cad generator improvement into the supported SolidWorks add-in and prove parity before starting the next generator improvement. Use when tests or measured output verify a generation change, or when resuming from a verified script, patched package, or earlier handoff.
---

# Generator add-in parity

Apply this workflow as soon as an improvement is verified. Before starting another generator improvement, check whether any earlier verified result still needs add-in integration or parity evidence. Close that handoff first. Exploratory trials whose improvements remain unverified can continue until there is a verified result to integrate.

## Integrate the verified behavior

1. Pin the result to its input fixture, baseline, settings, acceptance metric or output fields, and evidence location. Record any patch, input substitution, or postprocessing that contributed to the result. Preserve the fixture and evidence.
2. Put reusable behavior in the existing `beamng.cad/FramePipeline/` or vendored `dependencies/cad-calibration/` implementation. Trace the normal add-in action to its worker and ensure CAD intake, saved inputs, options, and defaults can reproduce the verified configuration. Integrate a supported profile or saved option when the improvement is configuration-specific. A manually patched ZIP or a script-only setting leaves the handoff open.
3. Reuse the verified inputs and baseline in isolated output directories and fixture profiles. Preserve original CAD, saved projects, and installed vehicles.

## Prove parity

- Set `$output` to a fresh absolute output directory and run `dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$output"`. Check the changed workers, vendored modules, and required profiles or resources in the bundle against the intended sources. Use SHA-256 for copied files. The add-in resolves its workers beside the loaded DLL.
- For a worker-only change, verify the add-in's worker, arguments, defaults, and inputs, then run the bundled worker with those inputs on the fixture. Use the live SolidWorks action when the result depends on native CAD capture, assignment, option handling, or UI orchestration. When the installed add-in is the baseline, check the effective COM DLL path and its adjacent bundle. Follow the [installation guide](../../../website/src/content/docs/start/install.md) for an authorized registration or update and restart SolidWorks before a live verification.
- Compare the resulting package or manifest's affected fields, graph, or values against the verified scripted result. Use the original tolerance for numerical comparisons and rerun the relevant acceptance measurement when the improvement is behavioral. Compilation and matching file hashes establish that the code shipped. Functional parity requires matching output or acceptance evidence.

Record the add-in action, fixture and settings, bundle used, comparison and result, and whether the check used SolidWorks or the bundled worker. If parity is missing or fails, keep the handoff open in the task summary, identify the blocker, and continue work toward parity. Resume generator improvements after the comparison passes. If the user explicitly defers integration, record the open handoff and avoid treating that result as the integrated baseline.
