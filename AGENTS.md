# Working in BeamNG.cad

## File references in Rider chat

- For a file in the open project, use its exact filename as the Markdown link label and its verified absolute path as the destination. Use forward slashes and enclose paths containing spaces in angle brackets, for example `[report.md](<H:/Example Project/docs/report.md>)`. Put line numbers in the surrounding text. Keep the actual link outside backticks.
- Before linking a generated file, check whether Rider can find that specific path. For a missing repository file, add the exact solution-relative path to `UserContentModel/explicitIncludes` in Rider's local `.idea/.idea.beamng.cad/.idea/indexLayout.xml` and recheck. For external evidence, attach the smallest relevant output folder when practical. Preserve existing index settings and avoid indexing entire development, cache or profile trees for one link. Use shared Solution Items only for maintained files that belong in the solution.
- Open local HTML deliverables (`.html` and `.htm`) in the default browser. Open HTML source in Rider when requested. For other requested local files and images, open a Rider editor tab. If a Rider link fails, use `open_file_in_editor` and verify the selected tab.
- If a link fails or the artifact is outside the open project, give its verified full Windows path and reveal the file in Explorer when useful. Keep generated evidence in its designated run directory. Report a chat link as working only after observing navigation or receiving confirmation from the reader.

## Carry work through verification

- When asked to implement, fix, or finish work, carry it through the applicable verification. Make routine reversible decisions, run the next authorized step, and recover from failed attempts while useful work remains. Use progress updates for intermediate findings.
- Before ending a turn, check the requested outcome against the available evidence. If another authorized step can advance it, take that step. Ask only when a required decision, permission, or missing input prevents progress, and finish independent work first. Report the specific blocker and what would resolve it.
- For the Mochi verification campaign, resume from the latest recorded evidence and use the acceptance criteria in [the campaign protocol](tools/mochi_campaign/protocol.json) and the applicable [verification procedure](tools/mochi_campaign/README.md). Carry a result through recording, reduction, and scoring before closing that check. Keep the campaign baseline and existing evidence intact, and record any unresolved check with the evidence needed to close it.
- At the start of each Mochi campaign turn, including automatic goal continuations, apply [mochi-campaign-realignment](.agents/skills/mochi-campaign-realignment/SKILL.md). Maintain the campaign’s [one-line key insights](tools/mochi_campaign/key-insights.md) as evidence changes.

## Routing campaign work

On resume, open the checkpoint named in the campaign manifest. Check the latest relevant evidence before repeating its proposed next action. When a result changes the decision, the campaign owner updates that checkpoint in the same reviewed change that records the outcome. Include the baseline or revision assessed, the evidence that supports the decision, and the next unrun check with the result that would change the decision. A rejected trial can close the work: record why the baseline was retained and what evidence would justify reopening it.

Verify the handoff from the files a fresh checkout contains. A reader should be able to recover the decision and next action even when the underlying recordings are private. When the next action belongs to another campaign, name that owner and link the decision it needs.

When an independent agent requests PR changes, the active PR coordinator routes the findings to the implementing agent automatically, verifies the corrected revision and gets a fresh independent review. Follow the [merge-review procedure](.agents/skills/review-campaign-merge/SKILL.md) for handoff, holds and resumption. Keep the existing single-thread implementation rule for Mochi.

Use the reviewed Git workflow for all code and documentation changes. For campaign work, choose a milestone with one acceptance decision. Group the related implementation, tests, fixes and evidence on one branch from shared `origin/main`. When the milestone passes its checks and is useful on its own, publish it for one independent review before taking on the next outcome. Use the [campaign Git workflow](tools/campaigns/README.md) to start or resume its worktree, mark verified changes ready, publish within the task's authority, and confirm the shared merge. Obtain a [separate agent's merge review](.agents/skills/review-campaign-merge/SKILL.md) and record it through the owner's existing GitHub identity. For campaigns with a single-agent execution rule, route the PR to an independent review outside the campaign execution thread. One-off fixes use the `fix` area. Existing dirty work stays with its owner. The active slice owner carries completed work through protected landing on shared main. After recording approval, run `python tools/campaigns/campaign.py land --merge` from the registered clean worktree. While CI or the policy reporter is running, wait 30 to 60 seconds and retry. Diagnose failures, verify repairs, and refresh the independent review after any base or head change. Report completion with the merged PR and confirmed shared-main SHA. Honor explicit review-only requests, local holds and campaign opt-outs. Record the specific next action for any remaining blocker. Use [create-campaign](.agents/skills/create-campaign/SKILL.md) for a sustained new area and [audit-campaign](.agents/skills/audit-campaign/SKILL.md) to reassess direction, architecture and agent read cost.

For an engineering task involving capture, variant builds or runtime recording, first inspect the shipped operations with `python -B beamng.cad/FramePipeline/vehicle_capture.py describe`. Use the declared entry point when its host, accepted inputs and outputs cover the task. Cite its receipt when reporting the result. For uncovered diagnostics, look up an existing development tool and identify its inputs and evidence. Follow the [architecture spec](tools/api_campaign/architecture-spec.md) when proposing a new public operation. Record uncovered reusable workflows in the [capability wishlist](tools/api_campaign/wishlist.json) with their input, consumer, owner and acceptance case.

For automation API implementation, resume the [API checkpoint](tools/api_campaign/checkpoint.json) on the API worktree and use the [API skill](.agents/skills/beamng-api/SKILL.md). Follow its [verification and publication procedure](tools/api_campaign/README.md) when evidence changes a milestone or its next check. Keep these records separate from driving campaign decisions.

- Run the Mochi campaign in the current thread using GPT-6.2 Astra (`gpt-6.2-astra`), including automatic continuations. The current agent diagnoses the gate, implements changes, runs tests, reviews evidence and decides the result itself. Do not spawn subagents or start another agent session, even with the same model. If the current model differs, continue solo and record the actual model.
- Keep test output compact. Save the full log in the development run directory and return the check, exit code, first actionable failure and evidence path. For numerical gates include the fixture, runtime, observed value and limit. Give shared native sessions and `Test-All.ps1` a single owner.
- At the campaign checkpoint record the actual model, gate outcome, elapsed time to decision and available usage for the turn. Count cached input separately and mark unavailable measurements explicitly.

## Inspecting files efficiently

- For authorized subagent work, give each new agent its own assignment with the goal, scope, worktree or revision, acceptance condition and paths to the relevant evidence. Start without inherited chat history (`fork_turns="none"` when available). Include any necessary decision or permission that exists only in chat. Reuse the same agent for follow-ups and send the changes since its last assignment.
- Prefer a focused Python report for questions about JBeam, generated packages, CAD exports and test logs. Read the file locally and return only the fields, counts, differences or failing rows needed to answer the question. Reuse an existing report when it covers the same inputs.
- Reserve direct inspection of file contents for deep analysis that requires the original text or structure. Start with the relevant lines or records and expand only as the evidence requires. Avoid repeatedly sending an entire file to the model.
- For source code, locate the symbol and its relevant callers before reading surrounding files. For campaign startup, extract the active gate and next action from the checkpoint, then open the relevant insight and its supporting score or process evidence.

## Background command cleanup

- Keep long-running commands attached to their tool session when possible. Track the tool session ID or the root PID and start time for background builds, tests, preview servers, and native validation jobs you launch.
- Before retrying a failed command or ending the turn, check the background jobs you started. Stop jobs and child processes the task no longer needs, then verify they exited. Use the command's normal shutdown when available. Verify process identity and ownership before terminating by PID.
- When a job needs to continue across turns, record its purpose, tool session ID or PID and start time, output path, and next check in the task handoff. Limit cleanup to processes launched for the current task. Rider and Codex manage their own app servers and MCP helpers.

## Project map

Use the [architecture map](ARCHITECTURE.md) to find the workflow owner and entry point. Update its routing row when an entry point or boundary changes.

Use the generated [project map](PROJECT_MAP.md) when choosing where to make a change or deciding what belongs in a release. The canonical rules live in [project-map.json](project-map.json), validated against [project-map.schema.json](project-map.schema.json). Paths ending in `/` register the directory and its descendants. The most specific path takes precedence. A new tracked file must inherit a role from the JSON map or add a rule there. A new add-in Python file, template, or reference asset must also be listed in [RuntimeFiles.props](beamng.cad/RuntimeFiles.props) to ship.

Install the checker dependency with `python -m pip install -r tools/requirements-project-map.txt`. After editing the map, run `python tools/generate-project-map.py` and commit the generated `PROJECT_MAP.md` alongside its JSON source. `python tools/generate-project-map.py --check` detects drift without writing files; the regular project-map check enforces the same synchronization. Verification profiles are separate from packaging roles. The trusted base map selects the narrow prose route; new, executable, policy and mixed engineering changes retain full checks. See [contribution requirements](CONTRIBUTING.md#pull-requests-and-review).

The add-in build compiles C# from its production folders, embeds its resources, and copies the registered sidecar files and vendored packages. Generated BeamNG packages are assembled by the pipeline from saved project inputs. Each package has its own manifest and receipt. The handbook builds separately from `website/`. Read [website/README.md](website/README.md) and the [maintenance guide](website/src/content/docs/contributors/documentation.md) before changing site tooling or evidence.

Keep one-off scripts, CAD captures, saved projects, logs and experiment output under ignored `artifacts/` or `docs/`. Commit a script under `tools/` when it supports a repeatable regression, a maintained diagnostic, or a documented export. Keep generated build directories out of Git. CI runs `python tools/check-project-map.py` against the Git index and checks the sidecar inventory from an isolated add-in build.

## Implementation boundaries

- Preserve the distinction between CAD ownership, physical graphs and appearance meshes. Do not infer missing hardpoints or physical properties from display geometry without an explicit supported contract.
- Frame generation uses the calibrated pipeline. The uncalibrated prepared-frame builder, old material tuner/flexbody associator, obsolete tuning-study command and draft interchange tooling were removed. Do not restore them as fallback paths.
- `FramePipeline/build_static_frame.py` remains for completed-package validation, customization and installation; its filename does not imply an available generation route.
- Reviewed template JSON import remains supported alongside native mate authoring. Persisted values such as joint-workspace mode `legacy`, settings migration and old receipt compatibility are separate from the retired generator. Do not delete them merely because of their names.
- Preserve source CAD, saved projects, installed vehicles and existing evidence during verification. Use isolated output directories and fixture profiles. Keep live native checks distinct from offline tests.

## Generator improvement handoff

- Read and apply [generator-addin-parity](.agents/skills/generator-addin-parity/SKILL.md) as soon as evidence verifies a generator improvement, including when a verified improvement comes from a script, a previous session, or user-supplied evidence. This applies even when the skill is absent from the session's skill catalog.
- Before starting another generator improvement, close any open handoff by integrating the verified behavior into the supported SolidWorks add-in workflow and verifying parity. Carry unresolved parity work across turns. Waiting on a parity check blocks further generator improvements.

## Documentation and visual explanations

- Keep Astro Starlight and its standard content structure. Prefer Markdown for prose, MDX for embedded components, and small customizations that remain straightforward to maintain.
- Explain concrete inputs, transformations, outputs and limitations. Avoid elaborate interactions for simple facts such as coordinate conversion.
- Prioritize useful visuals of alpha wrapping, graph construction, calibration and mate compilation. Use actual assembly geometry and solver/compiler outputs when available. Label schematics, illustrative calculations and hypothetical edits explicitly.
- The frame explorer uses Three.js `WebGPURenderer` and TSL with WebGL2 fallback. Its controls select saved CGAL results; CGAL does not run in the browser. Do not imply arbitrary live recomputation or interpolate fabricated solver output.
- Keep rendering on demand, dispose graphics resources, retain a useful static fallback, and support keyboard controls and small screens. Test WebGPU and WebGL separately when available; report unavailable backend coverage honestly.
- Astro scripts and custom elements do not require framework islands or `client:` directives. The disabled development toolbar's “No islands detected” notice was not an application failure.
- New application UI screenshots and UI redesign are deferred until the generator MVP and interface stabilize, unless the user changes that direction.

### Prose

- Lead with the action, behavior or result the reader needs. Use direct headings and labels, such as "Recorded fit".
- Cut commentary about what a page, example or report "establishes", "claims" or "does not imply" when the underlying fact can stand alone. Remove introductions that merely announce the topic, repeated summaries and explanations of why the text is cautious.
- State limits and uncertainty concretely beside the relevant instruction or fact; avoid repeating them within the same explanation. For example: "SolidWorks 2023 is tested; the service pack is unrecorded. Other major versions are untested."
- Preserve prerequisites, unsupported cases, failure conditions, numerical criteria and distinctions between synthetic, recorded and physically verified results. Explain a caveat when it changes the reader's action or interpretation.
- Put routine test-run histories, regression counts and publication-process notes in developer records. Include them in a user guide only when needed to complete or diagnose its task. Keep dated case studies when their method or outcome teaches something useful. Link supporting records beside the facts.
- Before adding or keeping a sentence, ask what the reader learns or does differently because of it. Delete it if surrounding text already supplies that information. Do not replace removed exposition with another disclaimer.

## Values, plots and source provenance

- Keep implementation-sensitive values, settings, screenshots and figures within a `data-doc-evidence` scope. Numeric Markdown blocks are tagged automatically; rendered content inherits a page scope. Give a figure its own source group when it differs from the page.
- `website/scripts/doc-evidence.mjs` defines source groups; `website/src/data/doc-evidence.json` records reviewed hashes. When changing an algorithm, default, limit or input contract, review the affected documentation and datasets too.
- From `website/`, run `npm run docs:check` to identify changed sources. After reviewing and updating the affected content, use `npm run docs:review -- --group=<group>`. Never refresh hashes merely to silence a warning.
- Preserve dates and hashes of historical measurements. A solver optimization does not turn an old recording into a new qualification result. Distinguish generation success, completed recording, numerical acceptance and physical qualification.
- Regeneration tools are `tools/generate-docs-wrap.py`, `tools/generate-docs-graph.py` and `tools/generate-docs-evidence.py`; exact commands and required inputs are in the maintenance guide. Use fresh atlas work directories when inputs or implementation change.
- Keep reviewed `website/src/data/` extracts and selected `website/public/` assets in Git. Refresh both the source JSON and its public download copy when applicable. Normal website builds must not require local CAD files, raw recordings, Blender or CGAL.
- Do not publish native project files, persistent CAD references, machine paths, credentials or full experiment logs. Preserve the separate software and asset licensing boundaries documented in the root README and notices.

## Build and verification

- BeamNG.tech and BeamNGpy are optional, development-only verification tools. Keep their licenses, paths, imports, dependencies, and launch options in isolated development tooling and profiles. The SolidWorks add-in, generators, generated JBeam and mods, and supported BeamNG.drive runtime must work without either tool. A headless or no-GPU Tech recording can satisfy a Drive physics check at Drive's standard rate using Drive-supported behavior once the tested mode and scored channels have demonstrated parity. Record the actual runtime and cite the matching comparison. See [native test execution](tools/mochi_campaign/native-testing.md) for reuse, parallel jobs and qualification.

- On Windows machines with `BEAMNG_CAD_DEV_ROOT` configured, start each build, dependency install, or native experiment in the same PowerShell invocation as `. .\tools\Enter-DevelopmentStorage.ps1 -RunName <task>`. Use `$env:BEAMNG_CAD_RUN_ROOT` for generated packages, test output and an explicit BeamNG profile (`profile` under the run). The launcher sets tool caches and temporary paths and checks free space. Pass `-ScratchRoot $env:TEMP` to `tools/Test-All.ps1` when running the combined suite.
- Keep one run directory per experiment, and keep source CAD, saved projects, installed vehicles, and historical evidence in their existing locations. Put new disposable work inside the configured development root. If the drive is unavailable or full, stop the write-heavy job and report the path. Reuse the repository toolchain and fixture inputs before provisioning another environment or staging another copy.

For routine add-in compilation, disable COM registration:

```powershell
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false
```

Use a separate `OutputPath` when needed. Always keep `XCadRegDll=false` on verification builds, including isolated builds: otherwise the build can register its temporary DLL. Follow the installation guide for an intentional registration task.

For website changes, run the applicable checks from `website/`:

```powershell
npm run check
npm run docs:check
npm run build
npm test
```

- Use `npm ci` for a fresh checkout; preserve `package-lock.json`. On PowerShell, `npm.cmd` can be used if the script shim is blocked. Runtime requirements are in `website/package.json`.
- The production build checks links, anchors, assets, search output, evidence tags and publication boundaries. Search requires a production build.
- Playwright starts its own preview; see `website/playwright.config.ts` for the port and projects. Install Chromium once with `npx playwright install chromium`. Do not stop an unrelated user preview to run tests.
- Run focused Python/native checks for changed behavior. [Application testing](website/src/content/docs/contributors/testing.md) documents the broader `tools/Test-All.ps1` workflow and external fixture requirements. Do not present historical passing counts as current verification.
- Documentation-only edits to these instructions need a content/path review, not a full native or browser suite.

## Publishing and repository hygiene

- Follow `.gitignore` and `.gitattributes`. Keep generated builds, caches, local configuration and raw evidence out of commits; preserve bytes of fingerprinted source inputs.
- Cloudflare Pages settings and the documented domain/project live in the [deployment guide](website/src/content/docs/contributors/deployment.md). A local documentation change does not itself request a deployment or DNS change.
- Prefer the existing project's build/deploy workflow. Do not create another Pages project or change hosting arrangements as a side effect of editing documentation.
