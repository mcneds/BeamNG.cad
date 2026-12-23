---
title: "Suspension, wheels and drivetrain setup"
description: "Suspension, wheels and drivetrain setup — beamng.cad documentation."
sidebar:
  order: 11
---

Start with a tagged inventory and [reviewed joints](/guides/joints/). Choose a template that matches actual hardware; a similar-looking mesh is insufficient.

## Choose the topology

On **Vehicle setup → Layout**, select the front and rear suspension, then click
**Apply vehicle setup**. Complete the required groups and resolve
**OUTSIDE CURRENT SETUP** tags. The [driveline graph](/guides/shafts/) selects
the powered hubs. The suspension template supplies the wheel-side location
and motion for their halfshafts.

Two rear layouts with radius rods have different freedoms:

- **Trailing arm + 2 radius rods + toe link:** two chassis ball centres define the arm hinge; a ball joint connects the arm and carrier.
- **Ball-pivot trailing arm + 2 radius rods + hinged upright + toe link:** one chassis ball supports the arm; the upright is hinged to the arm.

Do not substitute one for the other. Review native geometry and the requested hardpoints using the [reference skeleton](/guides/reference-skeleton/).

## Enter actual physical inputs

1. Capture pivot centres, wheel bearing axes and spring/damper eyes in **Joints**.
   In **Joints → Suspension Setup**, [set the rack slide direction](/guides/joints/#set-up-the-steering-rack)
   from points or a reviewed native mate.
2. Set wheel radius, width and pressure from reviewed inputs. In **Materials → Physical properties**, open each wheel group and enable **Use CAD wheel body roles**. Assign each owned body to **Tire**, **Rim**, **Rotating hub** or **Brake rotor** and verify its SolidWorks material in **Material audit**. Assign stationary brake hardware to the upright or other physical wheel carrier in **Components**.
   If a solid tire wobbles as it rotates, **Tire (align mesh to axle)** places its visual mesh on the authored axle using its native CAD spin axis. It preserves the tire's shape, axial offset and material mass. This option requires a rotationally symmetric CAD tire and its own exported appearance. Generate the vehicle or update the wheel's appearance to apply the change. The pressure wheel already rotates about the authored axle.
3. Review [spring settings](/guides/coilovers/) for each corner in **Suspension Setup**.
   Review damper settings and travel limits against your hardware.
4. Set CVT ratio range, reductions, front output ratio/direction and reverse arrangement to match the drivetrain.
5. For multi-section shafts, declare supported joints and explicit plunge; see [Shafts and carriers](/guides/shafts/).
6. Include these mounts in a fresh frame calibration, then regenerate physics.

Each reviewed corner creates one pressure wheel. The tire nodes carry the CAD tire mass, and the hub nodes carry the CAD rim, rotating hub and rotor masses. The chosen tire and rim dimensions set the ring radii, so the package reports any difference between CAD spin inertia and the generated rings. Existing groups without body roles retain their legacy mass model. If an assignment changes the owned body IDs, review that wheel's roles before generation.

A CAD material on a tire supplies its density for mass calculations. The **Tire** body role determines which mass enters the pressure wheel. The tire's simulated spring rates and grip use separate inputs. A surface explicitly excluded from mass can accompany a physical rotor, for example. Each assigned role still needs a positive total mass.

## Check the loaded supports

The standard vehicle build brings loaded nodes up to a 2 kg minimum. Narrow wishbone pivot spacing can require a higher target. The wheel axle nodes, steering rack rail supports, sliding nodes and actuator endpoints are included. When the CAD mass at a node falls short, the build reports the difference as numerical support mass and includes it in simulated dry mass and suspension loads. The build manifest lists the target, CAD contribution and final weight for each loaded node under `numerical_mass.nodes`.

The native articulation recording checks compiled support weights and compares toe and hub travel against the CAD linkage. Ground settling is a separate test. Both matter when choosing a vehicle package for driving.

## Ride pose and preload

An assembly saved in free space may not show the loaded ride position. Automatic preload uses a common left/right hub height per axle by default. It solves the existing linkage there; it does not move hardpoints or change tie-rod lengths.

`front_ride_hub_height_m` and `rear_ride_hub_height_m` specify this reference in vehicle coordinates. Without them, mean captured axle height is provisional. Set `level_axle_ride_height=false` only when the individual saved poses are intentionally loaded ride positions.

Optional `front_alignment_toe_in_deg` and `rear_alignment_toe_in_deg` change link rest lengths. Positive values mean toe-in. They are explicit physical setup changes; omit them to retain captured lengths.

## Engine profile

For a driving test, open **Vehicle Configuration → Parts → Engine tune** and select **Baja SAE restricted (10 hp)**. The default empty slot uses the project's original engine settings for comparison runs. The optional tune scales the restricted CH440 torque curve to a nominal 10 mechanical hp at the crank and applies the CH440 idle and governor settings. The unrestricted engine rating is 14 hp.

`engine_profile: "baja_na_ch440_2026"` selects the project's sourced restricted CH440 curve. It does not determine CVT calibration, drivetrain losses, inertia or clutch hardware. Read generation warnings about missing inputs and engagement/idle conflicts. The source evidence is retained locally in `docs/evidence/baja-na-ch440-2026.json`.

## Expected result

The new manifest should identify the selected mechanism, actual inputs and remaining approximations. Run settle, supported drivetrain and articulation pilots before the full acceptance suite. A linkage solve, successful package or synthetic reference image is not proof of real-vehicle qualification.

