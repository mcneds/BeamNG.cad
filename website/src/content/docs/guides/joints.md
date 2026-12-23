---
title: "Author joints and fasteners"
description: "Review native mates, capture hardpoints, preview automatic connections and author release mounts."
sidebar:
  order: 4
---

The importer follows reference planes, axes, points and sketch dependencies to
their tagged CAD owners. Assembly mate folders are excluded from that dependency
walk. Fully constrained assembly datum sketches with no component dependency
can use the unique fixed frame as assembly ground; ambiguous or untagged
dependencies remain explicit importer errors. A solved SolidWorks mate and a
supported BeamNG joint are separate checks: an importer error does not mean you
must redo the CAD mate.

For a rear arm with **one chassis ball joint**, two radius rods attached to the
arm, a hinged upright and a separate toe link, choose **Ball-pivot trailing arm +
2 radius rods + hinged upright + toe link**. This is separate from the existing
two-pivot arm / ball-carrier option. The carrier hinge uses two points from the
native reference axis, shared by arm and upright; these are constraint sites,
not inferred bearing locations. Both radius rods retain spherical ends on the
arm, and the toe rod retains spherical ends on the upright. The generator,
spring-load calculation and motion comparison use this same topology.

Auto-inferred hardpoints refresh when native joint geometry changes; manually
captured points remain user-owned. The current CAD regression recovered all 50
required suspension points and checked one DOF with ±30 mm analytical travel at
each corner. This is not a live BeamNG qualification or a hardware travel limit.

## Preview automatic connections

**Joints → Fasteners → Auto-connect…** proposes fasteners for physical panels. It
checks the companion's fixed placements, exports panel and support geometry,
and opens a searchable list of panels with the first ready panel previewed.
Select a panel name to preview its fastener points. Use the checkbox to choose
which proposals to apply. You can orbit, pan and zoom the SolidWorks view while
reviewing. **Apply checked proposals** saves the checked **Ready** rows as project
attachment records. Ready proposals with a CAD support at every site start
checked. Review suspension, steering and driveline mates in the
Joints workspace using **Scan native mates**.

For panels, the wizard uses the mesh geometry for placement. Thickness and
material density are inputs to the later physical build. The wizard traces
the outer projected mesh boundary, ignores holes, and uses a single site near
the middle of each rounded corner it recognizes. It insets the corner sites
(default 10 mm) and searches along each local inward
normal toward the frame centre. It searches within the configured distance
(default 50 mm) on the frame and fixed supports with existing non-breaking
mounts to the frame. The **Reverse auto-bolt normal** setting reverses the
search direction for a group. Overlapping supports and ambiguous boundaries
require manual review. When a corner has no support hit, enable **Use frame
where no support is found** to keep the inset site and attach its short
connector to generated frame locators. The preview counts these sites and
keeps any support hits found at other corners. Proposals with a missing support
hit start unchecked. Review their panel sites and support details before applying
them. Frame generation still needs
well-conditioned structural nodes to carry the load from each locator.
The preview records the support contact separately from the short attachment:
parent-owned structure reaches the panel site, while the detachable connection
uses the existing short-connector representation. This is provisional attachment
geometry, not a reconstruction of the actual bolt or bracket hardware.

Panel bolts default to independent failure, a 6 mm connector length, and 4000 N
strength **per connector beam**. These are starting values, not calibrated bolt
ratings. Use **Fasteners** to capture the actual mount sites for tanks, seats,
and other equipment. Use the **Tabs** group for rigid hardware carried by the
frame. See [Move rigid hardware to Tabs](/guides/frame/#move-rigid-hardware-to-tabs).
Review steering and other moving
assemblies according to their intended native motion.
Applied panel fasteners remain editable in **Fasteners**, where you can add real
bolt sites when available. New proposals track assigned body IDs and triangle
positions across CAD exports. A change to the panel or support geometry
requires a fresh proposal review.
Regeneration preserves manual and edited connections. Before applying proposals,
the wizard saves a project backup beside its report and shows the backup path.
Changed geometry invalidates generated mounting references until reviewed again.
The vehicle build checks the frame geometry, project identity and mount plan;
an outdated frame is prepared for fresh calibration, with the existing fixture
review before calibration proceeds. Completing inference is not BeamNG qualification.

## Fix or weld a component to the frame

Open **Joints → Fasteners** and select a row under **Saved connections** to
show its saved parent and child points in SolidWorks. A single marker appears
when the points share a location. The markers follow the assembly as you orbit,
pan, and zoom. A message below **Saved connections** identifies missing points,
points that need repair, and inactive attachments. Any valid saved point stays
visible while you review the row.

**Add** and **Edit** open a floating editor for picking the fastener endpoints.
Choose a saved point or use **Use CAD selection** to capture an endpoint in the
editor. See [Mounts and breakaway ownership](/guides/mounts/).
**CAD points** lists captured
locations for the selected component, including points that have yet to be
connected. Both tabs give the list the full docked pane. Return to **Joints** to
see the reference preview.

Open **Frame attachments…** in **Joints → Fasteners**. The floating window
stays open while you orbit the assembly. **Needs attention** shows groups
that need a role, have no attachment, have a new weld to review, or have a saved
connection that needs repair. Switch to **All** to also see saved fasteners, fixed attachments, and
declared welds. Review mechanical joints and driveline connections in their
existing workspaces.

Search by group name, then select a row to see its status and edit its
attachment below the list. Pending choices stay with their groups as you select
other rows, search, or change the filter. To clear a pending choice for one group,
select its saved attachment mode again.

Click **Save all** to apply every pending choice, including groups hidden by the
current search or filter. If validation flags a group, correct its pending choice
and retry the batch. Closing the window or switching assemblies, configurations,
or projects discards pending choices.

- **Separate component** uses the component's own geometry and the saved
  fasteners or non-breaking point attachments. If this is already the group's
  mode, **Save all** stays disabled until you make a change. A panel or accessory
  in this mode with no saved fasteners shows **Unjoined**.
- **Fixed to frame** is for seats, tabs, and other static equipment. It needs
  no mount points. The frame carries the CAD or custom mass and the part follows
  the frame in the vehicle build. This choice adds no structural stiffness or
  independent collision. Several tabs can share one component assignment.
- **Weld to frame** is for load-bearing panels. Open **Joints → Welds** to
  inspect perimeter contacts or use **Add weld**, including for inboard welds.
  The preview reports material, thickness, and contact issues. Click
  **Approve welds** after reviewing them. See [Review panel welds](/guides/mounts/#review-panel-welds).

Fixing or welding keeps a component's saved fasteners inactive. Choose
**Separate component** to use them again. Reassign an outgoing attachment to
the frame before fixing or welding the component that supports it.

The frame wrap and skin include reviewed welded panels, and the package
accounts for their mass once. Flat plates use a plane-stress reference. Formed
CAD midsurfaces with added welds contribute elastic bending and transverse
shear. Changes to the welds, CAD geometry, thickness, or material require fresh
frame preparation and calibration. See [Frame generation and calibration](/concepts/calibration/).

A short run of spans that closely match the same two frame members stays free
when one member is the clear match immediately before the run and the other
is the clear match immediately after it. At a compact three-member junction,
two short runs of overlapping matches can also stay free when the contact
between them and on either side identifies the three competing members in
sequence. The remaining contact must still support the panel. For unresolved
overlaps, the preparation error and **Check contact** in **Joints → Welds**
give the competing frame body names, their largest sampled gaps, and the span
location in SolidWorks assembly coordinates. Use these
details to check the frame assignment and inspect the CAD contact.

### Package with optional attachments unfinished

Packages carry an unjoined **Other mounted accessory** with usable mass as
fixed to the frame. An unjoined body panel or a panel or accessory without
usable mass can follow the frame as appearance only. Appearance-only
fallbacks omit mass, collision, and breakaway. The package omits a group if it
also lacks usable appearance. **Review optional attachments** requests approval
for these treatments before packaging. The build log lists the reasons and the
manifest records the treatment. See [Review optional attachments before packaging](/guides/mounts/#review-optional-attachments-before-packaging).

Saved fasteners and reviewed template mounts are used when the optional group
has usable mass. Essential mechanical parts, structural welds, and parts that
carry another physical group still require their physical inputs and
connections.

## Choose representation and mass ownership

In **Materials → Physical properties**, choose the group and set **Component
physics** and **Mass contribution** separately.

| Representation | Mass setting | Exported behavior |
| --- | --- | --- |
| Physical | CAD or custom positive mass | Own nodes, collision and supported mounting behavior |
| Visual only | CAD or custom positive mass | Mesh follows a physical parent; mass, COM and inertia are fitted into that parent's nodes |
| Visual only | Exclude mass | Mesh follows its parent with no mass contribution; explicit acknowledgement required |

Visual-only parts have no independent collision, fasteners or breakaway. Choose
a parent, and a specific moving member when the parent is split. Zero mass is
never silently accepted as a physical part: provide mass or select Visual only
and use **Accept visual only with excluded mass**. The acknowledgement covers the geometry
and mass settings and must be repeated when they change. The component list
continues to show the visual-only/excluded-mass state after acknowledgement.
Positive visual mass is transferred exactly once using the parallel-axis theorem;
the original component assignments stay intact. For an existing calibrated frame,
the added visual mass is fitted separately and added to its existing node masses.
No original frame node loses mass, and its springs remain unchanged. A host whose
node graph cannot fit the added mass, centre of mass and inertia is rejected.
Visual-only groups are omitted from physical mount generation; an unknown mount
owner is still an error. Endpoint-only wheel, shaft, locating-rod and coilover
models currently require a rigid host for positive visual mass rather than
silently dropping its inertia.

## Capture actual fastener sites

For a first mounting pass, start with one panel. Keep the frame fixed and mate
the panel into its installed position in the current companion assembly.
**Native Mate command** opens SolidWorks mate authoring for positioning the parts.

Use **CAD points → Capture…** to save a point on each side of an actual bolt
site. A circular hole edge supplies its centre. Use a sketch point for a site
without a modelled hole. Select several locations for one group to capture them
together. For a fuel tank, capture the frame-side points under **Frame** and the
tank-side points under **Fuel Tank**.

Open **Fasteners → Add…** and choose the **Parent component** and **Child
component**. The viewport shows blue rings on the parent and amber diamonds on
the child over the translucent assembly. Use **Pick parent** and **Pick child**
to select the two matching points. If several points on the active side overlap,
choose the intended point by name. Each **Saved point** list shows the points
for its selected component and also works with the keyboard.

Click **Save** to create the fastener. The editor keeps the components and
fastener settings and clears the point picks so you can add the next mount.
**Edit…** loads an existing connection and closes after saving.

Choose **Breakable attachment** for detachable mounts. Under **Failure force
applies to**, **Each connector beam** gives each link its own failure force and
preserves the behavior of previously saved bolts. For an independently mounted
physical panel in native authoring, development builds offer **The complete
fastener (experimental)** to specify the simulation release target for one bolt. Panel release
under load is still under qualification. Choose the frame as parent, or choose a
fixed physical support with three non-collinear mounting sites connected back to
the frame. Complete-fastener mode uses automatic spring and damping.

For short breakable links in a full vehicle, **Fastener settings → Release after stretch** specifies extra length beyond each link's resting length, in millimetres. The first link to reach its force or stretch limit releases the bolt. A value of zero keeps force-only release. Choose the distance for the attachment and verify that it stays attached during ordinary driving.

Enter the load on one side of the bolt. In BeamNG 0.40.6, a balanced test
with a 4,000 N target released at 4,002 N applied to each side in opposite
directions. The generator converts that target to an 8,000 N native threshold
because the point coupler responds to the difference in its endpoint loads.
Unequal endpoint masses under rapid acceleration can also exceed that threshold
without an equivalent force across the physical bolt. Test impact and panel
pulls on the assembled vehicle.

Set **Failure force (N)** in **Fastener settings**. Leave **Release set** empty
for independent bolts. A shared set on one child releases its fasteners together.
Engine and accessory mounts use the same attachment workflow. Their stiffness
and damping need to represent the actual hardware. The selected suspension template uses the captured hardpoints to
generate ball joints and hinges with the intended motion. Use **Suspension
Setup** to define how the steering rack slides.

## Set up the steering rack

Open **Joints → Suspension Setup** and select the
steering rack. The same tab contains the [spring and damper setup](/guides/coilovers/).
Use **Classify steering rack parts** to classify all the steering group's
bodies. Assign the casing and parts fixed to it to **housing**. Assign the
sliding bar and the parts it carries to **rack**. Save both classifications.
Under **Rack housing attachment**, choose **Reviewed mounts** for the housing's
authored frame connections. Choose **Fixed CAD housing** for a housing that stays
fixed in its captured CAD position. Fix its occurrence in SolidWorks and refresh
the native mate scan to make this choice available. The compiler constrains only
the classified housing to the frame. Its CAD mesh follows the housing as a rigid
prop, and the separate rack member translates. The fixed option models a permanent
attachment without individual fastener or breakaway behavior.

Choose the source for the slide direction:

- **Inner tie-rod points** uses the two front inner tie-rod centres captured
  in Joints. Confirm this choice if the line between the centres follows the
  slide direction.
- **Separate axis points** uses two selected CAD points. Pick them in a saved
  assembly sketch using **Sketch points view**, or select them in SolidWorks
  and capture them in the rack setup. The two points supply a direction. The
  tie-rod centres still locate the links, and the generated actuator acts at
  their midpoint.
- **Reviewed native mate** uses an approved translation-only joint between
  the housing and rack. Use a moving companion revision when you need to
  create separate native instances for the mate. Existing projects without
  a saved rack direction source use this workflow.

The point sources use the saved CAD body classifications in the current assembly.
If a rack mate is present and you choose points for the physics definition, mark
that mate **Positioning only**. Set rack **half travel** in metres from centre
to either stop and **speed** in metres per second. Review both values against
your hardware. Use **Definition → Check definition** to check the current references.

## Set up the steering wheel

Assign the cockpit steering wheel as its own physical accessory in **Components**.
In **Joints → Suspension Setup**, select **Steering rack**, then choose the
wheel in **Steering wheel CAD group**. The group appears even when its **Bulk
method** is `auto`.

Axis capture requires saved physical CAD in the active SolidWorks assembly and
configuration. Set up the wheel group using one of these options.

- In **Components → Hull preview**, set **Bulk method** to `rigid` and click
  **Apply component changes**.
- For a wheel that should follow the frame, open **Joints → Fasteners → Frame
  attachments…**, select the wheel, choose **Fixed to frame**, and click
  **Save all**.

Return to **Steering Wheel** and choose how to capture the rotation axis.

- Select a SolidWorks reference axis and click **Capture reference axis** to use
  its line.
- Select two CAD points and click **Capture two CAD points**. The first point
  sets the pivot and the second sets the direction along the axis.

The setup saves the CAD references. If a reference needs repair, return to the
saved assembly and configuration or capture a replacement axis in the current
setup. Use **Reverse direction** if the wheel turns the wrong way in BeamNG.
Use **Disable animation** to return to a static wheel and **Enable animation**
to resume using the saved axis.

Generate a complete vehicle package or use **Package saved appearances** to
update the appearance of an existing compatible vehicle package. The animation
uses the wheel's custom appearance when assigned and its physical CAD mesh
otherwise. In BeamNG the wheel keeps its CAD pose at neutral and spins about
the captured line with steering input. This setup controls cockpit appearance.

## Review joints and build the definition

1. Create or open the **current working CAD assembly** and save it. In **Joints →
   Definition**, set **Definition mode** to **Authored CAD joints**. A new companion
   starts with fixed bodies in their copied positions and an empty native mate
   queue. Keep the frame fixed and return to the **Joints** tab.
   **Native Mate command** opens SolidWorks' Mate tool for geometry selected on
   two tagged companion instances; it floats the selected non-frame instances.
   The searchable list combines required hardpoints, mate proposals and mounts.
2. Classify the bodies of groups with independent moving members. Select the
   group and open **Moving pieces / split for mates** in **Components → CAD
   assignment**. In **Joints → Suspension Setup**, use **Set up coilover parts
   and springs** for a coilover or **Classify steering rack parts** for a rack.
   Give every physical body exactly one moving-piece assignment. Clicking a row
   highlights its body in the assembly without moving the camera. Use Ctrl or
   Shift to select several bodies.
   Choose a piece and **Assign to selected bodies** to classify them together.
   **Zoom to selected bodies** explicitly moves the camera. Save the classifications.
   To mate the members in SolidWorks, create a moving companion revision.
   New companions automatically split
   complete coilover housing/shaft/spring assignments into separately mateable
   instances. Existing combined companions still use **Create moving companion
   revision**. If that dialog contains blank rows, some physical bodies were not
   included in the saved piece assignments: click those rows to identify them
   and complete their classification. Steering needs a **housing** and a
   **rack**; coilovers can use **housing**, **shaft** and **spring**. The logical
   CAD group stays intact while each member becomes a separately mateable native
   part. This creates a new revision and keeps the previous assembly. Reopening
   and refreshing source geometry preserve member ownership; changed body
   partitions require explicit source classification. Repair affected references.
3. If you use native mates to describe motion, select **Scan native mates**. A solved
   point coincidence becomes a spherical proposal; concentric axes permit spin
   and slide; an axial stop removes slide; concentric axes with locked rotation
   permit slide. Combined constraints determine the result. Inspect each proposal
   and **Approve joint**. Use **Positioning only** for a constraint deliberately
   excluded from physics. Unsupported/unsolved/stale constraints block generation.
4. Select each requested hardpoint and **Capture selected CAD point**. If you
   have an approved native joint for the hardpoint, use **Bind reviewed joint**.
   Keep the captured points when binding the two hinge pivots or wheel-bearing
   endpoints. Both must lie on the reviewed axis. For a ball centre, you can
   bind directly to the native joint centre. Off-axis points and stale joint
   approvals block generation.
   **Highlight CAD** selects the saved native geometry. The embedded synthetic
   reference follows the selected hardpoint. Drag the divider to give its viewport
   more room and open **Details** for the legend and example coordinates. Those
   coordinates are never assigned to your car. Changes
   to native mates trigger review again, including at build time.

   To pick hardpoints from a 3D sketch, finish editing it and enable
   **View → Hide/Show → Sketches** in SolidWorks. **Sketch points view** shows
   standalone points and circle centres from visible 3D sketches. Tick
   **Include line endpoints** to show and pick the ends of straight lines,
   including construction lines. The markers follow the SolidWorks view as you
   orbit, pan and zoom, and you can pick them through the assembly. The mode
   hides sketch linework and gives the assembly a translucent shaded view
   without edges. Enable **Select sketch points only**
   to filter out faces, edges and components while picking. Click a marker,
   then **Capture selected CAD point**.
   Ctrl-click a second marker when the required location is their midpoint.
   Leaving Joints restores the regular view and prior selection filters.

   For symmetric suspension, wheels and halfshafts, capture either side first.
   For halfshafts listed in Joints, capture the inner and outer centres on one
   side to mirror the matching endpoints on the same axle.
   Choose **Mirror from opposite side** on an empty matching row, or use
   **Mirror left → right** or **Mirror right → left** by the hardpoint list to fill
   matching empty rows in one pass. The mirror plane is
   BeamNG X = 0 at the assembly origin. The mirrored point updates when you
   recapture the source. Capture a point directly on the destination row to override
   the mirror for asymmetric geometry, or use **Remove mirrored point** to clear it.
   Assign CAD bodies on both sides. To link a mirrored point to a native mate,
   bind it to that side's own reviewed joint and keep the mirrored point.
5. For each panel/accessory fastener, capture matching parent and child points.
   In **Fasteners → Add…**, choose the two groups and pick their matching
   [fastener sites](#capture-actual-fastener-sites). Add separated sites (at least
   three non-collinear sites for a rigidly mounted part). Choose **Breakable
   attachment** and set the failure force for each beam or, on a supported panel,
   the complete fastener. The short connector length applies to per-beam mounts.
   Leave **Release set** empty for independent bolts or clips. Give mounts on
   the same panel the same name when they should release together. Another
   panel with that name remains separate.
   A reviewed rigid native panel placement is satisfied by these mounts; no
   extra permanent weld is added. A ball/hinge placement cannot silently become
   a rigid fastener pattern.
6. Review the rack and springs in **Suspension Setup** and the remaining settings
   in **Definition → Physical parameters**. Wheel dimensions, pressure and
   drivetrain values must match the hardware. In current driveline graphs,
   capture fixed-axis shaft datums in
   [Driveline](/guides/shafts/) and bind the wheel hub hardpoints in **Joints**.
   Earlier shaft-chain definitions use separately tagged sections and supported
   endpoint joints or carriers. Their `shaft.<component ID>.plunge_m` setting
   specifies axial travel.
7. Use **Definition → Check definition**, refresh/export CAD, then regenerate/calibrate the frame
   with the resulting mounting plan before packaging the full vehicle. Changing
   fastener position or short-link length invalidates that plan. **Verify
   packaged attachments** runs the mounting/release suite separately from driving
   acceptance. It keeps separate mounting and driving qualification statuses.

The short-link length control applies to breakable frame mounts and connections
between other parts in authored full-vehicle generation. Permanent frame mounts
use the existing structural supports; they do not add a small breakaway cage or
consume additional frame nodes. Changing an attachment between permanent and
breakable requires a fresh frame calibration.
Legacy component-only packages keep their existing attachment representation;
switching a project to authored mode is explicit.

![Earlier joint request list and native CAD authoring controls](/assets/joints-workspace.png)

Annotated native evidence and release diagram (local source: `docs/joints-and-mounts.html`)
shows the independent-fastener stages and the rack sweep. These are controlled
synthetic fixtures, not measured bolt strengths or real-car acceptance.
