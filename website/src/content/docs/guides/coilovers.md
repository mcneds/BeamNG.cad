---
title: "Spring setup"
description: "Keep modelled springs, fit generated coils and configure two-stage spring laws."
sidebar:
  order: 6
---

In **Components → CAD assignment**, save one full CAD group for each required
spring and damper assembly. Include the housing, shaft, spring, mounting eyes,
seats, and associated hardware. Open **Joints → Suspension Setup**, or use
**Open Suspension Setup** on an assigned spring group in Components. Choose
the spring and damper assembly in the setup selector. Each corner can be set
up as soon as its CAD is saved for the current configuration.

## Use the modelled springs

The appearance uses the spring bodies in the assigned CAD group by default.
The **Coilover appearance** tab only needs setup when you want generated coils.
Projects with a saved telescoping appearance retain their existing meshes.

Use **Physical moving pieces** to classify the housing, shaft, spring and
separator when preparing a companion for native mate authoring. The coilover
group supplies the CAD mass, and the bounded beams supply spring preload,
damping and travel limits. Appearance packaging preserves the physical snapshot.

## Optional two-stage springs

Under **Spring physics** in **Suspension Setup**, choose **Two-stage springs with crossover** for each
corner that needs it. Enter the main and tender spring rates in N/mm and the shock
compression, in mm from the CAD ride position, where the crossover engages.
**Apply spring settings** saves the selected corner. **Apply to all springs**,
beside **Apply spring settings** and **Discard**, immediately saves the displayed
mode, rates and crossover to every existing spring and damper group in the active
layout, including groups awaiting CAD assignment.

Use **Regenerate physics / package** to apply the saved settings to the vehicle.
Appearance-only packaging keeps the previous physics. The default is the automatic
single-rate spring. The field values shown initially are examples.

Before crossover, the two springs work in series:
`k_initial = k_main * k_tender / (k_main + k_tender)`. After crossover, the main
spring determines the rate. The generator retains automatic static preload and
adds a parallel compression-only [support beam](https://documentation.beamng.com/modding/vehicle/sections/beams/support/)
with stiffness `k_main - k_initial` and rest length equal to the shock length at
crossover. It is unloaded until crossover, then supplies
`(k_main - k_initial) * (compression - crossover)`: force stays continuous while
the rate changes. Compare the crossover compression with the nominal bump-stop
compression in the packaged wheel's spring settings. If crossover lies beyond
the soft stop, the spring stays at its initial rate through nominal bump travel.
The second stage can engage if the stop compresses far enough. Crossover must
leave a positive distance between the shock eyes. Damping is recalculated from the
initial spring rate; this option does not implement two-stage damping.

Use generated spring geometry to fit separate coils and position the separator
in the package's reference pose. The visual separator spacing and physical crossover
can be set independently.

### Installed bump and droop limits

In **Physical template parameters**, enter the shortest and longest installed
shock-eye distances in metres using `front_min_shock_eye_length_m` and
`front_max_shock_eye_length_m`. Use the corresponding `rear_` keys for the
rear axle. Either end can be supplied independently. An omitted end keeps the
nominal travel estimate. Use eye centres for both measurements. A limit strap
or a driveline clearance limit can restrict the installed suspension travel.

Generation places each soft stop at the specified eye distance relative to
that corner's loaded ride pose. The minimum must be below the ride eye length
and the maximum above it. The wheel manifest records the eye lengths and the
source of each limit in `installed_shock_travel`.

The native scalar fixture measured 2,000.7 N/m before crossover and 6,007.6 N/m
after, against targets of 2,000 and 6,000 N/m. All four recordings passed the
position/velocity, settled-hold and intact-structure checks; their held positions
were within 1% of the expected continuous force curve. A fresh vehicle build with
the option on one corner also passed articulation. The inverted shock below has
a red housing, silver shaft and yellow coil. These are synthetic test meshes.

![Expected and measured dual-rate spring response](/assets/coilover-dual-rate.png)

![Inverted coilover during native BeamNG articulation](/assets/coilover-inverted-bump.png)

Reproduction helpers: `tools/verify-dual-rate-spring.py`,
`tools/verify-coilover-visuals.py`, `tools/Test-CoiloverAssignments.ps1` and
`tools/Test-CurrentGeometrySelection.ps1`. Detailed recordings remain in the local experiment archive.

## Fit generated springs to the selected seats

In **Suspension Setup**, apply the spring settings for the selected corner.
Click **Set up coilover parts and springs**, then open **Coilover appearance**
and enable **Generate spring geometry**. Save the spring dimensions and capture the
required SolidWorks references to replace the modelled coils. The original
CAD appearance stays in use while the setup is incomplete.

For a two-stage shock, choose whether the tender spring sits on the housing
side or the shaft side. Select each required feature in SolidWorks, choose
its name in the reference list and click **Capture selection**. The cutaway
shows the selected reference with the housing above the shaft.

- Capture the **Housing spring seat face** and **Shaft spring seat face** for
  every generated coilover. The exporter uses the seat direction and reviewed
  shock-eye positions to determine which end is the housing.
- Capture the **Original main spring body** and, for a two-stage shock, the
  **Original tender spring body**. These selections tell the exporter which
  modelled coils to replace.
- For a two-stage shock, capture the **Shock axis** from a SolidWorks reference
  axis or a cylindrical face centred on the shock axis. A cylindrical face
  supplies its centreline. Also capture both separator seat faces and a
  cylindrical face on the housing and on the separator for the concentric
  references. The housing seat and housing-facing separator seat are the default
  distance datums. Capture separate **Crossover datum** faces if needed.
  Positive distance runs from the housing datum toward the shaft.
- To transfer a finish, enable **Copy model spring appearance** on the relevant
  spring. If the original body has mixed finishes, capture an **Appearance donor**
  face on it. The copied finish is applied across the generated coil.

Capturing an original spring can measure its mean coil diameter, wire diameter,
turns and winding. The add-in fills blank fields and asks before replacing
entered values. Measurement supports round-wire coils with even or varying
pitch, including imported coils with ground seating faces and partially cut
wire tips. Capture and appearance packaging accept assigned SolidWorks solid
and surface bodies. The add-in can estimate turns from the surviving coil and
labels the estimate for review. A generated spring uses even spacing between
its seats, so its appearance approximates a variable-pitch model. When the
diameters and winding can be measured but the turn count is unclear, keep or
enter **Turns** manually. For other spring shapes, keep the original body pick
and enter the dimensions manually. Review the fields and click **Save spring
geometry settings**. For a two-stage spring, set **Visual separator spacing (mm)** to
the axial distance between the housing and separator datum faces in the design pose.
Zero retains the legacy setting that uses the physical crossover distance for this spacing.
Set spring rates and crossover compression in **Spring physics** in **Suspension Setup**.

**Package saved appearances** builds the fitted meshes from the saved inputs
and spring physics. After changing the spring mode or crossover distance, use
**Regenerate physics / package**. For a change to the explicit visual spacing alone,
use **Package saved appearances**. The fitted coil shapes and separator position
describe the package's reference pose. BeamNG uses the
existing shock nodes for mesh motion and the saved spring law for forces.

To create CAD solids as well, return to **Suspension Setup** and click **Update
generated springs in SolidWorks**. This action requires solid original spring
bodies and a solid separator if it has to move. Capture the original main and
tender spring bodies first so the add-in can hide them and identify the
companion parts. For a single-stage shock, the SolidWorks action also uses
reviewed shock-eye points.
A source assembly gets separate generated components. An original spring
inside a multibody source part is hidden through a derived part display state
for the selected occurrence. A new companion revision adds the generated
bodies to private copies of the corresponding parts.
When a separator changes position, the same action adds its repositioned body.
**Restore original springs** reverses the generated CAD appearance using the
links saved in the project.

Imported steering-rack surface features can be assigned directly. A selected
`RefSurface` is expanded through its faces to its owning surface bodies only.
Unrelated edges/features still require an explicit whole-component action.
Surface mass still requires thickness/material or the existing weightless option;
accepting a selection does not turn a sheet into a solid.
