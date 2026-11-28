# Working in BeamNG.cad

## Project map

Start here when choosing where to make a change or deciding what belongs in a release. Paths ending in `/` register the directory and its descendants. The most specific path takes precedence. A new tracked file must inherit a role from this map or add a row here. A new add-in Python file, template, or reference asset must also be listed in [RuntimeFiles.props](beamng.cad/RuntimeFiles.props) to ship.

<!-- project-map:start -->
| Path | Role | Responsibility |
| --- | --- | --- |
| `beamng.cad/MainSwAddIn.cs` | add-in | SolidWorks COM entry point and command registration |
| `beamng.cad/StlAssemblyExporter.cs` | add-in | CAD tessellation, selected-body STL and appearance export |
| `beamng.cad/Preparation/` | add-in | CAD ownership, persistent references, material intake and saved project contracts |
| `beamng.cad/UI/` | add-in | Native workflows and embedded preview shaders |
| `beamng.cad/Properties/` | add-in | Assembly metadata and resource source |
| `beamng.cad/Resources/` | add-in | Embedded command artwork |
| `beamng.cad/FramePipeline/` | add-in | Calibrated frame and vehicle generation, joints, packaging and verification |
| `beamng.cad/FramePipeline/ballast_optimization.py` | test | Offline ballast studies |
| `beamng.cad/FramePipeline/clutch_compliance.py` | test | Offline clutch compliance calculations |
| `beamng.cad/FramePipeline/joint_inference.py` | test | Offline joint proposal investigations |
| `beamng.cad/FramePipeline/synthetic_clearance.py` | test | Synthetic fixture clearance analysis |
| `beamng.cad/FramePipeline/synthetic_vehicle.py` | test | Synthetic fixture recipes |
| `dependencies/cad-calibration/Test Harness/frame_harness/` | add-in | Vendored Python calibration, vehicle checks and Lua runtime support |
| `dependencies/cad-calibration/Test Harness/examples/4130-reference.json` | add-in | Packaged frame reference material |
| `dependencies/cad-calibration/Test Harness/` | test | Other vendored harness source, test fixtures and examples |
| `dependencies/cad-calibration/Vehicle Wizard/vehicle_wizard/` | add-in | Vendored vehicle kinematics package |
| `dependencies/cad-calibration/Vehicle Wizard/` | test | Other vendored wizard source and fixtures |
| `dependencies/cad-calibration/Test Programs/` | test | Vendored test vehicle and fixture assets |
| `examples/` | test | Reviewed source examples and fixtures |
| `tests/` | test | Offline application and compatibility regressions |
| `tools/` | test | Source-only checks, fixture tooling and diagnostics |
| `tools/generate-docs-wrap.py` | handbook | Offline extraction of reviewed wrap presets |
| `tools/docs-wrap-blender.py` | handbook | Blender worker for the wrap exporter |
| `tools/generate-docs-graph.py` | handbook | Offline extraction of graph layers |
| `tools/generate-docs-evidence.py` | handbook | Calibration and mate evidence exporter |
| `website/` | handbook | Astro Starlight source and reviewed assets |
| `website/tests/` | test | Browser regressions for the handbook |
| `website/src/` | handbook | Pages, components and reviewed evidence sources |
| `website/public/` | handbook | Public illustrations, examples and selected downloads |
| `beamng.cad/beamng.cad.csproj` | build | Add-in compilation, resource embedding and output assembly |
| `beamng.cad/RuntimeFiles.props` | build | Explicit add-in Python and data copy list |
| `beamng.cad.slnx` | build | .NET solution |
| `.github/` | build | CI and repository automation |
| `.gitattributes` | build | Byte-preserving source policy |
| `.gitignore` | build | Working data and generated output exclusions |
| `AGENTS.md` | build | Contributor instructions and file registration |
| `README.md` | build | Project entry point |
| `LICENSE` | build | Software license |
| `LICENSE-EXCEPTION.txt` | build | Host-linking terms |
| `THIRD-PARTY-NOTICES.md` | build | Dependency and asset notices |
<!-- project-map:end -->

The add-in build compiles C# from its production folders, embeds its resources, and copies the registered sidecar files and vendored packages. Generated BeamNG packages are assembled by the pipeline from saved project inputs. Each package has its own manifest and receipt. The handbook builds separately from `website/`. Read [website/README.md](website/README.md) and the [maintenance guide](website/src/content/docs/contributors/documentation.md) before changing site tooling or evidence.

Keep one-off scripts, CAD captures, saved projects, logs and experiment output under ignored `artifacts/` or `docs/`. Commit a script under `tools/` when it supports a repeatable regression, a maintained diagnostic, or a documented export. Keep generated build directories out of Git. CI runs `python tools/check-project-map.py` against the Git index and checks the sidecar inventory from an isolated add-in build.

## Implementation boundaries

- Preserve the distinction between CAD ownership, physical graphs and appearance meshes. Do not infer missing hardpoints or physical properties from display geometry without an explicit supported contract.
- Frame generation uses the calibrated pipeline. The uncalibrated prepared-frame builder, old material tuner/flexbody associator, obsolete tuning-study command and draft interchange tooling were removed. Do not restore them as fallback paths.
- `FramePipeline/build_static_frame.py` remains for completed-package validation, customization and installation; its filename does not imply an available generation route.
- Reviewed template JSON import remains supported alongside native mate authoring. Persisted values such as joint-workspace mode `legacy`, settings migration and old receipt compatibility are separate from the retired generator. Do not delete them merely because of their names.
- Preserve source CAD, saved projects, installed vehicles and existing evidence during verification. Use isolated output directories and fixture profiles. Keep live native checks distinct from offline tests.

## Documentation and visual explanations

- Keep Astro Starlight and its standard content structure. Prefer Markdown for prose, MDX for embedded components, and small customizations that remain straightforward to maintain.
- Explain concrete inputs, transformations, outputs and limitations. Avoid filler and elaborate interactions for simple facts such as coordinate conversion.
- Prioritize useful visuals of alpha wrapping, graph construction, calibration and mate compilation. Use actual assembly geometry and solver/compiler outputs when available. Label schematics, illustrative calculations and hypothetical edits explicitly.
- The frame explorer uses Three.js `WebGPURenderer` and TSL with WebGL2 fallback. Its controls select saved CGAL results; CGAL does not run in the browser. Do not imply arbitrary live recomputation or interpolate fabricated solver output.
- Keep rendering on demand, dispose graphics resources, retain a useful static fallback, and support keyboard controls and small screens. Test WebGPU and WebGL separately when available; report unavailable backend coverage honestly.
- Astro scripts and custom elements do not require framework islands or `client:` directives. The disabled development toolbar's “No islands detected” notice was not an application failure.
- New application UI screenshots and UI redesign are deferred until the generator MVP and interface stabilize, unless the user changes that direction.

## Values, plots and source provenance

- Keep implementation-sensitive values, settings, screenshots and figures within a `data-doc-evidence` scope. Numeric Markdown blocks are tagged automatically; rendered content inherits a page scope. Give a figure its own source group when it differs from the page.
- `website/scripts/doc-evidence.mjs` defines source groups; `website/src/data/doc-evidence.json` records reviewed hashes. When changing an algorithm, default, limit or input contract, review the affected documentation and datasets too.
- From `website/`, run `npm run docs:check` to identify changed sources. After reviewing and updating the affected content, use `npm run docs:review -- --group=<group>`. Never refresh hashes merely to silence a warning.
- Preserve dates and hashes of historical measurements. A solver optimization does not turn an old recording into a new qualification result. Distinguish generation success, completed recording, numerical acceptance and physical qualification.
- Regeneration tools are `tools/generate-docs-wrap.py`, `tools/generate-docs-graph.py` and `tools/generate-docs-evidence.py`; exact commands and required inputs are in the maintenance guide. Use fresh atlas work directories when inputs or implementation change.
- Keep reviewed `website/src/data/` extracts and selected `website/public/` assets in Git. Refresh both the source JSON and its public download copy when applicable. Normal website builds must not require local CAD files, raw recordings, Blender or CGAL.
- Do not publish native project files, persistent CAD references, machine paths, credentials or full experiment logs. Preserve the separate software and asset licensing boundaries documented in the root README and notices.

## Build and verification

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
