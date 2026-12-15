---
title: "Shaft sections and carriers"
description: "Prepare supported shaft chains with explicit joints, ownership and axial travel."
sidebar:
  order: 7
---

The generator supports an ordered `shaft_chains` declaration in a
`vehicle_template` version 1 definition. Each section has its own CAD owner,
endpoint pair, axis, mass contribution and mesh binding. Existing single-section
`shafts` definitions continue to work unchanged. The new chain implementation
has offline regression coverage; it has not yet passed native BeamNG acceptance.

## Review the draft

**New empty graph**, **Load 4WD sample** and **Import reviewed graph**
replace the current draft. Cancel the pending-changes prompt to keep
working on it. The sample uses the project's ratios and assigns only
unambiguous housings. Choose each shaft's owner separately.
**Fill missing 4WD sample ratios** keeps explicit ratios, including 1:1.

Select a device to edit its settings or insert a proposed launch clutch.
Select a direct wheel connection to convert it to a halfshaft. **Split
section** inserts a shared centre between fixed-axis sections. Removing
a device removes its connected routes too. Review the draft before Apply.

## Save an edited graph

**Apply driveline changes** saves the draft to the project you opened.
If another editor saved the project, reopen it and review the latest
assignments before applying your changes. A shaft measurement belongs to
the cylinder and the ordered pair of caps on its assigned CAD group.
Switching to another saved project discards unfinished measurements, even
when both projects use the same assembly and shaft ID.
For a moving member, the measured body must still belong to both the member
and its CAD group. Reclassify a stale member before applying. Switching
between group and member ownership preserves the recorded cap order.
Removing the shaft keeps points still used by a joint or another reference.

The editor saves canvas positions separately. If the graph saved and
the layout failed, restore write access and choose Apply again. The retry
saves only the positions. Run **Check graph** before building, since a
saved draft can still have unassigned sockets.

See [saving a driveline graph](../../reference/automation-api/#save-a-driveline-graph)
for the automation inputs and receipt.

## Measure one section

Apply the graph and select a section. Use **Show CAD** on each endpoint
to check the highlighted physical group. **Capture Input** and
**Capture Output** save the upstream and downstream port centres.
Capturing a new port centre replaces its joint binding. For a midpoint,
pick two points on the same occurrence or two assembly datums.

Choose **Measure shaft**. Check the endpoint order against the torque
path, then select the curved cylinder on the assigned shaft body and
choose **Capture shaft axis**. Select the upstream circular face and
choose **Capture input cap**. Repeat at the downstream end with
**Capture output cap**. Both centres must lie on the cylinder axis.

Review the positions in millimetres. **Cancel measurement** discards
the three picks. **Save shaft measurement** rechecks them and records
the direction from input to output. If the route, configuration or
assignment changes, start the measurement again.
The [automation receipt](../../reference/automation-api/#capture-ports-and-measure-a-shaft)
reports positions in metres.

## Check the torque paths

**Check graph** first asks how to handle pending edits. Cancel to keep
working. If the editor offers a launch clutch, review the proposed change,
apply the graph and run the check again.

Keep the saved assembly and configuration active. The check refreshes
referenced points and follows each output through its shaft sections.
Reassign physical CAD from a different assembly before checking. Recapture
a datum if the group no longer owns its occurrence. For a generated point,
review the changed Auto-connect export or approve the source joint and
repeat inference before trying again.
On success, the project and route report record the same check. Inspect
the logged routes and correct any unexpected destination before building.
A connectivity pass leaves shaft measurements and motion tests open.

See [checking torque paths](../../reference/automation-api/#check-the-saved-torque-paths)
for automation and report details.

## Capture a port centre in the driveline inspector

Save the **Driveshaft** group and apply the graph edits before selecting the
port. In the assembly configuration assigned to that group, select one CAD
point, such as a 3D sketch point. Wait for **Selection ready** and choose
**Capture port centre**. Clearing the selection disables capture. If the
inspector reports a problem, correct the selection and wait for it to check
the new point. Reopen the project to verify the saved centre and shaft owner.

## Prepare a two-section shaft

For a two-section front propshaft:

1. In the separate real-physics project, assign **two** groups with the
   **Front driveshaft section** role. Select only the bodies belonging to each
   section. Give them distinguishable names. Selection/list order does not define
   their physical order.
2. Assign the stationary bearing housing/bracket to **Propshaft carrier bearing /
   bracket**. It is a separate mass-owning group with reviewed frame mounts.
3. In the reviewed definition, list three ordered joint centres and two sections.
   Each joint names its mounted housing/carrier by **component ID**, not display
   name. `segments[i]` joins `joints[i]` to `joints[i+1]`. Every joint needs an
   explicit support; an unsupported intermediate joint is currently rejected.
4. Set each section's `plunge_m` explicitly: zero gives a fixed-length compliant
   rod; a positive value allows that much axial travel in **each** direction.
   No slip joint or extra gear reduction is inferred from the mesh.
5. Include carrier `fixed_mounts` before preparing/calibrating the frame, then
   regenerate the full vehicle and run settle/supported/articulation pilots.
   Adding or moving a carrier mount requires fresh frame calibration.

[`examples/shaft-chain-fragment.json`](/assets/shaft-chain-fragment.json) shows
two non-collinear synthetic sections. Merge it into a reviewed definition with
actual component IDs and measured coordinates; it is not a complete vehicle
definition and its example points must not be applied to real CAD. Remove the
replaced legacy `shafts` entry. All section owners must appear exactly once.

## How the support is represented

At the intermediate support, both sections contribute half their CAD mass to a
shared positional node. Three support beams and an angular point constraint
locate it on the separately mounted carrier. Each section binds only to its own
endpoints and their local supports. Native motion recording includes these nodes,
checks support drift, and checks length against each section's declared plunge.
The chain and its mass allocations are sealed into package provenance and remain
unchanged during appearance replacement or namespace forks.

## Limits of the model

This is an equivalent supported positional linkage, not a rotating universal-joint
simulation. It retains the existing ideal `frontPropshaft` powertrain device
(or the existing CVT-to-rear reduction for an output-shaft chain). Shaft spin
animation, Cardan phasing/angular-speed variation, shaft bending/spin inertia and
torsional fracture are not modeled. Endpoint mass lumping preserves each
section's total mass, but does not fit its full CAD inertia. The supported joint
centre is an explicit constraint, not an inferred carrier-bearing location.
BeamNG's [bounded-beam documentation](https://documentation.beamng.com/modding/vehicle/sections/beams/bounded/)
describes the axial limits; its [props documentation](https://documentation.beamng.com/modding/vehicle/sections/props/)
describes the separate local-axis animation system.
