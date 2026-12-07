# BeamNG.cad

BeamNG.cad is an engineering suite for bringing a vehicle from SolidWorks into BeamNG.drive, running repeatable tests, and using the results in other programs. Start with a saved assembly and configuration. The pipeline captures the bodies and joints, builds a calibrated frame and vehicle package, and records how that revision behaves in the simulator.

[Download the Windows x64 installer](https://github.com/mcneds/BeamNG.cad/releases/latest) · [Read the handbook](https://beamng-cad.mcneds.dev/) · [Set up a first CAD vehicle](website/src/content/docs/start/first-vehicle.mdx) · [Contact and support](#contact-and-support)

The download follows the published release marked as latest. Newer work from `main`, pull requests and manual builds is available separately as **development artifacts** in the [Windows installer workflow](https://github.com/mcneds/BeamNG.cad/actions/workflows/installer.yml). See [installation and channel switching](website/src/content/docs/start/install.md) before trying a development build; it installs as **BeamNG.cad Development** and cannot coexist with the release channel.

**SolidWorks compatibility:** SolidWorks 2023 is the only tested major version. Other major versions are untested and may encounter instability, API incompatibilities or unsupported behaviour; they are not known to be incompatible simply because they are untested. The exact tested service pack is not recorded. Check the [compatibility matrix and release policy](website/src/content/docs/reference/solidworks-compatibility.md) and the selected release's notes before installing.

## Motivation and project objective

Student engineering teams such as Baja SAE and Formula Student face high member turnover, limited testing time and difficulty maintaining specialized simulation expertise across competition seasons.

Teams may only have an operational vehicle a few weeks before competition, leaving little time for setup optimization and driver training. Exploring the vehicle's limits during this period risks damaging components and reducing physical testing time.

BeamNG.cad aims to minimize the time between a CAD design change and a usable vehicle simulation, reduce the specialist knowledge required to maintain models, and give drivers more opportunities to become familiar with their vehicle and explore its limits without risking physical hardware.

## Modelling philosophy and scope

The objective is to rapidly generate a computationally efficient vehicle model that drives, responds to loading and approaches its physical limits similarly to its real-world counterpart. Where practical, this extends to reproducing the onset of structural failure rather than detailed post-failure fracture and deformation.

BeamNG.cad is not intended to replace Ansys or rFpro. It provides a complementary workflow focused on rapid design iteration, accessible vehicle dynamics evaluation and repeatable engineering tests.

Model generation incorporates physical component properties and calibration inputs. The underlying modelling methods are developed through comparisons against mathematical models and real-world measurements. Future development aims to extend validation to independently recorded vehicle telemetry, physical test replay and measurement-informed calibration of user-generated vehicles.

## Development roadmap

[View the public development project](https://github.com/users/mcneds/projects/2/views/2) for planned features, ongoing development, known limitations and contribution opportunities.

## Video demonstration

[![BeamNG.cad video demonstration](https://img.youtube.com/vi/mFo8XPw4LAk/hqdefault.jpg)](https://youtu.be/mFo8XPw4LAk)

[▶ Watch video on YouTube](https://youtu.be/mFo8XPw4LAk)

## How the three layers work together

| Layer | What it does | What the next step receives |
| --- | --- | --- |
| SolidWorks COM add-in | Captures selected bodies, materials, hardpoints and mates in the active assembly configuration. A companion assembly provides a working copy for references and mate authoring. | A saved vehicle project and a geometry and material snapshot. |
| Headless build and test API | Uses captured inputs to build a package, schedule a scenario or run a parameter sweep. Operations that need a new CAD selection return to the add-in. | A job ID and receipts identifying the inputs, archive and manifest. |
| BeamNG runtime | Loads the vehicle, runs the scenario and records the response of the vehicle instance. | A run result with measured channels and the identity of the tested revision. |

For example, a script can submit several final-drive ratios from one capture, poll the job, and retrieve metrics and telemetry file references for analysis in MATLAB or Python. The published API reference describes the development interface, including `sweep.run`, `job.status` and `test.result`. Check the operation and required runtime against the build you use. [Automation API and worked examples](https://beamng-cad.mcneds.dev/reference/automation-api/)

The vehicle data has a separate division of responsibility. The **CAD project** owns selections, materials and joint references. The **physical model** owns nodes, beams, masses, constraints and powertrain. **Appearance** owns the visible meshes and their bindings. You can package a new appearance against reviewed physics or change a physical input and regenerate the affected model. [Pipeline guide](website/src/content/docs/concepts/pipeline.mdx) · [Appearance guide](website/src/content/docs/guides/appearance.mdx)

## Use the suite

1. **Install and open a project.** The Windows installer registers the add-in and offers an optional offline handbook. Enable the add-in in 64-bit SolidWorks, then open the saved assembly and configuration you want to test. [Installation and prerequisites](website/src/content/docs/start/install.md)
2. **Set up the model.** On the current main branch, open **Project → Vehicle layout and project tools...**. Choose the suspension on **Layout**, review missing owners and hardpoints in **CAD checklist**, and use **Open driveline** to edit the torque path. **Physics import** and **Companion** handle template reuse and working-copy creation. [Vehicle setup](website/src/content/docs/guides/components.mdx) · [Companion assembly](website/src/content/docs/guides/companion.mdx)
3. **Build and verify a revision.** Approve the frame orientation and fixtures, calibrate the frame, and generate the vehicle. Check archive spawn, run the first vehicle pilot, then review scenario results against the same manifest. A successful spawn establishes that the package loads. Physical qualification requires evidence for the specific response under test. [Calibration](website/src/content/docs/guides/calibration.mdx) · [Verification](website/src/content/docs/guides/verification.mdx) · [Files and receipts](website/src/content/docs/reference/files.md)

## Handbook and evidence

Use the [capabilities guide](https://beamng-cad.mcneds.dev/start/capabilities/) for supported workflows and qualification limits. For current Mochi verification work, the [campaign checkpoint](tools/mochi_campaign/checkpoint.json) and [engineering findings](tools/mochi_campaign/key-insights.md) connect each decision to its fixture and evidence.

The handbook in development groups first-vehicle setup into a guided workflow. Its expandable button reference shows the parent WinForms menu and links the underlying API operation where one exists. Reviewed examples pair the compiled 4WD graph with its selected-port inspector, show the front-left hub in the shared 3D viewport, and capture the actual SolidWorks Mate PropertyManager with both selected faces. The documentation campaign tracks source and fixture fingerprints so a changed control or scene can be reviewed again.

## Develop and verify

Build the Windows add-in from the repository root with COM registration disabled. It targets .NET Framework 4.7.2. For native checks, use the fixtures and applications listed in the [testing guide](website/src/content/docs/contributors/testing.md).

```powershell
dotnet build beamng.cad.slnx -c Debug -p:XCadRegDll=false
powershell -NoProfile -STA -ExecutionPolicy Bypass -File tools/Test-All.ps1
```

The handbook uses Astro Starlight. From `website/`, run `npm ci` and `npm run dev` for local editing. Run `npm run build` and `npm run preview` to check the production site and search. Keep the reviewed extracts and vendored calibration sources in the checkout. To inspect what a source export includes, run `python tools/prepare-github.py` from the repository root. [Website setup](website/README.md) · [Documentation maintenance](website/src/content/docs/contributors/documentation.md)

The [architecture map](ARCHITECTURE.md) identifies source owners and packaged dependencies. The [campaign workflow](tools/campaigns/README.md) explains how verified changes reach main through independent review.

## Contributing

Contributions through conventional and AI-assisted development are welcome. See the [Contributor Guide](CONTRIBUTING.md) for development setup, engineering verification, pull requests and optional campaign workflows, and the [architecture map](ARCHITECTURE.md) for implementation boundaries.

## Contact and support

For technical questions, bugs, feature requests and feedback, please use [GitHub Issues](https://github.com/mcneds/BeamNG.cad/issues). Check existing issues first and avoid posting private or restricted engineering data.

For private enquiries, potential collaborations, sponsorship or matters involving non-public engineering data, contact me through the [contact form on my personal website](https://kuemmerle.dev/contact/).

## License

Copyright (C) 2026 mcneds and BeamNG.cad contributors.

Original BeamNG.cad software is licensed under **GPL-3.0-or-later**, with the [BeamNG.cad host-linking exception](LICENSE-EXCEPTION.txt) for SOLIDWORKS and BeamNG.drive. You may redistribute and modify the software under GNU GPL version 3 or, at your option, any later version. See the complete [GNU GPLv3 text](LICENSE) and [third-party notices](THIRD-PARTY-NOTICES.md). The software is provided without warranty as described in the GPL.

This grant covers the original software implementation, including C#, Python, Lua and PowerShell source, documentation-site code, software configuration, build tooling and project-authored calibration/wizard code. Existing third-party licenses remain authoritative; the host exception applies only to original BeamNG.cad code.

**Software only:** CAD models, meshes, vehicle/calibration datasets, screenshots, renders, other non-software assets and documentation prose are excluded from this grant unless separately licensed by their rights holder. The Mochi team retains its separate rights to the model and derived materials. Their inclusion in this repository or documentation does not grant additional reuse permissions.

Generated vehicle geometry does not automatically become GPL because this software produced it. Copied project software included in a generated package, such as Lua runtime controllers, remains GPL with the applicable host exception; retain those notices and comply with the software license when redistributing it.
