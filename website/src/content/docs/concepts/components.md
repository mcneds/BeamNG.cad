---
title: "Bulk parts and panels"
description: "How collision representations, positive mass fits and provisional component stiffness are generated."
sidebar:
  order: 4
---

The component estimator uses principal axes and extent ratios to suggest panel
or bulk treatment. Starting spacing is the largest principal extent divided by
six, with a 20 mm floor. These are editable starting estimates.

In a complete vehicle, each sheet assigned as **welded to the frame** has a
continuous visible surface. Vertices along the boundaries between frame render
patches share positions and follow the frame nodes supporting that sheet.
Damage to those nodes can distort the sheet. Breaking a frame support no
longer makes a section of the firewall or skid plate disappear. The frame
still supplies the sheet's collision and structural response. The visible skin
does not predict where sheet metal will tear or how much permanent bend an
impact will leave.

Frame tubes retain local render patches. Patches on the same CAD member use
the same set of frame nodes to interpolate their vertices, so the two sides
of a cut in the render mesh can move together. Each patch also has four local
nodes for checking damage. When a support beam breaks, the vehicle checks
whether those nodes still connect through surviving beams. A path can pass
through a nearby frame locator within the original extent of those four nodes.
Several tubes can share a support node. Checking the surviving paths keeps a
single broken brace from erasing pieces of every tube it supports while those
paths still exist. Losing all local paths to any of the four nodes can hide a patch.
This visibility check does not change beam strength or establish that a tube
fractured at that point.

Bulk parts normally use a CGAL alpha wrap. Automatic mode first checks whether a
single closed CAD solid already matches its convex boundary within 0.001% volume.
If that boundary has at most 96 vertices, it is used directly with outward-facing
triangles. Surfaces, multiple bodies and cavities cannot use this shortcut.
Otherwise automatic mode tries progressively coarser alpha/offset values,
targeting at most 96 surface nodes; more than 240 is rejected.
Interior mass samples allow inertia fitting without putting all mass on the
collision boundary. The explicit convex option is available for appropriate shapes.

Panels use a grid in the principal plane and Delaunay triangles. Candidate collider
triangles are clipped against the union of projected CAD triangles, so holes are
not silently filled by a convex outline. Strongly curved panels are rejected by
the planar template. Sparse depth locators give the sheet a volumetric numerical
structure. Their mass is included in the fit, not added to the CAD total. Thin
sheet mass fitting may use a bounded 1% tensor error to avoid nearly massless nodes.
When a generated interior grid point creates a narrow triangle, the panel
generator can remove the point and retriangulate its neighboring faces. It
protects the represented outline, holes and captured anchors and checks that
the replacement covers the same area. The resulting panel still has to pass
its mass, center-of-mass, inertia and structural checks.
For a uniform panel with captured material properties, neighboring triangles also
receive bending hinges. The plate rigidity is `D = E t³ / (12 (1 − ν²))`; each hinge
uses `D × edge length / centroid separation`. Angular damping uses its effective
nodal inertia. A narrow triangle can produce a very stiff angular hinge. When
the panel exceeds its timestep limit, the generator caps those hinges
individually, then checks their combined response with the in-plane springs
and damping. The panel report gives the fraction of in-plane stiffness kept
and the minimum and median fractions of hinge stiffness kept. A panel already
within the limit retains its coefficients.
This supplies bending restraint that nearly coplanar axial beams lack. It remains
a provisional plate approximation, with no calibrated plasticity or fracture law.

The generated bulk/panel graph uses tetrahedral adjacency and a rigidity-rank
check. Springs and damping have numerical caps. **These component stiffness and
failure values are provisional; a CAD mass fit is not material calibration.**

## Stiff detachable panels

Use **Components → Hull preview → Geometry method → Stiff detachable panel**
for a physical CAD sheet that should keep its visible shape and come away
when its bolts release. If the choice is missing for a panel assignment, use
**Estimate from CAD** to inspect its sheet bodies. Preview the collision
surface, then define its removable connections in **Fasteners**.

Set the sheet thickness and choose CAD material mass or enter a measured mass.
The preview reports the physics node count, collision triangle count and panel
mass. The generator fits the collision surface automatically, preserving
openings and checking the outlines of individual formed sheets against CAD.
Its report records the geometric tolerance used. The panel's existing mass is
distributed across its nodes.

The detailed CAD mesh follows three noncollinear physics nodes on the panel.
The panel carries its own collision triangles and fitted mass. Its internal
beams use balanced tension and compression to resist bending. A curved panel
can turn inside out while retaining the same beam lengths. On formed collision
surfaces, native torsion bars resist that change by preserving signed angles
between CAD points. The generator checks force balance in the CAD shape and
the combined stiffness and damping at the physics timestep. Packaging checks
the final beam properties, signed angle restraints and node coordinates. The
internal restraints stay
with the panel after the last bolt releases. A pull can still
deflect the collision surface or move the whole panel on its mounts. The
stiff-panel model approximates this motion for the simulator. Predicting
laminate bending or fracture requires material and layup measurements.

For a whole-fastener connection, the calibrated frame supports one node at the
CAD bolt center. The panel owns a separate node at that same position. A native
point coupler joins them until release. The vehicle manifest's
`release_audit.point_fastener_loads` records the final mass on both sides of
each bolt. It also reports the speed change each mass would experience if the
full bolt load acted on it alone for one 0.5 ms physics step. For example, a
4,000 N load on a 10 g node gives 200 m/s in one step. Reactions from nearby
beams affect the actual motion. A high value helps explain why a panel can
recoil violently during overload even when it behaves well in ordinary
handling. The two-endpoint force calibration covers a balanced pull on a test
stand. In a full-vehicle overload test, some frame braces supporting the bolt
centers broke before the first bolt released. Check both the frame supports
and the panel through release when testing a new assembly. See the
[fastener strength settings](/guides/joints/).

For a short breakable connector, an optional release extension can limit how
much elastic energy its three links store. BeamNG releases the bolt's group
when any link reaches its force ceiling or stretches by the specified amount.
The extension applies along each link. The bolt center can move farther,
depending on the pull direction. The vehicle manifest records the elastic
tension at that extension for each link after stiffness conditioning. A soft
link can reach its travel limit under a small load. With force-only release,
check link extension during powered turns in both directions, steering ramps
and rough-road driving. A panel can stretch its links farther while cornering
than it does over bumps. After choosing a travel, repeat the driving checks
and try a slow grab and tear-off. Leaving the setting empty keeps force-only release.
