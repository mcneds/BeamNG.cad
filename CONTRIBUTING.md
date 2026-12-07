# Contributing to BeamNG.cad

Contributions are welcome from software developers, engineers, student engineering teams, researchers and users. Contributions can include software implementation, physical modelling, experimental verification, CAD workflows, usability improvements, documentation and practical feedback. Neither AI usage nor participation in engineering campaigns is required.

## A note on artificial intelligence

BeamNG.cad has been developed with extensive use of AI. This is disclosed openly, recognizing the legitimate ethical, environmental, economic and technical concerns surrounding these technologies.

AI is used to develop the software, not to perform vehicle generation or simulation. The application does not rely on language models to interpret CAD geometry, determine physical properties or modify JBeam structures. These operations use explicit algorithms, engineering models and software contracts.

The project originated as a collection of CAD frame conversion scripts. AI-assisted development has enabled an individual developer to expand it into an engineering suite beyond what would otherwise have been practical within the available time and resources. The original developer believes that creating publicly beneficial software with AI can coexist with criticism of the companies developing these technologies and advocacy for stronger regulation. Contributors need not share this position.

Considerable effort is directed toward making AI-assisted development compatible with conventional human development, reducing redundant computation and context consumption, and ensuring that the resulting software remains understandable and maintainable without AI.

## Development philosophy

Student engineering teams experience regular contributor turnover. BeamNG.cad aims to minimize the implicit project-specific knowledge needed to make correct contributions, preserving technical knowledge in the project rather than depending on individuals.

Wherever practical, requirements are expressed through typed objects, explicit construction contracts, standardized registration mechanisms and defined ownership boundaries. For example, adding a command should make its required operation binding, interface placement and documentation associations discoverable through its construction and registration, rather than through retrospective test failures. Automated tests complement these contracts by verifying behaviour and preventing regressions.

These principles benefit human and AI-assisted contributors equally. See [ARCHITECTURE.md](ARCHITECTURE.md) for implementation boundaries and source ownership.

## Ways to contribute

| Area | Examples |
| --- | --- |
| Software | Features, bug fixes, automation, performance and architecture |
| CAD integration | Geometry capture, assembly configurations, persistent references and mates |
| Mechanical engineering | Suspension, steering, structural modelling, materials and vehicle dynamics |
| Numerical methods | Calibration, optimization, solver stability and computational efficiency |
| Experimental verification | Mathematical comparisons, simulation experiments and physical measurements |
| User experience | Engineering workflows, controls and visualization |
| Documentation | Tutorials, technical explanations and interactive examples |
| Practical feedback | Problems encountered when generating, testing or driving vehicles |

The [public roadmap](https://github.com/users/mcneds/projects/2/views/2) tracks outstanding objectives. Contributions need not correspond to an existing issue. Discuss substantial changes before implementation where useful to avoid duplication and establish an appropriate verification approach.

## Understanding the project

| System | Responsibility |
| --- | --- |
| SolidWorks add-in | Native CAD interaction, assembly capture and engineering workflows |
| Engineering preparation | Saved projects, component assignments, geometry references and validated inputs |
| Generation and calibration | Construction and calibration of physical vehicle representations |
| Automation API | Programmatic engineering operations and job execution |
| BeamNG runtime | Vehicle execution, testing and telemetry |
| Handbook | User guidance, engineering explanations and reviewed examples |
| Development tooling | Regression tests, experimental procedures and evidence analysis |

Start with the [architecture map](ARCHITECTURE.md) to locate the owner of the intended change and the [pipeline guide](https://beamng-cad.mcneds.dev/concepts/pipeline/) to understand the CAD-to-JBeam transformation. Familiarity with the entire repository is not a prerequisite.

The [project map](PROJECT_MAP.md) lists registered paths, packaging roles and responsibilities. Edit its canonical [JSON source](project-map.json) when a new tracked file needs a rule; the most specific file or directory rule wins. Regenerate the Markdown reference and check tracked-file coverage with:

```powershell
python -m pip install -r tools/requirements-project-map.txt
python tools/generate-project-map.py
python tools/check-project-map.py
```

The checker uses the Git index, so stage new files before checking their coverage. CI checks the committed reference without rewriting it. Verification profiles are separate from packaging roles. CI and the trusted policy reporter read the base revision's map; changes to a PR's map cannot reduce that PR's checks. See the [review requirements](#pull-requests-and-review) below.

## Development environment

### Windows add-in

The add-in targets .NET Framework 4.7.2. Build from the repository root with COM registration disabled:

```powershell
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false
```

This avoids unintentionally replacing an installed add-in registration. Native CAD checks require SolidWorks. See [installation prerequisites](https://beamng-cad.mcneds.dev/start/install/) and the [testing guide](https://beamng-cad.mcneds.dev/contributors/testing/).

See [when to publish a release](installer/README.md#when-to-publish-a-release) for release timing, version scope and readiness checks; the same guide covers development artifacts, build provenance, channel switching and required release notes.

### Engineering and numerical development

Much of the engineering implementation and verification tooling is written in Python. Mathematical models, geometry processing, numerical analysis and saved fixtures can often be developed offline. Use the existing subsystem toolchain and vendored [calibration and vehicle kinematics implementations](dependencies/cad-calibration/) rather than creating parallel implementations without justification.

### Simulation development

Native verification requires an appropriate BeamNG environment. BeamNG.tech and BeamNGpy are optional development tools, not dependencies of the distributed add-in, generated vehicles or supported BeamNG.drive runtime. Use isolated profiles and output directories. See [native testing](tools/mochi_campaign/native-testing.md) and [vehicle verification](https://beamng-cad.mcneds.dev/guides/verification/).

### Handbook development

The Astro Starlight handbook can be developed independently of SolidWorks and BeamNG. From `website/`:

```powershell
npm ci
npm run dev
```

Applicable production checks include:

```powershell
npm run check
npm run docs:check
npm run build
npm test
```

See [website setup](website/README.md) and [documentation maintenance](https://beamng-cad.mcneds.dev/contributors/documentation/).

### Development storage

Experiments can generate large geometry exports, recordings and intermediate packages. On Windows, when a development root is configured, initialize an isolated run directory:

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName my-development-task
```

Keep generated builds, raw experimental data and application profiles outside tracked source files. Preserve source CAD, saved projects and existing evidence. Follow the storage and ownership guidance in [ARCHITECTURE.md](ARCHITECTURE.md) and the relevant test procedure.

## Conventional development workflow

1. Identify the intended user action, engineering operation or physical response. Locate its implementation owner through the architecture map and trace its inputs and outputs.
2. Use existing engineering types, registration mechanisms and operation contracts. Extend the responsible abstraction when necessary instead of introducing unrelated parallel workflows.
3. Develop a focused change on a branch from current shared main. Select appropriate fixtures and tests for the changed behaviour.
4. Integrate verified experimental improvements into the supported production workflow where applicable. A successful experimental script alone does not establish that the normal application implements the same behaviour.
5. Submit a pull request with the change, verification results and remaining limitations. Applicable automated checks and review requirements apply regardless of development method.

Humans need not use AI, invoke agent skills, operate the campaign CLI, maintain agent checkpoints or configure autonomous development environments. Repository-wide checks may still apply to the files changed.

## Engineering verification

Verification depends on the claim being made. Automated software tests establish implementation behaviour; mathematical verification establishes agreement with a defined reference; native tests establish behaviour in the actual application; simulation comparisons establish agreement between numerical configurations; physical validation establishes agreement with measured hardware under comparable conditions. These are complementary, not interchangeable.

### Mathematical and numerical methods

The following methods are used in geometry processing and independent engineering reference models. They are not all algorithms executed directly by the generated JBeam vehicle. General technical references introduce the underlying theory; the handbook will explain the project-specific implementation and adaptations.

| Method | Purpose | General technical reference | BeamNG.cad handbook |
| --- | --- | --- | --- |
| CGAL Alpha Wrapping | Watertight geometry for frame discretization | [CGAL Alpha Wrap documentation](https://doc.cgal.org/latest/Alpha_wrap_3/index.html) | [Frame discretization — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| 3D Timoshenko beam elements | Structural stiffness, bending, shear and torsion | [TU Delft — Timoshenko beam theory](https://interactivetextbooks.citg.tudelft.nl/computational-modelling/structural_linear/timoshenko_md.html) | [Structural reference model — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Constant-strain triangular membrane elements | In-plane stiffness of welded sheets | [Plane stress](https://en.wikipedia.org/wiki/Plane_stress) | [Welded sheet representation — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| MITC3+ triangular shell elements | Alternative sheet representation including bending | [Plate theory (background)](https://en.wikipedia.org/wiki/Plate_theory) | [Shell representation — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Static condensation | Reduction of internal sheet degrees of freedom to frame connections | [Guyan reduction](https://en.wikipedia.org/wiki/Guyan_reduction) | [Structural model reduction — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Structural modal analysis | Natural frequencies and vibration modes | [Modal analysis](https://en.wikipedia.org/wiki/Modal_analysis) | [Frame calibration — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| CAD-derived reduced-order multibody dynamics | Suspension geometry, body motion, wheel hop and spin | [Multibody system](https://en.wikipedia.org/wiki/Multibody_system) | [Vehicle dynamics reference — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Principle of virtual work | Effective gravitational loading through suspension motion | [Virtual work](https://en.wikipedia.org/wiki/Virtual_work) | [Suspension loading — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Kinetic-energy-based inertia reduction | Effective suspension inertia from component motion | [Kinetic energy (background)](https://en.wikipedia.org/wiki/Kinetic_energy) | [Effective suspension inertia — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Modified Pacejka-type tire force law | Combined-slip saturation with separate longitudinal and lateral stiffness | [Pacejka Magic Formula](https://en.wikipedia.org/wiki/Hans_B._Pacejka#Magic_Formula_tire_models) | [Tire force representation — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Tabulated empirical tire force model | Interpolation of characterized forces across slip, speed and normal load | [Tire modelling (background)](https://en.wikipedia.org/wiki/Tire_model) | [Tire characterization — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |
| Parallel axis theorem | Combined component mass properties and vehicle inertia | [Parallel axis theorem](https://en.wikipedia.org/wiki/Parallel_axis_theorem) | [Component mass and inertia — pending](https://github.com/mcneds/BeamNG.cad/issues/27) |

The external links above are introductions to the underlying theory. The [handbook](https://beamng-cad.mcneds.dev/) will go further: how BeamNG.cad uses each method, why it was chosen, what was changed, and where its limitations lie. Those explanations are still being written under [#27](https://github.com/mcneds/BeamNG.cad/issues/27), so the handbook links in the table currently lead to that issue.

A model can agree with its mathematical reference and still differ from a real vehicle. In particular, tire properties measured *inside BeamNG* are useful for understanding BeamNG's tire behaviour, but they are not physical tire measurements.

### Reference vehicle: Mochi

Mochi is an older UBC Baja SAE competition vehicle used to test BeamNG.cad's physical modelling. It gives the project a real frame, suspension, steering system and drivetrain to compare against, instead of relying only on synthetic examples.

Much of that work depends on a vehicle model and test data kept outside the public repository. You can read the [verification procedure](tools/mochi_campaign/README.md), [findings](tools/mochi_campaign/key-insights.md) and [open questions](tools/mochi_campaign/open-problems.json), but **most of the Mochi verification campaign cannot yet be reproduced from a fresh clone**. The project is also working on a clearer [handbook introduction to Mochi](https://github.com/mcneds/BeamNG.cad/issues/49), including which measurements belong to which version of the vehicle.

The current [14-maneuver driving comparison](tools/mochi_campaign/protocol.json) has defined numerical tolerances ([#48](https://github.com/mcneds/BeamNG.cad/issues/48)). It checks the generated model against an independent reduced-order simulation; that is useful, but it does not by itself prove agreement with the physical vehicle.

### Making physical modelling easier to contribute to

Right now, someone working on the generator's physical accuracy often needs their own vehicle model and real test data. That is a much bigger starting requirement than fixing software or improving documentation.

Two issues aim to change this. [#51](https://github.com/mcneds/BeamNG.cad/issues/51) is for a downloadable, CAD-independent vehicle benchmark that anyone can regenerate and test. [#52](https://github.com/mcneds/BeamNG.cad/issues/52) is for filling in and clearly documenting the gaps in Mochi's physical reference data.

Neither is finished. We can share approved exported geometry and engineering data, but not the original team's SolidWorks assemblies. The goal is to make useful, repeatable tests available without requiring every contributor to own a full vehicle or collect an entire new dataset. Until then, physical modelling work needs inputs the contributor can actually access.

### Physical data and demonstrating an improvement

A proposed physical modelling improvement must be evaluated against an appropriate, independently supported reference. A visually convincing simulation or reduced error against a selected numerical reference alone does not establish improved physical accuracy.

Physical reference data should identify the vehicle and configuration, relevant geometry and mass properties, component specifications, operating and loading conditions, instrumentation and calibration, sampling and processing methods, repeatability, uncertainty and provenance. Supply the information relevant to the claimed behaviour; explicitly identify missing information that could materially affect the comparison. Design targets, estimated parameters, CAD-derived properties, manufacturer measurements and direct physical measurements must be distinguished.

To demonstrate an improvement, establish the baseline and acceptance criteria before evaluating the candidate; compare equivalent conditions using the same measurement methods; assess whether the change exceeds relevant uncertainty and normal variation; evaluate independent or held-out conditions where practical; and verify protected responses and numerical stability. Preserve implementation and input identities and report limitations. Do not tune against a test and then present that same test as independent validation.

When physical data are unavailable, mathematical verification, improved formulation or numerical stability may still justify a change, but physical accuracy remains unqualified. See the [handbook testing guide](https://beamng-cad.mcneds.dev/contributors/testing/) and [verification guide](https://beamng-cad.mcneds.dev/guides/verification/) for current procedures. Detailed physical evidence guidance and visual explanations belong in the handbook; these principles summarize the expected contribution standard.

### Running tests

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-All.ps1
```

Use focused checks appropriate to the subsystem. Report unavailable verification rather than relying on historical passing results. A successful vehicle spawn does not establish physical qualification.

## Engineering data, documentation and issue reports

Physical measurements and experimental findings are useful contributions even without code changes. Include units, configuration, instrumentation, conditions and limitations; distinguish observations from proposed explanations. Negative results are valuable when they establish why an approach is unsuitable.

Handbook contributions may include tutorials, modelling explanations, interactive visualizations, application and API references, and troubleshooting. Follow existing documentation and registration contracts. Preserve historical measurement provenance, distinguish illustrative examples from actual results, and review implementation-sensitive content when its sources change. See [documentation maintenance](https://beamng-cad.mcneds.dev/contributors/documentation/).

Issue reports should describe expected and observed behaviour, application version, relevant configuration, reproduction steps and a minimal shareable example where possible. Engineering discrepancies should include the reference and comparison conditions. Do not publish restricted CAD, private engineering records or credentials.

## Pull requests and review

Describe the problem or capability, relevant implementation boundaries, verification performed, supporting evidence, known limitations and related issues where applicable. Keep changes focused around an independently reviewable outcome. Conventional and AI-assisted contributions are evaluated against the same applicable engineering, software quality and verification requirements.

### Checks selected by the change

| Change | Required verification |
| --- | --- |
| Existing plain Markdown assigned the `prose` profile in the base project map | Project-map coverage and generated reference; repository document links; handbook content, source evidence, production build, internal links, anchors and assets |
| Engineering implementation, test inputs, executable handbook content, packaging, policy, or any unclassified change | The checks above, plus the full Python regression suite, Windows add-in and native workspace checks, and Windows installer lifecycle verification |
| Mixed changes | The combined requirements of every affected path and campaign |

The narrow prose route covers existing regular `.md` files in the mapped root guides, website overview and handbook content directory. New, removed or renamed files, file-mode changes, changed frontmatter, MDX, raw HTML and module statements take the full route. Existing frontmatter must remain byte-for-byte unchanged for a body-only Markdown edit to use the prose route. Unknown profile names also take the full route. This conservative boundary can be widened in a separately reviewed policy change. A map or workflow edit cannot use its own proposed rules to avoid verification.

The required `add-in`, `python` and `handbook` check names stay present. For a prose change, `python` confirms the project-map check, the handbook job checks content and links, and `add-in` records the successful scope decision without starting a Windows build. The installer likewise reports the scope decision without packaging. A failed or missing classification blocks the required result. Full verification requires the actual build and numerical jobs as well as their summaries; an omitted job cannot satisfy it. Explicit campaign checks select the full suite and add their own requirements. Feature branches run verification through their pull requests; pushes to main and integration branches also run verification. Release tags and manual installer builds always package the application.

### Independent review

An independent repository owner, member or collaborator can approve the current head through GitHub's ordinary review interface. The author cannot approve their own contribution, bot approvals do not count as human review, and outstanding change requests remain blocking. Bring the branch up to date with its target and obtain another approval after changing the reviewed head. Any additional reviewer or evidence requirement of an affected campaign still applies.

As an alternative, the maintainer may explicitly authorize an independent agent review and publish its evidence receipt for the exact base and head. That receipt records the actual review and checks and attests to the maintainer's authorization. Contributors are not required to use an AI provider, spend review credits, run campaign commands or provide an agent receipt when a qualified human approves. If no independent reviewer is available, review remains pending; exhausted AI quota is neither a code failure nor approval.

Repository automation performs deterministic classification and reporting. PR events, review events and `/campaign-check` refreshes do not launch agents or request paid reviews. Agent execution requires a separate maintainer-authorized request. The reporter runs from trusted main and never checks out or executes candidate code; unprivileged event jobs only wake it. Main remains protected by the existing required checks and PR rules.

## Optional AI-assisted development

AI is used for implementation, architectural analysis, engineering investigations, experimental analysis, documentation and independent review. Beyond individual coding tasks, autonomous agents pursue longer-running objectives by formulating hypotheses, implementing diagnostics, running experiments, analysing evidence and iterating within defined boundaries.

### Project-specific instructions and skills

[AGENTS.md](AGENTS.md) provides operational guidance for coding agents. The repository also contains reusable skills in [`.agents/skills/`](.agents/skills/):

| Skill | Purpose |
| --- | --- |
| [create-campaign](.agents/skills/create-campaign/SKILL.md) | Establish or adopt a sustained investigation with ownership, acceptance criteria, checkpoints, reporting and review |
| [audit-campaign](.agents/skills/audit-campaign/SKILL.md) | Reassess engineering direction, architecture, delivery and agent context cost |
| [find-tool](.agents/skills/find-tool/SKILL.md) | Locate reusable diagnostics and verification tools instead of recreating them |
| [generator-addin-parity](.agents/skills/generator-addin-parity/SKILL.md) | Integrate verified generator improvements into the supported add-in and establish parity |
| [mochi-campaign-realignment](.agents/skills/mochi-campaign-realignment/SKILL.md) | Recover the reference-vehicle investigation's current objective, evidence and next action |
| [review-campaign-merge](.agents/skills/review-campaign-merge/SKILL.md) | Coordinate independent review, corrections and verified integration |

Skill discovery and execution depend on the agent environment; agents can also read the relevant skill directly. Humans are not expected to invoke them.

### Autonomous engineering campaigns

Campaigns are designed specifically to organize sustained autonomous AI work. Iterative engineering investigations can involve many diagnostic implementations, simulations, comparisons and rejected hypotheses. Agents can automate much of this cycle, allowing human effort to focus on defining meaningful objectives, supplying physical references and evaluating important decisions.

Campaigns preserve objectives, acceptance criteria, checkpoints, evidence references, accepted findings, rejected approaches and next actions outside individual agent conversations. This allows subsequent sessions to recover relevant state without reconstructing the entire history or repeating unsuccessful experiments. Focused evidence retrieval and campaign audits help reduce redundant context acquisition and execution. The accumulated knowledge remains useful to humans independently of the AI runtime.

Autonomous execution does not guarantee correctness. Campaigns deliver independently reviewable milestones, grouping implementation, tests and decision evidence around an acceptance question. The implementing agent should not be the sole authority determining correctness. Verified experimental behaviour must reach the supported application where applicable.

### What a fresh checkout includes — and what it doesn't

**The public repository contains the campaign framework, objectives, checkpoints, reusable tools and selected findings. It is not a copy of the original development workstation.**

Some investigations depend on CAD files, simulation recordings, physical measurements or licensed software that are held locally. Personal AI sessions and their goal prompts are not included either. You can use the published code and investigation history, but reproducing a particular experiment may require your own inputs and tools. These limitations do not affect ordinary contributions that can be tested using the public source and fixtures.

### Continuing or contributing to an existing campaign

Campaigns keep their working state in repository files, so an agent in a new checkout can pick up the published objectives, checkpoints and findings without access to earlier conversations. You don't need to create a new campaign just because you're using another machine.

Before choosing one, check whether you have the inputs needed to run it. **Mochi is the main exception today:** its investigation history is available, but most hands-on verification remains out of reach for outside contributors until the portable benchmark ([#51](https://github.com/mcneds/BeamNG.cad/issues/51)) and supporting physical data ([#52](https://github.com/mcneds/BeamNG.cad/issues/52)) are published. There are still ways to contribute to its documentation, code and independent analytical work, but the published checkpoint alone cannot reproduce its native driving tests.

For an existing campaign with accessible inputs:

1. Clone the repository, set up the needed tools and choose an area from the [campaign directory](tools/campaigns/areas/).
2. Read its checkpoint and procedure, then give your agent a goal that can be tested with the resources you actually have.
3. Run the existing resume workflow, investigate the question and record the evidence for any new findings.
4. Propose changes through a pull request; coordinate edits to shared campaign records so different investigations do not overwrite each other's progress.

For example, you could start with:

> Look through the registered campaigns and find an open question that can be investigated using this checkout and the tools available here. Explain what you would test, what evidence would count as success, and which inputs are missing before starting the work.

Human contributors can use the same published findings as references and submit ordinary pull requests without using an agent or managing a campaign.

### Creating a new campaign

For a sustained engineering objective not adequately covered by an existing area, direct your agent to use the [create-campaign skill](.agents/skills/create-campaign/SKILL.md). The skill guides inspection of existing areas, definition of an independently verifiable first milestone, ownership and shared paths, checkpoint creation, verification requirements, reporting and review configuration.

An illustrative starting prompt:

> Use the project's create-campaign skill to establish an investigation into generated suspension compliance. Review existing campaigns first, identify available reference data and establish an independently verifiable first milestone.

The contributor supplies the goal prompt and agent execution arrangements; the repository supplies the shared procedures and persistent campaign state. The [campaign operations guide](tools/campaigns/README.md) documents manifests, worktrees, resume commands and publication. The [audit-campaign skill](.agents/skills/audit-campaign/SKILL.md) supports reassessment of direction, evidence and context cost. Individual fixes and features do not require new campaigns.

Existing campaign reports and private dashboards summarize engineering evidence for human readers. Contributors may configure their own reporting with their own evidence; access to the original developer's dashboards is not required. The public roadmap tracks outstanding deliverables, while campaigns preserve detailed investigations and decisions. A resolved investigation can identify a remaining modelling limitation rather than establish successful qualification.

Campaigns are optional. Human contributors can implement features, investigate problems and submit conventional pull requests without creating, resuming or operating campaigns. They may consult campaign findings when useful.

## Licensing and external engineering data

Original BeamNG.cad software is licensed under GPL-3.0-or-later with the project's host-linking exception. See [LICENSE](LICENSE), [LICENSE-EXCEPTION.txt](LICENSE-EXCEPTION.txt) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

CAD models, physical measurements, calibration datasets, documentation prose and other non-software assets may have separate ownership and licensing conditions. Only contribute material you have permission to publish. Inclusion of reference vehicle material does not automatically grant redistribution rights.
