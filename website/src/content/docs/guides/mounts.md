---
title: "Mounts and breakaway ownership"
description: "Capture attachment sites and distinguish fasteners from suspension joints."
sidebar:
  order: 5
---

Before starting, assign the physical owners and save the assembly. For the complete review and fastener procedure, continue to [Author joints and fasteners](/guides/joints/).

Use the **Component** selector on **Joints → CAD points** to switch groups without
returning to Components. Type a group name to jump to it. The point list shows
the selected group, and the component selection stays synchronized across tabs.

Select one or more vertices, reference points, or sketch points in SolidWorks
and click **Capture…**. A circular body edge or a full sketch circle supplies
its centre. You can pick points and circles in planar and 3D sketches.
Three or more selections save one point per pick.

With exactly two selections, choose **Separate points** to keep both locations.
The default **Midpoint** saves one location and requires both picks to come
from the same CAD component instance or both to be assembly datums. When you
save several individual points, the add-in adds a number to the name you enter
for each point. Assembly datum points belong to the group selected in the tool
and their offsets use assembly axes. Part points use the part's axes.

In **Fasteners → Add…**, choose the parent and child components. Pick a saved
point for each end in the viewport or use the group-filtered point lists. Blue
rings identify parent points and amber diamonds identify child points.

To capture a new point while the editor is open, select its CAD geometry in
SolidWorks and click **Use CAD selection** for that end. A circular edge supplies
its centre. Two points on the same component, or two assembly datums, supply a
midpoint. Review both endpoints within 1 mm of each other and click **Save** to
save any new points with the fastener. The same groups and fastener settings
are ready for the next pair.

**Fasteners** creates **Non-breaking attachment** (the saved
`fixed` value) or **Breakable attachment** beams. One
mount locates a point; several separated mounts hold a part's orientation. The
generic mounting build rejects unconstrained internal motion. Ball joints and
hinges come from reviewed native motion and the selected suspension template's
hardpoint bindings. Fastener failure is configured separately from joint motion.
A template ball joint uses a shared centre node between the two structures;
their rotation remains free. A normal beam resists changes in endpoint distance
and does not supply a torsional moment by itself. See the
[BeamNG JBeam introduction](https://documentation.beamng.com/modding/vehicle/intro_jbeam/).

## Review automatic panel fasteners

Open **Fasteners → Auto-connect…**, set the inset and support distance, and
generate the preview. Select a panel to see the proposed sites, support markers,
support groups, and distance to each detected CAD support. Ready proposals with
support at every site are checked initially.

**Failure force applies to** defaults to **Keep saved choices**. New automatic
fasteners use per-beam force. In native joint authoring, development builds offer
**The complete fastener (experimental)** to give each proposed panel bolt a single simulation release target.
Hard panel tear-off is still under qualification.
The preview shows that target beside each site. Auto-connect skips panels with
manual or manually edited fasteners.

**Release after stretch** keeps each saved choice by default. Select **Set for short breakable links** and enter the extra link travel in millimetres to apply a distance limit to the preview. **Off (force only)** clears it. The preview lists the distance for each affected bolt. Whole-fastener connections use their own force setting.

Enable **Use frame where no support is found** to include sites where the search
misses a support. The preview labels those sites **no CAD support** and leaves
their proposals unchecked. Check one only after reviewing the proposed frame
attachment. **Apply checked proposals** saves the selected breakable fasteners.
When a companion assembly changes body IDs, the build rechecks the saved
panel point and support hit against the current CAD. A changed mounting
location still needs review in Auto-connect. A saved offset locator with no
CAD support keeps its original reviewed Frame assignment.

To choose individual sites, select a saved fastener and open **Review panel pattern…**.
Each row shows its vehicle coordinates and whether the site came from a CAD
corner proposal or was authored separately. Select a row to highlight its point.
Uncheck sites the panel does not need. The saved CAD points remain available
for future attachments. Where the CAD has bolt holes, capture their centres
with **Add…** to define the physical pattern.

Leave **Release set** empty for an independently breaking bolt. Give sites
on the same panel the same name when they should release together.
**Keep this pattern when running Auto-connect** protects the saved choices,
including omitted sites. To replace automatic sites again, clear that option
and save the pattern. Review mounting changes with a local load test and
compare which sites release in mild and severe impacts.

## Review panel welds

Open **Joints → Welds**, select a physical panel group and click **Check contact**.
The review can open before you change the group's attachment mode. Use
**Matched contact**, **Matched and missing**, **Missing contact** or
**Ambiguous contact** to inspect the marked spans in SolidWorks. Cyan marks
matched spans and amber marks gaps or ambiguous contact in the selected view.
Read the contact and calibration messages before approving the panel.

To add a weld, select connected panel edges in order or select two vertices,
reference points, or sketch points for a straight weld. Include one supporting
Frame face, edge, or body anywhere in the selection. Click **Add weld** and
repeat for each weld you want, including welds across inboard rails. The review
checks the actual panel and frame surfaces and preserves gaps and cutouts.

Each row shows the supporting body and the matched and missing lengths. Select
a row to inspect that weld, or click **Delete** beside it to remove it from the
draft. **All welds** shows the whole draft. **Keep matched welds** keeps the
verified portions of the selected welds on their original supports. Include any
intended welds that you first saw in the perimeter preview. **Clear draft**
returns to perimeter matching.

**Approve welds** saves the welded attachment and reviewed paths. Preparing and
calibrating the frame uses the reviewed geometry, support, material and
thickness. If those inputs change, click **Check contact** and review the current
matches before approving again. **Review Materials** opens the material and
thickness inputs for the selected group.

For a formed panel, export one open CAD midsurface, assign material and
thickness, and add its welds. The calibrated reference includes elastic
bending and transverse shear of the formed midsurface. Weld fracture, sheet
yield and buckling are outside this reference's qualification.

## Review optional attachments before packaging

**Review optional attachments** lists optional groups that would follow the
frame as appearance only or be omitted from the package. Appearance-only
groups carry no mass, collision, or breakaway. Check the build log for each
reason. Approve to continue packaging or decline to revise the group in
**Components** or **Materials**. Approval applies to the listed treatment and
saved physical inputs, and the build log and package manifest record the result.
