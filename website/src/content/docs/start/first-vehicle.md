---
title: "Your first CAD vehicle"
description: "Take a saved assembly through ownership review, frame calibration, packaging and its first BeamNG checks."
sidebar:
  order: 5
---

Start with the assembly and configuration you intend to simulate. Save a separate vehicle project if you already have an appearance trial. A mesh swap keeps the donor vehicle's physics. To test your assembly's physics, start with its CAD bodies, materials and joint references. See [installation](/start/install/) and [settings](/start/settings/) for the prerequisites.

Use **Project** to see which CAD assembly and vehicle project are open. After creating a companion, use the [project links](/guides/companion/#find-the-files-you-are-editing) to switch between the source and working copy.

## Review the CAD inventory

Save the frame selection and assign each physical body to one owner. An arm that moves relative to an upright needs its own group. Include the wheel, steering, driveline and suspension groups required by your vehicle layout. For a sheet that contributes mass, review its thickness and material. For a massless appearance skin, identify the physical parent it follows. See [component assignments and materials](/guides/components/).

Run **Refresh tagged CAD** and read the inventory saved beside the vehicle project. Resolve missing required roles, duplicate ownership, unresolved references and material errors before continuing. Keep the referenced export directories. The first checkpoint is a list of physical owners you can trace back to the saved assembly.

## Confirm joints and mounts

Bind the required hardpoints to CAD references and review the native mates, or import a reviewed template definition and check its bindings against this assembly. Confirm pivot centres, wheel axes, spring and damper endpoints, and travel against the actual mechanism. Check driveline ratios and torque direction against the intended drivetrain. A display mesh alone cannot supply these measurements. See [joints and fasteners](/guides/joints/) and [driveline inputs](/guides/shafts/).

Run **Check definition** and resolve missing or incompatible inputs. The reviewed mounting plan supplies the frame attachment locations used during preparation.

## Prepare and calibrate the frame

Prepare the assigned frame with its current materials and mounting plan. Inspect the hull against the CAD, then review orientation, fixed nodes, load nodes and load directions. Approve the fixtures before calibrating. The calibration report compares the generated graph with the CAD-derived reference. Once the geometry and numerical checks pass, package the calibrated frame. See [frame calibration](/guides/calibration/).

## Generate the vehicle package

Generate the full vehicle from the calibrated frame, component exports and reviewed joint definition. Keep the completed build directory. Its `static_frame_build.json` receipt identifies the ZIP and its `manifest.json` identifies the vehicle used by the verifier. If the build reports changed frame geometry, material or mount inputs, prepare and calibrate the updated frame before regenerating. See [project files and build receipts](/reference/files/).

## Verify the generated revision

Use **Check archive spawn** to confirm the completed ZIP loads with the expected nodes and powertrain devices. Run the [first vehicle pilot](/guides/verification/#first-vehicle-pilot) against that build's manifest. Inspect how the wheels rest, how the suspension moves and what the captures show. If a check fails, keep the evidence with that revision.

After the pilot passes, run **Verify scenarios** for the repeated driving checks. Read the acceptance result and its manual review items before installing the reviewed package. See [verification](/guides/verification/) and [package installation](/guides/install-package/).
