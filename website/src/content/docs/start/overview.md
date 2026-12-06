---
title: "What is beamng.cad?"
description: "What is beamng.cad? — beamng.cad documentation."
sidebar:
  order: 1
---

BeamNG.cad brings a saved SolidWorks assembly into BeamNG, runs tests against the generated vehicle, and makes the results available to other programs. The COM add-in is where you select CAD bodies, review joints and define the vehicle project.

[Follow a build through the pipeline](/concepts/pipeline/) to see how SolidWorks capture, build and test tools, and the BeamNG runtime work together. The CAD project records which bodies belong together. The physical model defines their mass and constraints. Appearance meshes follow those physical owners in BeamNG.

## Choose your starting point

- **A frame:** follow [Frame preparation](/guides/frame/) to capture geometry, inspect a hull, review fixtures and calibrate a generation.
- **A complete CAD vehicle:** follow [Set up your first CAD vehicle](/start/first-vehicle/), beginning with ownership and a reviewed inventory.
- **A different appearance on existing physics:** read [Appearance and templates](/guides/appearance/). This tests the retained physics, even when every visible mesh changes.
- **Development:** start with [Architecture and source layout](/contributors/development/).

## Before you start

Read [Capabilities and limitations](/start/capabilities/), install the [prerequisites](/start/install/), and configure [Settings](/start/settings/).

Generation, successful recording, and physical qualification are separate outcomes. A ZIP that loads in BeamNG is an important checkpoint, but it does not establish real material, handling or crash accuracy.

