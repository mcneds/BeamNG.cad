---
title: "Driveline graphs and shaft sections"
description: "Connect CAD-owned shaft endpoints, device ports, wheel hubs and explicit supports."
sidebar:
  order: 7
---

## Author a driveline graph

Open **Driveline** in the SolidWorks Task Pane. Each box is a device. Sockets
are its input and output ports, and the wires between them describe the torque
path. A wire can transmit torque directly or represent a physical shaft section.
The canvas also shows the shared centre where two fixed-axis sections meet.

**Load 4WD sample** starts an editable draft for an engine feeding a centrifugal
launch clutch, a CVT and a rear gearbox. The clutch shares the CVT housing and
uses BeamNG's provisional clutch recipe. The gearbox drives the rear
differential, which feeds the RL and RR halfshafts. The gearbox's geared front
output feeds the rear propshaft section, then the
front propshaft section, then the front differential and its FL and FR halfshafts.
Each propshaft section has its own CAD owner and can have a different axis.
Use separate **Gearbox** and **Rear differential** CAD groups for separate
housings. The gearbox group owns the reduction, takeoff and geared front output.
For an integrated unit, assign the devices to the same CAD group. If neither
separate role is tagged, the sample can reuse a saved combined housing.

The sample uses the saved CVT range and final-drive ratios and binds housings
and hubs when their roles identify a unique physical group. With no saved gear
settings, its rear gearbox supplies an 8:1 reduction to both axles. The front
output turns eight times faster than its input (ratio 0.125), then the front
differential reduces speed 8:1. These provisional sample values can be edited
under **Name and settings…**.

If an older sample shows unset gears running at 1:1, choose **Graph → Fill
missing 4WD sample ratios** and **Apply driveline changes**. This fills the
empty ratios on the sample's original named gear devices and preserves every
entered ratio. If the devices or ports have been renamed, set their ratios
individually in the inspector.

Assign the CAD
groups for its four halfshafts and two propshaft sections on the canvas.
To author a different arrangement, start by dragging a device onto an empty
canvas, or choose **Graph → New empty graph**.

1. In **Palette → Device types**, drag a device onto the canvas. Select its box
   to choose a physical **CAD group** in the inspector. You can also drag a
   housing or wheel from **Palette → CAD groups** onto an existing box, or drop
   it on empty space and choose its device type. Several devices can share one
   housing. The controller requires one engine and one CVT. Use **Name and settings…**
   to label ports, enter ratios, or choose the primary splitter output.
2. Drag an output socket to a free input socket. A differential or splitter
   provides two output sockets. Select a wire between mounted devices and
   choose its **Connection type** in the inspector. Choose **Direct connection**
   to transmit torque between the ports, or **Driveshaft section** to model a
   physical shaft between them. A clutch input connects directly to the engine.
   A connection to a driven wheel creates a halfshaft that uses the suspension
   template's hub datum and motion.
3. In **Components**, assign a separate **Driveshaft** CAD group to each
   halfshaft and propshaft section. Drag the group from **Palette → CAD groups**
   onto its wire, or select the wire and choose its CAD group in the inspector.
   Between mounted devices this creates a fixed-axis shaft. For a two-section
   propshaft, select the fixed-axis wire and use **Split section**, then assign
   each section its own group in vehicle order.
4. Select the shaft wire and choose **Measure shaft**. Pick the curved
   cylindrical shaft face for its axis. Follow torque flow to pick the circular
   input cap, then the circular output cap. Each cap can be a circular planar
   face or a circular edge on the assigned shaft group. Review the centres and
   direction in the inspector before saving the measurement. The measured
   shaft geometry and device ports have independent references.

   - For a CV halfshaft, select the circular edge on the final-drive output and
     click **Capture Input** in the port controls. The edge supplies the port centre and the add-in
     orients its axis inboard for torque reaction on the housing. The suspension
     template supplies the wheel-side output centre. If you capture the input
     centre from a sketch point, select a second point along the intended
     positive output axis and click **Capture reaction axis point** on the
     halfshaft.
   - Existing fixed-axis projects can keep their saved end centres. When measuring
     anew, select each section's own caps. The shaft input receives torque from
     the upstream device's output socket. Simplified routes can have gaps and
     angled joins. The graph transfers torque through them and the package records
     join geometry where the necessary measurements are available.

5. **Apply driveline changes** saves the draft, including incomplete assignments.
   **Discard** restores the saved graph. Capture, binding and **Check graph** use
   the saved project and prompt to resolve pending edits. Use the reported issue
   and the selected graph item to complete missing CAD references. Click
   **Review driveline graph** in **Next step** to open Driveline and reveal
   the affected socket, wire, or device when the issue identifies one.
   Complete the mounting definition before frame calibration, generate a
   fresh package, and run the native motion checks.

The port controls on a shaft wire and its connected socket save the same port
datum. Use the socket inspector to **Capture port centre as midpoint** from two
selections, **Bind reviewed joint**, or **Capture port axis point**. A captured axis point or a
reviewed joint axis takes precedence over the axis from a circular edge.

For the sample's engine output, select its output
socket and complete the **Engine crankshaft datum**. Capture the crankshaft
centre and a second point along its positive axis, or bind an approved joint
that supplies both. The generator uses this reference to apply reaction torque
to the engine housing. Leave the clutch's torque-only ports free of CAD picks.
Connect any physical shaft after the clutch and measure it on its own CAD group.
For a saved clutchless graph, **Check graph** opens the engine inspector and
identifies the connected destination. Review **Add launch clutch**, then use
**Apply driveline changes** to save the repaired route.

Drag boxes and shared centres to arrange the diagram. Choose **Fit** or press
**Home** to keep the graph in view as you resize the pane. Pan with the middle
mouse button or **Shift + arrow keys**, or zoom with the scroll wheel or **+**
and **−**, to switch to a manual view. Resizing then preserves the zoom and
the point at the centre of the view. Choose **Fit** to resume automatic fitting.
With the canvas focused, arrow keys select items. Press **Enter** on an output
socket, select its destination input, and press **Enter** again to connect them.
**Escape** cancels a pending connection. Applying the layout saves diagram positions beside the project in
`<project filename>.driveline-layout.local.json`. Shaft geometry comes from the
CAD datums.

| Connection | Meaning |
| --- | --- |
| `spherical` | Earlier graph versions use this for coincident joint centres with positional articulation. |
| `bearing` | Earlier graph versions use this to connect a shaft endpoint to a separately mounted carrier. |
| `slider` | Earlier graph versions use this for separate moving members on a common axis with explicit half travel. |
| `internal` | Torque-only connection between device ports in the same housing. |
| `direct` | Explicit torque-only connection between device ports in different housings, without creating shaft geometry. |

Each input has one upstream connection. Physical supports are defined separately
from the torque tree.

### Mount the driveline housings

With an authored version 3 graph, open **Frame attachments…** in
**Joints → Fasteners**. Select each physical housing that should be rigidly
attached, choose **Fixed to frame**, then click **Save all**. Devices in the
same CAD housing share the setting.

The build keeps each housing's CAD mass properties and its own torque reaction
nodes. Stiff, non-breaking numerical supports connect the housing to the
calibrated frame. Use this approximation when individual mounting hardware is
outside the scope of the model.

To model the individual mounting sites, choose **Separate component** and
[capture and connect the actual fastener sites](/guides/joints/#capture-actual-fastener-sites).
Use at least three separated, non-collinear sites per housing with a load path
to the frame. Review the mounting definition before frame calibration.

### Saved and reviewed inputs

Adopting a graph writes project version 4. The add-in saves a backup when you
move an existing project to that format or replace an earlier graph with a
version 3 graph. Earlier projects and definitions remain readable.
A reviewed `vehicle_template` version 2 definition may include a `driveline`
section with `devices`, `endpoints`, `shafts` and `connections`. Graph
version 3 uses `representation: "fixed_axis"` for propshafts and
`representation: "ideal"` for template halfshafts. Consecutive fixed-axis
sections reference the same intermediate endpoint. Versions 1 and 2 retain
their saved behavior, including detailed joints and travel. The canvas displays
their devices, shafts, supports and connections for inspection and datum repair.

**Graph → Import reviewed graph** accepts that section or a standalone graph. Native
CAD bindings add live reference repair checks. To adopt the fixed-axis workflow
in an existing project, select each assigned shaft group in **Components**,
choose **Driveshaft** under **Role**, and click **Apply component changes**.
The group keeps its name and CAD assignment. Bind the groups in a new graph or
the 4WD sample draft. Remove any unused empty shaft rows left over from the
older preset.

A new companion assembly retains the graph but requires repair of copied native
references. Later source-graph changes are reported for review; updating a
companion preserves its locally authored graph and endpoint bindings.

Devices reference housing component IDs; ports reference endpoint IDs. Shafts
reference their component/moving member and endpoint pair. Connections reference
endpoint pairs and declared behavior. Renaming items does not alter connectivity.
Private CAD references stay in the project; packaging records resolved graph
identities, coordinates, axes and settings.

Use separate component groups when sections need independently replaceable
appearance assignments. A combined custom appearance cannot replace several
moving members inside one group; their classified physical CAD meshes are retained.

### Physical model and acceptance boundary

Fixed-axis shafts use two CAD-mass allocations at their own ends. Both ends
follow the same upstream housing. Measured sections keep their own cap positions
and mesh bindings even across gaps and angled joins. The torque graph transmits
rotation without adding a physical articulation joint or axial travel.

An ideal shaft assigns half its CAD mass to each end and binds the shaft mesh
there. Coincident housing and carrier nodes can receive that mass directly.
The wheel end contributes to the moving suspension mass. On an older graph
with declared travel limits, a bounded beam engages at those limits. This
approximation preserves shaft mass and omits intermediate bodies and guides.

Detailed shaft sections use rigid structures fitted to CAD mass, centre and inertia.
Floating sections share positional joint centres. Sliding members use three
parallel numerical rails to preserve orientation and allow declared axial
travel. Their guide triangle is centred on the shaft axis to avoid an artificial
off-axis gravity torque from numerical support mass. Rail sites redistribute
existing mass; they are not inferred material
or bearings. Each mesh follows its own section/member.

Production conditioning may add numerical support mass at joints and rails.
Reports distinguish this from CAD material mass; it changes the simulated mass
and must be included when reviewing suspension loads and inertia.

Torque transmission uses ideal native devices. CV/universal connections provide
positional articulation here. Spin animation, Cardan phasing and calibrated
torsional fracture are outside this model. Graph traversal determines driven
wheels, housing reaction axes and conservative numerical coupling budgets.
These budgets are not measured shaft stiffness or damping.

Ideal spherical joints also have no rotational loss model. A bent floating
linkage released sideways can keep swinging under gravity even while its
section lengths, supports and rigid shapes remain within tolerance. Do not add
an inferred bearing or silently relax settling limits to suppress that motion.

Generation and offline regression success do not establish native acceptance.
Settle, supported-drive and articulation recordings check device connectivity,
ratios, housing reactions, shaft shape/length, support drift and plunge limits.
Rendered review and real-hardware qualification remain separate.

In a matched synthetic vehicle with the same CAD mass, hardpoints, and corner
spring and damper settings, the legacy halfshafts and graph ideal shafts passed
the numerical settle, supported-drive, and articulation checks. The detailed
sliding halfshafts exceeded the settling limit. The extra guide nodes and their
numerical support mass are part of that comparison. These headless tests cover
mechanical behavior on the fixture. See the [test procedure](/contributors/testing/).

## Earlier supported shaft chains

The earlier generator supports an ordered `shaft_chains` declaration in a
`vehicle_template` version 1 definition. Each section has its own CAD owner,
endpoint pair, axis, mass contribution and mesh binding. Existing single-section
`shafts` definitions continue to work unchanged. The new chain implementation
has offline regression coverage; it has not yet passed native BeamNG acceptance.

## Prepare an earlier reviewed two-section shaft chain

For a two-section front propshaft:

1. In the separate real-physics project, use **two** existing groups tagged
   **Front driveshaft section**. Each group owns the CAD bodies for one section.
   Give the groups distinguishable names.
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
