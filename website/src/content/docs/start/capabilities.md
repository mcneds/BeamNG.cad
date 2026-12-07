---
title: "Capabilities and limitations"
description: "Capabilities and limitations — beamng.cad documentation."
sidebar:
  order: 2
---

## SolidWorks host compatibility

**SolidWorks 2023 is the only tested major version; its exact service pack is unknown.** Other majors are untested and may have API or stability problems. See the [compatibility matrix and support policy](/reference/solidworks-compatibility/) for verification requirements.

## Available workflows

| Capability | Current boundary |
| --- | --- |
| Native frame preparation | Saved body/component selection, consistent coordinates, hull preview and fixture review |
| Frame calibration | Generation-specific CAD materials and an independent tubular-member reference |
| Component generation | Bulk and panel representations; explicit ownership and material inputs |
| Vehicle generation | Reviewed supported suspension layouts, wheels, steering and CVT drivetrains |
| Native joint authoring | Supported point, axis and compound constraints; unsupported motion is reported |
| Appearance revisions | Retain the complete packaged physical snapshot |
| Native verification | Separate frame, attachment and repeated driving checks |

Full-vehicle generation supports front double wishbones with the rear layouts
listed in [Supported templates](/reference/templates/). With MacPherson struts,
you can assign CAD groups and export their inventory. Generation stops at that stage.

## What CAD does not supply automatically

Check spring rates, damper curves, tire grip, bearing strength, drivetrain losses and bolt rupture independently of mesh geometry. Surface bodies need explicit thickness and density for mass; calibration needs captured mechanical properties. Validate handling and crash behaviour separately.

Check loaded ride height against the saved free-space suspension pose. Automatic preload uses a provisional support-load calculation. Replace example coordinates, stiffness targets and synthetic values with measured or justified inputs.

## Current qualification limits

- Actual-vehicle development has recorded alignment, drift and settling failures. It remains diagnostic unless its exact package has passing evidence for the intended scope.
- Angular stiffness fits and rest-state numerical stability checks do not certify large-deformation response or torsion-bar damage behaviour.
- Bulk/panel stiffness, fastener failure and tire construction retain provisional parameters.
- Ideal linkage checks do not predict tire forces or complete driving dynamics.
- The frame's external collision envelope is not an exact contact model of each tube.
- Multi-section shaft chains have offline checks, with native acceptance still a separate requirement.

Use [Verification](/guides/verification/) to interpret the receipts. The [selected milestones](/milestones/overview/) illustrate both successful corrections and unresolved limitations.

