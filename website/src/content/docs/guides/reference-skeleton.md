---
title: "Use the reference skeleton"
description: "Locate example components and requested hardpoints without assigning example coordinates to your vehicle."
sidebar:
  order: 3
---

FL/FR and RL/RR mean front/rear **vehicle** left/right while seated facing
forward. BeamNG defines left as +X, forward as −Y and up as +Z
([coordinate reference](https://documentation.beamng.com/modding/vehicle/sections/refnodes/)).
The front view therefore shows vehicle left on the screen's right. Choose
**Rear (looking forward)** for left-on-left, or **Top (forward up)** for a plan
view. The front three-quarter view looks down from above; changing view never
swaps role names or assignments.

Open **Joints** to see the guide above the editor, or use
**Locate on reference skeleton** beside the CAD assignment's role picker. The
searchable request list includes the applied configuration's hardpoints and
their assignment/review status. Selecting a request shows its labelled example
point. Browsing the reference does not change the assignment.

- Select a part to highlight its visible CAD mesh in blue on the test car.
- Select a hardpoint request to show its orange marker and label. Wheel
  axes use two declared points. Separate housing/panel mounts appear as separate
  points. The guide is illustrative; capture the corresponding point on your CAD.
- Right-drag to orbit or use the mouse wheel to zoom. Use **View** for camera
  presets and **Focus part**, **Fit view** to frame the current selection, and
  **Details** for the legend and example coordinates. Drag the divider to
  resize the guide.
- The guide includes the primary trailing-arm, rear-wishbone,
  trailing-arm/radius-rod/toe-link, and chassis-ball rear layouts. The
  chassis-ball example uses native exports of the synthetic CAD fixture.
  If the drivetrain differs from the matching example, the guide shows the
  frame and suspension only. Unsupported suspension layouts show an empty guide.
  A request marked **not located** has no coordinates in the example
  assembly. For example, capture the engine bearing axis or a separate caliper
  mount from your own CAD when the guide has no marker.

![Reference skeleton with the rear-left trailing-arm pivot highlighted](/assets/reference-skeleton.png)

This is a read-only synthetic reference, not a view of your generated vehicle or
a hardpoint assignment tool. Markers describe attachment definitions, not every
generated simulation node. It loads local illustration assets without launching
BeamNG, Python or another SolidWorks document.

The component window separates **CAD assignment**, **Appearance**, **Physical
properties**, and **Hull preview** under Components. **Build** groups export and generation; **Verify** contains package checks. The docked task area retains the latest result and provides **Stop** while working. Expand **Details** for logs.
