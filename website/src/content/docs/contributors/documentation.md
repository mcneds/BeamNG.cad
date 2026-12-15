---
title: "Maintain this website"
description: "Maintain this website — beamng.cad documentation."
sidebar:
  order: 3
---

The handbook uses standard [Astro Starlight](https://starlight.astro.build/) content and components. Keep customization small so framework updates remain straightforward.

## Local setup

Install Node.js 22.12+ (CI uses Node 24), then from `website/`:

```powershell
npm ci
npm run dev
```

Open the printed local address. The application and native CAD tools are not required. Built-in search indexes the production build, so test search with `npm run build` followed by `npm run preview`.

## Add or edit a page

Pages live in `src/content/docs/`. Prefer Markdown, using MDX only for framework components such as the landing-page cards.

```yaml
---
title: A useful task name
description: What this page helps the reader accomplish.
sidebar:
  order: 4
---
```

The directory selects a navigation group. Give guides prerequisites, steps, expected outputs and recovery guidance. Use root-relative site links with a trailing slash. Put essential context in text as well as screenshots, and add meaningful alt text.

Describe actions and behaviour, place limitations where they affect the task, and keep test-run narratives in developer records.

Use the label visible in the add-in for controls. In prose, name the user's task
and what the software supports. Preserve exact filenames and saved field names
when readers need to find them. Distinguish supported behaviour, experimental
settings and dated results. Replace developer-machine paths with clearly labelled
examples. Never present synthetic hardpoints or provisional material values as a
user's hardware specification.

## Mathematics and teaching figures

The shared Markdown/MDX processor renders LaTeX with `remark-math` and KaTeX
during the website build. Use `$...$` for inline expressions and a separate
`$$` block for a displayed equation. Code spans and code fences keep literal
dollar signs. The renderer is configured in `scripts/math-rendering.mjs`;
`src/styles/math.css` bundles the matching local font and stylesheet assets.
The installed versions are pinned together in the package manifest and lockfile.

```md
For a linear supported system, $\mat K\vect u=\vect f$.

$$
\mat K_c=\mat K_{bb}-\mat K_{bi}\mat K_{ii}^{-1}\mat K_{ib}.
$$
```

Define every symbol near its first use, give the coordinate convention and
units, and explain what changes in the visible example. Shared macros are
`\vect{x}` for vectors, `\mat{K}` for matrices and `\unit{N}` for units.
Keep material parameters, physical section properties, connection coefficients
and dimensionless fitting multipliers distinct.

For an equation that needs a stable link, use `Equation.astro` in MDX:

```mdx
import Equation from '../../../components/Equation.astro';

<Equation
  id="static-equilibrium"
  latex={String.raw`\mat K_{ff}\vect u_f=\vect f_f`}
  caption="Equilibrium of the free coordinates after applying supports."
/>
```

The component includes a permalink and copyable LaTeX source. Ordinary prose
equations need no component. Both routes emit HTML and MathML; the build rejects
malformed or unsupported notation. Keep equation labels descriptive and stable
when prose moves. The page's evidence scope covers the equation, and a figure
may supply its own `data-doc-evidence` group when it uses a different dataset.

New model explanations belong under `src/content/docs/math/methods/`; assembly,
reduction, solving and fitting explanations belong under `math/solvers/`.
Declare their sidebar entry in `astro.config.mjs` and their evidence group in
`scripts/doc-evidence.mjs`. The method index and implementation tables share
`physical-model-catalog.ts` so the twelve contributor entries remain traceable.
Update source links and their declaration-line checks when implementation
symbols move.

Use the existing CAD viewport for spatial geometry. For a new calculation,
prefer a small example executed by the production implementation and publish
only the reviewed result needed by the figure. Teach one relationship with each
control, identify the input held fixed, and show a measured quantity with units.
State deformation magnification. Distinguish a saved calculation, an analytical
example and a schematic beside the figure.

Teaching datasets may use synthetic geometry or parameters; name them as such.
A smooth interpolation or animated view must not imply a solver result that
was never computed. Keep fitting examples separate from a model's basic law.

Run `npm run check`, the production build and the relevant browser checks.
Review complete pages in both themes and on narrow screens, including labels,
math fonts, plotted values and the no-JavaScript fallback. Use the
[complete-site preview workflow](/contributors/deployment/#preview-a-pull-request)
to share the same built site that was checked.

## Assets and history

### Interactive explanations

Use MDX to embed the Astro components in `src/components/explainers/`. Their browser scripts and custom elements need no React or `client:` directive.

Keep diagrams readable without JavaScript. Use labelled buttons and sliders, keyboard focus, text readouts, and theme-aware colours. The frame explorer uses Three.js WebGPURenderer, TSL node materials and its WebGL2 fallback. It loads on request and renders on changes, with no continuous animation loop. CGAL results are computed offline, not approximated by the renderer.

Regenerate `src/data/checkpoint.json` with `node scripts/extract-explainer-evidence.mjs` from `website/` in the full checkout. Review the verification chart's dates, limits, captions and source hashes with each data change.

Add new UI screenshots once the generation workflow and its controls are stable.
Keep existing screenshots dated. Use animations and output graphs to explain
the underlying methods while the interface changes.

Only selected public assets belong in `public/assets/`. Keep raw logs, full evidence collections, source CAD and working project files outside the site. A milestone should explain a major result and its limits; do not replicate the experiment journal.

The original README and migrated source documents are preserved in the local `docs/archive/` directory. Historical documents there are not published.

### What belongs in Git

Commit the whole website source, its lockfile and reviewed public datasets. Ignore `node_modules/`, `dist/`, `.astro/`, `.wrangler/`, browser test results and local `.env` files. The repository also excludes the original `docs/` tree and `artifacts/`; those are not required for a documentation build.

| Published input to keep in Git | How it is aggregated or refreshed locally |
| --- | --- |
| `src/content/docs/`, including selected milestones | Write reviewed explanations and dated conclusions from local evidence. |
| `src/data/checkpoint.json` | `node scripts/extract-explainer-evidence.mjs` selects two historical cases from the local checkpoint report and records source hashes. |
| `src/data/frame-tuning.json` and `mate-compilation.json` | `tools/generate-docs-evidence.py` extracts selected calibration responses and mate constraints. |
| `public/assets/wrapping/`, including manifests, graph data, previews and public evidence copies | The wrap/graph exporters below compute the selected visualizations offline; retain all files referenced by the manifest. |
| Other selected `public/` assets and downloads | Keep reviewed images and examples used by the pages. |
| `src/data/doc-evidence.json` | Records which implementation snapshot was reviewed; update only after reviewing affected documentation. |

Builds use the committed datasets without SolidWorks, BeamNG, Blender, CGAL or raw recordings. Regenerating a dataset requires its local source data and tools.

For a full GitHub checkout, retain `beamng.cad/`, vendored `dependencies/cad-calibration/` source and the documentation exporter scripts in `tools/`: the evidence checker fingerprints them. A website-only checkout can also build using the saved snapshots, but cannot run the full implementation review check. Preserve both the JSON datasets under `src/data/` and their public copies under `public/assets/wrapping/` when refreshing them.

From the project root, `python tools/prepare-github.py --output artifacts/github-preview` creates a clean candidate checkout using the repository ignore rules. Run the normal website check/build commands from its `website/` directory to verify that no ignored local files are needed. Choose a fresh output directory for each export.

## Changing implementation details

Keep numeric prose, tables, code settings, screenshots and plots within a `data-doc-evidence` source group. Review affected content when implementation changes. Preserve historical measurement dates and hashes; a solver change alone does not update their qualification.

Numeric Markdown blocks and images receive explicit tags; a page-level scope covers generated code blocks and other rendered content. Figures can override that scope with their own source group. The build rejects untagged numeric blocks and figures. In browser tools, find the nearest `data-doc-evidence` ancestor to identify the applicable sources.

`src/data/doc-evidence.json` records reviewed source hashes. `npm run docs:check` fails when they differ. `npm run build` prints the affected groups while building the last reviewed documentation. After checking the relevant prose and data, record a new review with `npm run docs:review -- --group=frame-generation` (substitute the affected group). Do not refresh hashes merely to silence the check.

### Model reference

Group: `model-reference`. The [physical model index](/concepts/physical-models/)
and the wrapping, calibration, components and joints explanations track the
specific production and independent reference files listed in
`scripts/doc-evidence.mjs`. Review equations, assumptions, alternatives, code
symbols and cited tests together. The shared `PhysicalModelFigure.astro` diagrams
use solved teaching examples for the cantilever and suspension, and schematic
sheet deformation modes. Their TypeScript calculations, renderer, controls and
mathematical tests are included in the model source groups. `npm run check`
runs the calculation tests before checking the site. Preserve the distinction
between these examples and recorded vehicle or finite-element results.

The [math guide](/math/) gives each contributor-table method its own chapter.
`MethodIndex.astro` and `MethodSources.astro` use `physical-model-catalog.ts` to
keep chapter destinations and implementation links aligned. The structural
teaching figures consume the reviewed output of
`tools/generate-docs-structural.py`; the vehicle figures consume the output of
`tools/generate-docs-dynamics.py`. Review their numerical fixtures, units and
source hashes with the affected chapters. The browser checks enforce complete
method coverage, source ownership, readable diagrams and separation of the
worked calibration example from the reference-beam lesson.

Existing frame, calibration, mate and expo figures keep their separate source
groups and historical datasets. Reviewing the explanatory text does not
regenerate those figures or update their measurement dates. After reviewing the
listed sources, run `npm run docs:review -- --group=model-reference`.

### Vehicle reference

Group: `vehicle-reference`. The mechanism and wheel/drivetrain pages track the
production kinematics, load and inertia reductions alongside the independent
solver in `tools/mochi_campaign/`. Review the actual slip convention, table domain,
force law, integration states and powertrain assumptions before updating a model
description. Keep simulated tire characterization separate from physical tire
measurements. Run `npm run docs:review -- --group=vehicle-reference` after that
review; preserve the dates and inputs of retained native recordings.

### Frame generation

Group: `frame-generation`. Review `FramePipeline/generation/AlphaWrap.py`, `JBeamShellGenerator.py`, preparation and local bracing. The frame explorer publishes nine exact alpha/offset runs of one saved CAD export. Reproduce them from the project root:

```powershell
python tools/generate-docs-wrap.py --frame '<prepared frame.stl>' --blender '<blender.exe>' --cgal '<CGAL python.exe>' --work '<new empty atlas directory>' --source-label '<assembly and frame revision>'
& '<calibration python.exe>' tools/generate-docs-graph.py --work '<same atlas directory>'
```

Use a new work directory when source geometry, parameters or code changes. Review every preset; the manifest records input and implementation hashes. The public dataset contains only selected mesh geometry, never assembly paths, persistent references or raw recordings.

### Frame calibration

Group: `frame-calibration`. Review fitting policy, iteration budgets, modal limits and response tolerances. `tools/generate-docs-evidence.py --calibration '<case directory>' --project '<saved project JSON>'` extracts calibration and mate examples and refreshes the SVG fallback. It independently solves the saved graph and checks the result against the retained calibration report. Copy `src/data/frame-tuning.json` to `public/assets/wrapping/tuning-evidence.json` after review.

### Mate compilation

Group: `mate-compilation`. Review native geometry, combined constraints, supported joints and hardpoint ownership. The evidence exporter records the actual compiler's matrix and nullspace. Its locked-rotation alternatives are explicitly hypothetical. Copy `src/data/mate-compilation.json` to `public/assets/wrapping/mate-evidence.json` after review.

### Vehicle generation

Group: `vehicle-generation`. Review component defaults, support mass policies, coilover equations and drivetrain contracts. The spring calculator is an illustrative equation, while plotted native outputs are dated evidence. Update each according to its own source.

### Verification

Group: `verification`. Review scenarios, repeat counts, measured limits and telemetry contracts. New qualification claims require new recordings.

### Automation reference

The `automation-reference` group tracks the public operation catalog, button descriptions, help implementation and portable handbook extract. Follow the [API reference maintenance procedure](../api-reference/) when a public operation or add-in control changes.

### Portable benchmark

Group: `portable-benchmark`. Follow the [benchmark reproduction procedure](https://github.com/mcneds/BeamNG.cad/tree/main/tools/benchmarks)
using the maintained current-checkout command or the historical pinned command.
Verify the capture inventory, analytic inputs, accepted calibration, guarded relocation and every packaged file's
bytes. Keep source mass, added numerical support mass and generated mass
separate. Changing fixture geometry or material requires a new version and
receipt. Preserve the diagnostic qualification and unrun simulation status
until corresponding evidence exists. Review the asset grant before adding
geometry or measurements, then record the source-group review. Keep the
original golden receipt separate from the current integration receipt; an
updated physics identity requires a reviewed explanation and exact comparisons.

### Vehicle workspace

The `vehicle-workspace` group covers the [offline workflow](/contributors/vehicle-workspace/).
Run the Windows assignment and host checks in the
[campaign procedure](https://github.com/mcneds/BeamNG.cad/blob/main/tools/campaigns/areas/universal/procedure.md).
Review component ownership, the number of supplied rows, the asymmetric exception
and the camera displacement at both heights. Compare the files inside each package.
Keep live CAD and simulator results separate when reviewing the recorded hashes.

### Application

The `application` group covers shared workspace navigation, installation and settings. The groups below cover individual workflows. A guide that relies on several groups links to each review date below its title. Existing source hashes and review dates carry forward when a group is split.

From `website/`, run `node scripts/doc-evidence.mjs --strict --group=project-companions` to see the outstanding files and guide pages for one workflow. Read each reported change and update the affected instructions and controls before running `npm run docs:review -- --group=project-companions`. The unfiltered check lists outstanding reviews across the handbook. CI uses `node scripts/doc-evidence.mjs --strict --changed-since=<base-commit>` to flag application files added, changed or removed by a push or pull request. New UI and preparation files default to shared workspace review until assigned in `scripts/application-evidence.mjs`.

Windows CI exports each [workspace panel](/reference/workspace-panels/) from the compiled add-in, compares it with the saved control tree and checks its browser layout at native width and on a narrow screen. A missing capture, a shifted button, a changed panel height or horizontal overflow fails verification. Failed comparisons retain their synthetic captures and measurements as a job artifact.

To reproduce the check from the repository root in Windows PowerShell, use a development run directory. After an intentional UI change, inspect the affected panel, run the exporter with `-Write` to update the snapshot, and repeat verification without that switch.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName handbook-panels
$run = $env:BEAMNG_CAD_RUN_ROOT
dotnet build beamng.cad.slnx -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$run/bin/"
powershell -NoProfile -STA -File tools/Export-HandbookWorkspace.ps1 -BuildDirectory "$run/bin" -NativeCaptureDirectory "$run/native"
Set-Location website
npm run build
npx playwright install chromium
node scripts/compare-menus.mjs $run 3603088962 --built after --all
```

#### Project companions

Review project creation, saved CAD and project pairs, switching companions and repairing a link. Exercise both directions in the compiled workspace fixture and check the companion guide, vehicle setup and file reference.

#### CAD assignments

Review component selection, saved body ownership and physical assignments in the selection, components and reference skeleton guides.

#### Materials appearance

Review CAD materials, visual assignment and the material capture steps in the appearance and calibration guides.

#### Frame preparation

Review frame selection, hull preview, fixture approval and calibration controls against the frame and calibration guides. The numerical fit retains its separate calibration evidence.

#### Vehicle connections

Review native joints, supported template import, mount ownership, coilovers, suspension setup and driveline editing in their respective guides.

#### Package delivery

Review the build, verify and install controls and the receipts used to identify a specific package revision.

### Website

Group: `website`. Review dependency versions, build and deployment commands. Run the type check, link checks and browser tests after a change. WebGPU rendering should be tested separately from its WebGL2 fallback and unavailable-graphics state.

## Run checks

```powershell
npm run check
npm run docs:check
npm run build
npx playwright install chromium
npm test
```

The build checks internal links, anchors, assets and search output. Browser tests cover the built site, navigation, themes, code copying, search and mobile overflow. Browser installation is needed once per Playwright version.

## Expo illustrations

The How It Works pages use selected frames and silent clips from the CAD-to-BeamNG expo demonstration. The [shot manifest](/assets/expo/manifest.json) records each source clip hash, crop, time and published asset hash. From the repository root, run `python tools/generate-docs-expo.py <production-shot-manifest.json> <fresh-output-directory>` with FFmpeg available. Inspect the results at desktop and phone widths before promoting them to `website/public/assets/expo/`. Review the `expo-figures` evidence group when the shots or their production inputs change. The normal handbook build uses only the published extracts.

## Update dependencies

Use the framework's documented upgrade process, inspect the diff, and rerun the checks above. Keep `package-lock.json` with `package.json`; use `npm ci` for reproducible installs. Review dependency overrides before carrying them into a new release.

Edit/source links point to [mcneds/BeamNG.cad](https://github.com/mcneds/BeamNG.cad). Configure the deployment origin through `SITE_URL`, not hardcoded page links; production uses `https://beamng-cad.mcneds.dev`.
