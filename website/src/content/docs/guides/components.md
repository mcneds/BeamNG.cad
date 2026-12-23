---
title: "Components and materials"
description: "Choose templates, tag CAD owners, assign sheet thickness and review component generation."
sidebar:
  order: 1
---

Open **Components** on the SolidWorks beamng.cad CommandManager. Assignments live beside the saved
assembly in `<assembly>.beamng-project.json`, including persistent CAD references,
configuration, body IDs, role tags, generation settings and mounting points.
Tagging does not require a completed frame package or a successful hull preview.

In **Components**, fields such as the group name, role and spring settings share one **Apply component changes** / **Discard** boundary. Switching groups, filtering the list, leaving the task or starting an operation offers Apply/Discard/Cancel when edits are pending. CAD-reference assignment and package generation have their own controls. Set and save surface weight and component physics in [Materials](#surface-weight).

## Choose the template set first

On **Vehicle setup → Layout**, choose front and rear suspension, then click
**Apply vehicle setup**. The suspension templates supply the required groups
and the four hub mechanisms. Open **CAD checklist** to review their assignments.

In a native project, assign each propshaft section or halfshaft to a
**Driveshaft** group. The [driveline graph](/guides/shafts/) gives that group its
place in the torque path. Partial graphs can be saved. Use **Check graph** and
generation preflight before building.

Choose **Driveshaft** for new shaft assignments in the **Role** dropdown or the
**New CAD group** dialog. The earlier FL, FR, RL and RR halfshaft roles and
**Separate CVT-to-rear-diff shaft** appear only on groups that already carry
the matching tag.

On a group saved as **Front driveshaft section** (`front_propshaft`), the **Role**
picker opens blank and a hint points you to **Driveshaft**. You can edit the
group's other fields and apply them while keeping its saved role and CAD assignment.
To use the group on the graph, choose **Driveshaft** and click **Apply component
changes**. The group keeps its ID, assigned CAD bodies and settings. In
**Driveline**, drag it from **Palette → CAD groups** onto its shaft wire and
click **Apply driveline changes**.

For a complete vehicle, choose front double wishbones and a supported rear
trailing-arm or double-wishbone layout. The MacPherson strut option lets you
assign CAD groups and export their inventory. Full-vehicle generation requires
front double wishbones. Choose **Open driveline** to define the torque path.
Supply the ratios, joints and hardpoints for your assembly and verify the
generated vehicle in BeamNG.

Changing a setup retains existing selections. Tags no longer requested appear as
**OUTSIDE CURRENT SETUP**. Revise them or change the setup before packaging.

## Set the seat camera

Open **Project → Seat camera**, choose the CAD group for the seat cushion or pan,
and set the eye height in millimetres. The camera sits above the center of the
selected group's bounding box and follows the vehicle frame. Save and rebuild
the complete vehicle, then cycle to **Seat** in BeamNG. To adjust the height
while driving the packaged vehicle, open **Vehicle Configuration → Tuning →
Camera → Seat camera height**. Select **Off** in the project and rebuild to
remove the view.

## Use reviewed vehicle calibration

If you have a reviewed calibration record for this assembly, open **Build** and
click **Choose vehicle calibration…**. The project keeps its own copy. When you
click **Regenerate physics / package**, the worker checks the captured components,
resolved connections, and calibrated frame against the record. If an input has
changed, the build log names it so you can review the calibration before trying
again. **Clear calibration** returns the project to the standard generator
settings. Completed packages keep their original calibration evidence.

A version 2 calibration record can limit front upright pivot damping after the
worker screens the assembled vehicle for numerical stability. The limit applies
to each front corner in N·m·s/rad. This lets you repeat a steering test with
less pivot damping while preserving the screened chassis, tie rods and rack.
The package manifest records each front corner's damping before and after the
limit. If the limit reduces damping, the worker labels the earlier stability
result as an upper bound. A subsequent frame-support screen measures the
updated assembly. Use a driving test to check the resulting handling.

The record can set mechanical hardpoint mass targets, steering and rear carrier
damping, and the frame-side support reduction. It preserves the CAD mass
accounting and the saved bolt positions and release properties. The receipt
identifies the record used for the build. Native driving checks and damage
qualification are separate from generation.

## Tag the CAD groups

The sidebar shows **Editing Source** or **Editing Working Copy**. Create groups
and add or replace source bodies in the source project. Use the working copy to
arrange existing components and author sketches, mounts and mates.

For a rigid small component such as a steering-wheel body, select the **rigid**
generation method instead of wrapping its detailed mesh. This uses the declared
mounting points plus six mass points to preserve CAD mass, centre of mass and
inertia. Its appearance follows a rigid prop. These mass points are not a
collision shell; the method does not model local bending, rupture or steering
column animation. Use a panel or collision-bearing bulk representation when
those behaviours are required. Attachment and joint definitions remain separate.

This is an explicit representation choice, not a guess based on the component's
name. A lightweight rigid control does not need a dense node at every feature of
its visible mesh. Numerical support-mass requirements for suspension hardpoints
remain separate from its captured CAD mass.

1. Select the checklist row for the part you want to assign. To add another
   group, click **New component**, choose its role, enter a name such as
   “Left side panel,” and click **Create new group**. For repeatable roles
   such as panels, the new group inherits the role and its initial geometry
   settings. In a full vehicle, the suspension template builds the moving
   links from their hardpoints. Those links replace the suspension groups'
   preview hulls. Bulk parts and panels use their generated geometry.
2. Select CAD bodies or faces and click **Set to selected**. A face means
   its entire owning body. Solid and surface bodies are supported. For a whole
   component or subassembly, use **Assign whole components**; selecting its edge
   or feature is sufficient for that explicit action. **Set to selected** replaces
   the group's saved geometry. To keep its existing bodies and include more,
   select the additional CAD and click **Add to component**. Additions must use the
   same assembly and configuration; bodies owned by another group are rejected.
   **Remove selected** subtracts the selected bodies from this component in its
   saved configuration. In the working copy, it saves the selected removal to
   both project assignments and hides the copied bodies while preserving their
   native reference geometry.
   See [Remove copied bodies from the companion](/guides/companion/#remove-copied-bodies-from-the-companion).
   **Clear bodies** empties its physical assignment and keeps the component,
   its settings, and any separate appearance assignment. For a source-owned
   working-copy group, use **Remove selected** to review the bodies being hidden.
   Use the frame workflow to edit the calibrated frame selection.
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

## SolidWorks materials

Open **Materials** from the SolidWorks beamng.cad CommandManager or the task
pane. It opens on **Material audit**. To focus the audit on a component, select
the group in **Components → CAD assignment** and click **Review Materials**.
Choose **All groups** to inspect the project. Search by group, body or material,
or choose **Needs attention** to find missing inputs and readback errors.
Select a row to see the SolidWorks configuration, assignment source, physical
properties and any issue. The list distinguishes a body material from one
inherited from the owning part. **Refresh materials** reads the current
SolidWorks assignments.

To change specific assignments, select one or more solid or sheet rows and
click **Assign material…**. **Select shown missing materials** selects the
visible bodies that need a material. For bodies picked in the SolidWorks
viewport, click **Assign to CAD selection…**. Review the assignment scope in
the picker, choose a library material and click **Apply**. Save the affected
parts in SolidWorks.

Applying material to a solid sets a body-level assignment. Applying it to a
sheet sets the material on its owning part configuration. Bodies without
overrides inherit that part material in the same configuration. Use **Show in
SolidWorks** to locate a body in the assembly.

For a coilover that uses **CAD mass**, select its spring or hardware body rows
in the same audit and choose **Coilover mass material…**. **Steel** uses
7,850 kg/m³ and **6061 aluminum** uses 2,700 kg/m³. The project saves the
choice for each selected CAD body. The **Project mass** column entry identifies
the source. Solids use their native CAD volume, and sheets use their native
area multiplied by the group's saved thickness. A fresh export reapplies the
choice by persistent body identity. **Use SolidWorks material for selected
bodies** restores inheritance. If replacement geometry changes those identities,
reset the group's materials and select the new bodies. These choices affect
mass, center of mass and inertia. Spring rates and damping remain independent
suspension inputs.

A sheet can have a valid material and still need thickness. Select the sheet
row and click **Set sheet thickness…** to open the group's thickness field in
**Physical properties**. A visual-only group with excluded mass can keep its
appearance without a physical material assignment. See the
[appearance workflow](/guides/appearance/) for custom appearance meshes.

## Surface weight

In **Materials → Physical properties**, pick a component group. Use
**Surface weight** to set how its sheets contribute mass.

- Choose **Use thickness + SolidWorks material** and enter **Thickness mm**. Mass
  uses native surface area, entered thickness and SolidWorks material density.
  For a component with unassigned sheets, **Unassigned sheet material** can
  supply 4130 steel density in the project. SolidWorks assignments take
  precedence, and the **Material audit** shows which sheets use the project
  material.
  Saved body-specific material choices also appear as **Project mass** in the
  audit. They apply to unassigned solids or sheets using the native CAD
  volume or area.
  Mass, center and inertia are fitted to positive node masses. Thickness
  contributes to inertia without modifying or thickening the CAD body.
- Choose **Exclude surface mass** to give surfaces zero mass. Solid bodies retain their
  native mass. A group with no positive mass cannot be a physical component.
  Select **Visual only**, choose its physical parent (and moving member when
  applicable), then choose **Exclude mass** and **Accept visual only with excluded mass**.
  It follows its parent's nodes with no independent collision or breakaway.
  Put mounts on the physical parent, or supply thickness for separate physics.

Thickness and density must be positive for weighted sheets. They may remain unset
while tagging; preview reports missing inputs. Export does not assign materials.
Select solids for the base frame. Welded components can use sheets with a valid
material, thickness and reviewed support. See
[Review panel welds](/guides/mounts/#review-panel-welds).

Representation and mass policy are separate. A **Visual only** group can also carry
CAD or custom positive mass: that mass, COM and inertia are fitted into its physical
parent's nodes once. An infeasible fit is rejected. Excluded mass stays explicitly
labelled, and changed geometry/mass settings require renewed acknowledgement.
Click **Apply** to save the group's physical properties or **Discard** to
restore its saved settings.

## Generation and mounting

In **Components → Property refit**, use **Recalibrate properties from
selection** to refit CAD mass, centre and inertia on an existing packaged
component graph.

Open **Hull preview** for the selected group. **Estimate from CAD** suggests
panel spacing or bulk alpha-wrap settings. **Generate / preview** fits mass
and opens the generated representation in the docked viewport. Use **Fit view**
to reset the camera and **CAD** to toggle the exported geometry when available.
Toggle **Hull** for panel and bulk edges, **Nodes** for compact rigid mass nodes,
or **Surface** for visual-only edges.
The planar panel method preserves projected openings and adds numerical depth
locators. For a strongly curved sheet, use a bulk representation or, for a
formed sheet designed to detach at its fasteners, see
[Stiff detachable panels](/concepts/components/#stiff-detachable-panels).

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
