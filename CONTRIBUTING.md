# Contributing to BeamNG.cad

Contributions are welcome from software developers, engineers, student engineering teams, researchers and users. Contributions can include software implementation, physical modelling, experimental verification, CAD workflows, usability improvements, documentation and practical feedback. Neither AI usage nor participation in engineering campaigns is required.

For a first contribution, clone the [public repository](https://github.com/mcneds/BeamNG.cad), find the workflow in the [architecture map](ARCHITECTURE.md), then follow the [public joint-fixture walkthrough](https://beamng-cad.mcneds.dev/contributors/development/#first-portable-check). It covers setup, tracing a real implementation, running focused tests and choosing follow-up verification with just Git and Python.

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

Start with the [architecture map](ARCHITECTURE.md) to locate the owner of the intended change and the [pipeline guide](https://beamng-cad.mcneds.dev/concepts/pipeline/) to understand the CAD-to-JBeam transformation. Follow the [command registration and build checks](ARCHITECTURE.md#engineering-contract-admission) when changing a public control. For a public operation, look up the entry point, owner and refusal coverage in the [engineering contract audit](tools/campaigns/areas/architecture/audit.md). Check the operation's supported host and inputs in the [automation reference](https://beamng-cad.mcneds.dev/reference/automation-api/).

The [project map](PROJECT_MAP.md) lists registered paths, packaging roles and responsibilities. Edit its canonical [JSON source](project-map.json) when a new tracked file needs a rule; the most specific file or directory rule wins. Regenerate the Markdown reference and check tracked-file coverage with:

```powershell
python -m pip install -r tools/requirements-project-map.txt
python tools/generate-project-map.py
python tools/check-project-map.py
```

The checker uses the Git index, so stage new files before checking their coverage. CI checks the committed reference without rewriting it. Verification profiles are separate from packaging roles. CI and the trusted policy reporter read the base revision's map; changes to a PR's map cannot reduce that PR's checks. See the [review requirements](#pull-requests-and-review) below.

## Development environment

### Windows add-in

Use Windows, the .NET 10 SDK used by CI, and Python 3.11 or newer. The target is .NET Framework 4.7.2. Run `dotnet --version` from the repository root to check which SDK the shell selects. If MSBuild reports `MSB4068` on the `<Solution>` element, check for an older SDK on your path. The build restores packages from NuGet. The build uses Python for action generation and compiled engineering contract admission.

```powershell
python -m pip install -r tools/requirements-project-map.txt
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false -p:BeamNGPushOnBuild=false
```

Run these commands from the repository root with the intended Python environment active, or pass its executable using `-p:ActionGeneratorPython=PATH`. The build can run with SolidWorks and BeamNG absent. CI also installs .NET 8 for managed fixture checks. See the [installation prerequisites](https://beamng-cad.mcneds.dev/start/install/) for native use and the [testing guide](https://beamng-cad.mcneds.dev/contributors/testing/) for verification.

See [when to publish a release](installer/README.md#when-to-publish-a-release) for release timing, version scope and readiness checks; the same guide covers development artifacts, build provenance, channel switching and required release notes.

### Engineering and numerical development

Much of the engineering implementation and verification tooling is written in Python. Mathematical models, geometry processing, numerical analysis and saved fixtures can often be developed offline. Use the existing subsystem toolchain and vendored [calibration and vehicle kinematics implementations](dependencies/cad-calibration/) rather than creating parallel implementations without justification.

Use the [portable development workflow](tools/api_campaign/portable-development.md) to inspect, validate, relocate and edit captured vehicle inputs, then generate packages through the production worker with SolidWorks and BeamNG closed. The guide identifies the required capture contents, supported edits and verification boundaries.

### Simulation development

Native verification requires an appropriate BeamNG environment. BeamNG.tech and BeamNGpy are optional development tools, not dependencies of the distributed add-in, generated vehicles or supported BeamNG.drive runtime. Use isolated profiles and output directories. See [native testing](tools/mochi_campaign/native-testing.md) and [vehicle verification](https://beamng-cad.mcneds.dev/guides/verification/).

### Handbook development

The Astro Starlight handbook can be developed independently of SolidWorks and BeamNG. Use [website setup](website/README.md) for the Node version, dependency installation, production build and browser tests. Follow [documentation maintenance](https://beamng-cad.mcneds.dev/contributors/documentation/) when changing implementation-sensitive statements or visuals.

### Development storage

Experiments can generate large geometry exports, recordings and intermediate packages. On Windows, when a development root is configured, initialize an isolated run directory:

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName my-development-task
```

Keep generated builds, raw experimental data and application profiles outside tracked source files. Preserve source CAD, saved projects and existing evidence. Follow the storage and ownership guidance in [ARCHITECTURE.md](ARCHITECTURE.md) and the relevant test procedure.

## Conventional development workflow

1. Identify the intended user action, engineering operation or physical response. Locate its implementation owner through the architecture map and trace its inputs and outputs.
2. Use existing engineering types, registration mechanisms and operation contracts. Extend the responsible abstraction when necessary instead of introducing unrelated parallel workflows.
3. Develop a focused change on a branch from current upstream `main`. Use a branch in your fork if you lack push access. Run the relevant baseline checks before editing and rerun them after the change.
4. Integrate verified experimental improvements into the supported production workflow where applicable. A successful experimental script alone does not establish that the normal application implements the same behaviour.
5. Review the diff, push the branch and open a pull request targeting upstream `main`. Include the exact fixture and commands, observed results and any unavailable checks. See [pull requests and review](#pull-requests-and-review) for the required checks and how to obtain approval.

Humans need not use AI, invoke agent skills, operate the campaign CLI, maintain agent checkpoints or configure autonomous development environments. Repository-wide checks may still apply to the files changed.

## Engineering verification

Verification depends on the claim being made. Automated software tests establish implementation behaviour; mathematical verification establishes agreement with a defined reference; native tests establish behaviour in the actual application; simulation comparisons establish agreement between numerical configurations; physical validation establishes agreement with measured hardware under comparable conditions. These are complementary, not interchangeable.

### Mathematical and numerical methods

The [Understanding the math handbook](https://beamng-cad.mcneds.dev/math/) connects each method to its equations, selection rationale, implementation and verification. It identifies where the method runs and where it serves as an independent reference for the generated JBeam vehicle.

| Method | Purpose | General technical reference | BeamNG.cad handbook |
| --- | --- | --- | --- |
| CGAL Alpha Wrapping | Watertight geometry for frame discretization | [CGAL Alpha Wrap documentation](https://doc.cgal.org/latest/Alpha_wrap_3/index.html) | [Frame discretization](https://beamng-cad.mcneds.dev/math/methods/alpha-wrapping/) |
| 3D Timoshenko beam elements | Structural stiffness, bending, shear and torsion | [TU Delft — Timoshenko beam theory](https://interactivetextbooks.citg.tudelft.nl/computational-modelling/structural_linear/timoshenko_md.html) | [Structural reference model](https://beamng-cad.mcneds.dev/math/methods/timoshenko/) |
| Constant-strain triangular membrane elements | In-plane stiffness of welded sheets | [ETH — triangular membrane elements](https://ethz.ch/content/dam/ethz/special-interest/baug/ibk/structural-mechanics-dam/education/femI/Lecture_6_ch.pdf) | [Welded sheet representation](https://beamng-cad.mcneds.dev/math/methods/cst-membrane/) |
| MITC3+ triangular shell elements | Alternative sheet representation including bending | [Lee, Lee and Bathe — MITC3+](https://web.mit.edu/kjb/www/Principal_Publications/The_MITC3%2B_shell_element_and_its_performance.pdf) | [Shell representation](https://beamng-cad.mcneds.dev/math/methods/mitc3-shell/) |
| Static condensation | Reduction of internal sheet degrees of freedom to frame connections | [MFEM — static condensation](https://docs.mfem.org/4.8/classmfem_1_1StaticCondensation.html) | [Structural model reduction](https://beamng-cad.mcneds.dev/math/solvers/static-condensation/) |
| Structural modal analysis | Natural frequencies and vibration modes | [Sandia — explicit dynamics and stability](https://www.sandia.gov/files/sierra/SM_Theory_5_30/main/dynamics.html) | [Frame calibration](https://beamng-cad.mcneds.dev/math/solvers/modal-analysis/) |
| CAD-derived reduced-order multibody dynamics | Suspension geometry, body motion, wheel hop and spin | [MIT — multibody dynamics](https://underactuated.mit.edu/multibody.html) | [Vehicle dynamics reference](https://beamng-cad.mcneds.dev/math/solvers/reduced-vehicle/) |
| Principle of virtual work | Effective gravitational loading through suspension motion | [MIT — generalized forces](https://underactuated.mit.edu/multibody.html) | [Suspension loading](https://beamng-cad.mcneds.dev/math/methods/virtual-work/) |
| Kinetic-energy-based inertia reduction | Effective suspension inertia from component motion | [MIT — generalized kinetic energy](https://underactuated.mit.edu/multibody.html) | [Effective suspension inertia](https://beamng-cad.mcneds.dev/math/methods/kinetic-energy/) |
| Modified Pacejka-type tire force law | Combined-slip saturation with separate longitudinal and lateral stiffness | [Pacejka and Bakker — Magic Formula](https://doi.org/10.1080/00423119208969994) | [Tire force representation](https://beamng-cad.mcneds.dev/math/methods/compact-tire/) |
| Tabulated empirical tire force model | Interpolation of characterized forces across slip, speed and normal load | [BeamNG.cad characterization protocol](tools/mochi_campaign/tire_protocol.json) | [Tire characterization](https://beamng-cad.mcneds.dev/math/methods/tabulated-tire/) |
| Parallel axis theorem | Combined component mass properties and vehicle inertia | [MIT — inertia tensor](https://ocw.mit.edu/courses/16-07-dynamics-fall-2009/dd277ec654440f4c2b5b07d6c286c3fd_MIT16_07F09_Lec26.pdf) | [Component mass and inertia](https://beamng-cad.mcneds.dev/math/methods/parallel-axis/) |

A model can agree with its mathematical reference and still differ from a real vehicle. In particular, tire properties measured *inside BeamNG* are useful for understanding BeamNG's tire behaviour, but they are not physical tire measurements.

### Reference vehicle: Mochi

[Mochi](https://beamng-cad.mcneds.dev/reference/mochi/) is the UBC Baja SAE vehicle used to develop and test BeamNG.cad's physical modelling.

**Most Mochi verification requires a vehicle model and test data outside the public repository.** Read the [verification procedure](tools/mochi_campaign/README.md), [findings](tools/mochi_campaign/key-insights.md) and [open questions](tools/mochi_campaign/open-problems.json) for published results.

The [driving comparison protocol](tools/mochi_campaign/protocol.json) defines numerical tolerances for comparing the generated model against an independent reduced-order simulation. The [Mochi evidence reference](https://beamng-cad.mcneds.dev/reference/mochi/) identifies the configuration and explains which comparisons use measured hardware.

### Developing with public vehicle data

Use the [portable synthetic benchmark](tools/benchmarks/README.md) as a
complete engineering fixture for application logic, configuration and API
development, as well as geometry, mass properties, calibration and vehicle
generation tests. Inspect and regenerate its captured inputs without SolidWorks,
BeamNG or private vehicle data. Use the existing isolated application tests for
controls that do not require a live CAD host; integration of the complete capture
with representative editor workflows is tracked in
[#105](https://github.com/mcneds/BeamNG.cad/issues/105). Its pinned
receipt includes a second build from relocated inputs and keeps the source
mass separate from the generator's added numerical support mass. The
[handbook reference](https://beamng-cad.mcneds.dev/reference/vehicle-benchmarks/)
explains the checks and limits.

Roadster simulation response characterization is tracked in
[#103](https://github.com/mcneds/BeamNG.cad/issues/103). Physical accuracy still
needs configuration-matched measurements; [#51](https://github.com/mcneds/BeamNG.cad/issues/51)
retains the physical benchmark objective and [#52](https://github.com/mcneds/BeamNG.cad/issues/52)
tracks Mochi's physical evidence gaps. The synthetic assets have a separate
distribution grant. Team SolidWorks files and unapproved Mochi records remain
excluded from public contributions.

### Physical data and demonstrating an improvement

A proposed physical modelling improvement must be evaluated against an appropriate, independently supported reference. A visually convincing simulation or reduced error against a selected numerical reference alone does not establish improved physical accuracy.

Physical reference data should identify the vehicle and configuration, relevant geometry and mass properties, component specifications, operating and loading conditions, instrumentation and calibration, sampling and processing methods, repeatability, uncertainty and provenance. Supply the information relevant to the claimed behaviour; explicitly identify missing information that could materially affect the comparison. Design targets, estimated parameters, CAD-derived properties, manufacturer measurements and direct physical measurements must be distinguished.

To demonstrate an improvement, establish the baseline and acceptance criteria before evaluating the candidate; compare equivalent conditions using the same measurement methods; assess whether the change exceeds relevant uncertainty and normal variation; evaluate independent or held-out conditions where practical; and verify protected responses and numerical stability. Preserve implementation and input identities and report limitations. Do not tune against a test and then present that same test as independent validation.

When physical data are unavailable, mathematical verification, improved formulation or numerical stability may still justify a change, but physical accuracy remains unqualified. See the [handbook testing guide](https://beamng-cad.mcneds.dev/contributors/testing/) and [verification guide](https://beamng-cad.mcneds.dev/guides/verification/) for current procedures.

### Running tests

Start with focused checks appropriate to the subsystem. The [testing guide](https://beamng-cad.mcneds.dev/contributors/testing/) describes the combined Windows suite, isolated fixture setup, and separate native CAD and BeamNG procedures. Report the checks you actually ran and the verification still needed.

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
| Engineering implementation, test inputs, executable handbook content, packaging, policy, or any unclassified change | The checks above, plus the full Python regression suite, Windows add-in build and managed workspace fixtures, and Windows installer lifecycle verification |
| Mixed changes | The combined requirements of every affected path and campaign |

The prose route covers existing regular `.md` files in mapped root guides, the website overview and handbook content, with byte-for-byte unchanged frontmatter. New, removed or renamed files; mode or frontmatter changes; MDX, raw HTML and module statements; and unknown profiles take the full route. Map and workflow edits use the trusted base's requirements and cannot reduce their own checks.

`add-in`, `python` and `handbook` remain required check names. For prose changes, they confirm scope, project-map and handbook checks while omitting native, numerical and installer work. Failed or missing classification blocks acceptance; full verification requires the actual build and test jobs to pass. Explicit campaign checks select the full suite and add their requirements. Verification runs on PRs and pushes to main or integration branches. Release tags and manual installer builds always package the application.

### Independent review

An independent repository owner, member or collaborator can approve the current head through GitHub's ordinary review interface. The author cannot approve their own contribution, bot approvals do not count as human review, and outstanding change requests remain blocking. Bring the branch up to date with its target and obtain another approval after changing the reviewed head. Any additional reviewer or evidence requirement of an affected campaign still applies.

Alternatively, the maintainer may explicitly authorize an independent agent review and publish its review and check receipt for the exact base and head, including that authorization. A qualified human approval requires no AI provider, review credits, campaign commands or agent receipt. Review remains pending until an eligible reviewer approves, regardless of AI quota.

PR events, reviews and `/campaign-check` run deterministic checks and status reporting without launching agents or requesting paid reviews. Agent execution requires a separate maintainer-authorized request. The reporter executes only trusted main code. Required checks and PR protections remain in force.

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

If an agent cannot discover a skill, have it read the linked instructions directly.

### Autonomous engineering campaigns

Campaigns are designed specifically to organize sustained autonomous AI work. Iterative engineering investigations can involve many diagnostic implementations, simulations, comparisons and rejected hypotheses. Agents can automate much of this cycle, allowing human effort to focus on defining meaningful objectives, supplying physical references and evaluating important decisions.

Record objectives, acceptance criteria, checkpoints, evidence references, accepted findings, rejected approaches and next actions in the repository so another session can resume without repeating the investigation.

Deliver campaigns in independently reviewed milestones, grouping implementation, tests and decision evidence around one acceptance question. Use a reviewer independent of the implementing agent, and integrate verified experimental behaviour into the supported application where applicable.

### What a fresh checkout includes — and what it doesn't

**Public checkouts include the campaign framework, objectives, checkpoints, reusable tools and selected findings.**

Some investigations require local CAD files, recordings, physical measurements or licensed software. Personal AI sessions and goal prompts are not included. Check each procedure's inputs before choosing an investigation. Ordinary source and public-fixture contributions do not require the original workstation.

### Continuing or contributing to an existing campaign

Use the existing campaign when moving to another machine; its checkpoint and procedure hold the published state.

Check the procedure's required inputs before resuming. Some [Mochi checks](#reference-vehicle-mochi) need an existing generated package or recording. Fresh CAD capture needs the team's model. Documentation, public-fixture code and independent analytical work can use the published findings.

For an existing campaign with accessible inputs:

1. Clone the repository, set up the needed tools and choose an area from the [campaign directory](tools/campaigns/areas/).
2. Install `tools/requirements-project-map.txt` with pip and run `python tools/campaigns/campaign.py resume AREA`, substituting the registered area name. Read the returned checkpoint and its procedure before choosing a goal. A missing private receipt may limit reproducibility. Use published inputs for a new, separately scoped check.
3. Use the [campaign operations guide](tools/campaigns/README.md) to start an isolated slice for the chosen question. Each clone has its own local slice registry. The public manifest and checkpoint carry the shared scope and decisions.
4. Propose changes through a pull request; coordinate edits to shared campaign records so different investigations do not overwrite each other's progress.

For example, you could start with:

> Look through the registered campaigns and find an open question that can be investigated using this checkout and the tools available here. Explain what you would test, what evidence would count as success, and which inputs are missing before starting the work.

### Creating a new campaign

For a sustained engineering objective outside the existing areas, use the [create-campaign skill](.agents/skills/create-campaign/SKILL.md) to define the first milestone, ownership, checkpoint and verification requirements.

An illustrative starting prompt:

> Use the project's create-campaign skill to establish an investigation into generated suspension compliance. Review existing campaigns first, identify available reference data and establish an independently verifiable first milestone.

Supply the goal and arrange agent execution. Follow the [campaign operations guide](tools/campaigns/README.md) for manifests, worktrees, resume commands and publication; use [audit-campaign](.agents/skills/audit-campaign/SKILL.md) to reassess direction, evidence and context cost. Individual fixes and features do not require a campaign.

Private dashboards are optional. Record unresolved modelling limits as findings, and track remaining deliverables on the public roadmap; completing an investigation does not necessarily qualify the model.

## Licensing and external engineering data

Original BeamNG.cad software is licensed under GPL-3.0-or-later with the project's host-linking exception. See [LICENSE](LICENSE), [LICENSE-EXCEPTION.txt](LICENSE-EXCEPTION.txt) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

CAD models, physical measurements, calibration datasets, documentation prose and other non-software assets may have separate ownership and licensing conditions. Only contribute material you have permission to publish. Inclusion of reference vehicle material does not automatically grant redistribution rights.
