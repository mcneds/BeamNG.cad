---
title: "Components and materials"
description: "Choose templates, tag CAD owners, assign sheet thickness and review component generation."
sidebar:
  order: 1
---

Open **Components** in the beamng.cad workspace. Assignments live beside the saved
assembly in `<assembly>.beamng-project.json`, including persistent CAD references,
configuration, body IDs, role tags, generation settings and mounting points.
Tagging does not require a completed frame package or a successful hull preview.

## Choose the template set first

In the docked workspace, open **Project → Vehicle layout and project tools...**.
Choose the tab for the work you need.

| Tab | What you can do |
| --- | --- |
| **Layout** | Choose front and rear suspension and click **Apply vehicle setup** to update the required CAD groups. Choose **Open driveline** to edit the torque path. |
| **CAD checklist** | Review missing assignments, duplicate roles and required hardpoints. |
| **Physics import** | Use **Import physics template** in an empty project to reuse a completed package. |
| **Companion** | Choose **Create companion copy...** to prepare a working assembly for reference geometry and mates. |

In the floating Components window, **Vehicle setup → Project files** also has the commands to start or open a project.

For a complete vehicle, choose front double wishbones and a supported rear
trailing-arm or double-wishbone layout. The MacPherson strut option lets you
assign CAD groups and export their inventory. Full-vehicle generation requires
front double wishbones. Choose **Open driveline** to define the torque path.
Supply the ratios, joints and hardpoints for your assembly and verify the
generated vehicle in BeamNG.

Changing a setup retains existing selections. Tags no longer requested appear as
**OUTSIDE CURRENT SETUP**. Revise them or change the setup before packaging.

## Tag the CAD groups

1. In **Components**, select the group for the part you want to assign and
   open **CAD assignment**. To add another group, click **New component**, choose its role, enter a name such as
   “Left side panel,” and click **Create new group**. For repeatable roles
   such as panels, the new group inherits the role and its initial geometry
   settings. In a full vehicle, the suspension template builds the moving
   links from their hardpoints. Those links replace the suspension groups'
   preview hulls. Bulk parts and panels use their generated geometry.
2. Select CAD bodies or faces and click **Set to selected**. A face means
   its entire owning body. Solid and surface bodies are supported. For a whole
   component or subassembly, use **Assign whole components**; selecting its edge
   or feature is sufficient for that explicit action.
3. Repeat for the checklist groups. Each body belongs to one assignment. Group
   meshes of one rigid part together; separate parts that need independent motion
   or breakaway. Multiple panels/accessories are allowed. Use **Use saved frame**
   for the calibrated frame.
4. To change an existing group's role, select its row, choose a value in **Role**, then
   click **Apply component changes**. Click **Show in SolidWorks** to select
   the group's assigned bodies in the assembly.
5. Click **Refresh tagged CAD** after assigning groups or changing CAD. This
   resolves saved selections, exports current geometry/materials, refreshes mounts
   and writes `<assembly>.beamng-project.json.inventory.json`.

The inventory contains template choices, missing/duplicate roles, ownership,
persistent references, mesh hashes, mass-input issues and planned associations.
It is the reusable handoff for iteration. Broken groups are reported without
reusing old exports. Tags do not assert that a hinge, shaft or connection has
been built or tested. Load a reviewed template definition for mechanism hardpoints,
include its mounting plan in fresh frame calibration, then regenerate the vehicle.

From the project root, set `$calibrationPython` to your configured interpreter and regenerate inventory offline from the last CAD exports:

```powershell
& $calibrationPython beamng.cad/FramePipeline/component_worker.py inventory --project '<assembly>.beamng-project.json' --output inventory.json
```

This command does not refresh SolidWorks. Use the UI refresh after CAD edits.
Missing groups are valid partial preparation, not vehicle qualification.
Geometry files stay in the configured build directory.

## Surface weight

For an assigned component, choose:

- **Use thickness + SolidWorks material**: enter **Surface thickness mm**. Mass
  uses native surface area, entered thickness and SolidWorks material density.
  Mass, center and inertia are fitted to positive node masses. Thickness
  contributes to inertia without modifying or thickening the CAD body.
- **Exclude surface mass**: surfaces add zero mass; solid bodies retain their
  native mass. A group with no positive mass cannot be a physical component.
  Select **Visual only**, choose its physical parent (and moving member when
  applicable), then choose **Exclude mass** and **Accept visual only with excluded mass**.
  It follows its parent's nodes with no independent collision or breakaway.
  Put mounts on the physical parent, or supply thickness for separate physics.

Thickness and density must be positive for weighted sheets. They may remain unset
while tagging; preview reports missing inputs. Export does not assign materials.
Component assignment permits sheets; frame calibration still requires solids.

Representation and mass policy are separate. A **Visual only** group can also carry
CAD or custom positive mass: that mass, COM and inertia are fitted into its physical
parent's nodes once. An infeasible fit is rejected. Excluded mass stays explicitly
labelled, and changed geometry/mass settings require renewed acknowledgement.

## Generation and mounting

**Estimate from CAD** suggests panel spacing or bulk alpha-wrap settings.
**Generate / preview** fits mass and displays that component's representation.
The planar panel method preserves projected openings and adds numerical depth locators.
Use a bulk representation for a strongly curved part. For a formed CAD sheet
that should detach at its fasteners, choose **Stiff detachable panel**. Hull visibility uses
retained temporary graphics; closing the window disposes them.

Mounting points retain CAD references and local offsets. Select a component entry,
then a vertex, point, circular edge, or two points for a midpoint. Use several
separated points for a fixed attachment. Connections join distinct component graphs;
each fastener has its own break group. Current calibrated-frame connections use
reported support patches on existing nodes. Dedicated short parent/child beam
pairs require adding parent nodes before fresh frame calibration.

Full vehicle templates distinguish **direct structural mounts** from **release
mounts** in the frame mounting plan. A direct joint uses existing structural
frame nodes. A release mount adds its short parent-node patch before calibration.
Changing either the position or representation requires a new frame graph and
calibration; changing a dropdown cannot silently alter a sealed frame artifact.
Hardpoints also need physical support in the CAD assembly. A successful linkage
solve by itself does not establish that a remote mounting point has a bracket
or frame member capable of carrying its loads.

Package the project's calibrated frame before **Package components**. The package
preserves frame provenance, geometry hashes and project identity. **Verify component
mounts** runs settle, load and release recordings in one owned BeamNG session,
respawning between recordings. Only changed files are staged; a reload during
recording fails the test. Successful tests retain compact measurements/images;
failed or explicitly requested diagnostics remain complete.

Panel/accessory stiffness and rupture remain provisional. Mounting verification
does not qualify suspension, drivetrain, crash accuracy or unknown material behavior.
