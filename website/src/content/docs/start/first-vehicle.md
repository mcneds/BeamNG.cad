---
title: "Your first CAD vehicle"
description: "Tag, review, calibrate, package and verify an assembly without confusing appearance with physics."
sidebar:
  order: 5
---

Start with the [add-in installed](/start/install/) and [settings configured](/start/settings/).
Assign the bodies in your assembly to CAD groups, then export the inventory.
Check that each physical body belongs to one group and review the suspension
hardpoints before building the frame and vehicle. If you put your meshes on
the example vehicle, driving tests will measure the example vehicle's physics.

1. Save the assembly in its intended configuration. In **Settings**, choose a
   **Build directory** on a drive with sufficient free space and leave **Save full build report** unchecked unless
   a full recording is needed. Check material assignments in SolidWorks. Keep
   the assembly's preparation and project JSON files beside it.
2. In **Frame**, use the current frame selection and check its body list.
   Save that assignment; wait to prepare/calibrate the final frame until its
   mounting plan has been reviewed.
3. In **Project**, choose **New from CAD...**, select the authoring method and
   save a separate project filename. Native CAD authoring is recommended;
   reviewed mounting JSON remains supported. Open **Vehicle layout and project tools...**
   and choose the suspension layout for your assembly. The example uses front
   double wishbones and rear trailing arms. To follow its four-wheel-drive
   layout, open [Driveline](/guides/shafts/) and choose **Load 4WD sample**.
   The separate project keeps an existing appearance trial intact. The new
   project lists the required groups with empty assignments and a distinct mod
   identity; no mesh, physical package or hardpoint coordinates are imported.
   **Apply vehicle setup** adds any required rows after changing the layout. Open **CAD checklist** for the frame, suspension, steering and wheel groups. Create and
   assign the housing and **Driveshaft** groups needed for your graph. In
   **Driveline → Palette → CAD groups**, drag housings onto device boxes and
   **Driveshaft** groups onto their wires. On each simplified shaft wire, choose
   **Measure shaft** to capture the curved cylinder and the input and output caps
   in torque order. Capture device port datums separately where prompted.
4. Under **Components → CAD assignment**, select an unassigned group row, pick
   its CAD bodies or instances, and use **Set to selected**. This saves
   into that row. Repeating the action replaces its selection. Use **New
   component** to add another group, such as a panel or a shaft section. Choose
   its role and name, click **Create new group**, then assign its CAD.
   **Assign whole components** explicitly expands to their
   owning instances. For the frame, use **Use saved frame**. Each body has one
   physical owner; independently moving arms, wheels and panels need separate
   groups. Name repeated panels individually. For surfaces, use **Materials →
   Physical properties** to save sheet thickness or exclude surface mass.
   A weightless skin follows its physical parent and has no independent
   breakaway. Check the material assigned to a weighted sheet in
   [Material audit](/guides/components/#solidworks-materials).
5. In **Build**, choose **Refresh tagged CAD** and correct missing roles,
   duplicate ownership, unresolved references and material errors. **Stop here
   for the first review.** The **Log** gives the project and inventory paths
   (`<assembly>.beamng-project.json` and its `.inventory.json` inventory report). Keep
   their referenced export directories available. Review actual pivot centres,
   wheel axes and dimensions, spring/damper endpoints, mounts, travel and the
   CVT/differential ratio and reverse arrangement against that inventory.
   The tested example's coordinates and ratios are not defaults for your car.
6. Open **Joints** in the current assembly to capture your existing CAD
   hardpoints. If you need a separate assembly to author native references
   and mates, open **Create companion copy...** under **Companion**. Open **Project**
   to see which CAD assembly and vehicle project are selected for the source and its companion.
   This saves copied parts and a separate project in a dated subfolder. Use
   **Open companion** for an existing linked copy and
   [update it](/guides/companion/#updating-the-companion-after-tagging-changes)
   after changing source assignments.
7. In **Joints → Definition**, set **Definition mode** to **Authored CAD joints**
   for CAD authoring. Return to the **Joints** tab to capture the required
   hardpoints and review any native mates. Set up the springs and rack in
   **Suspension Setup** and follow the [joint and fastener workflow](/guides/joints/).
   Review the remaining settings in **Definition → Physical parameters**.
   If you have reviewed JSON,
   choose **Reviewed template definition** and **Load template hardpoints** in
   **Definition**. In Project tools, **Open joint definition** opens the same tab.
   Run **Check definition** there to find missing or incompatible inputs. You can
   preview the frame while doing this work. Once inputs are ready, prepare the hull
   and choose **Accept hull / review fixtures** to check the mounting plan.
   Approve the fixtures, **Calibrate CAD frame**, then **Package calibrated mod**.
   Changing the mounting plan later requires fresh calibration.
8. Return to **Build → Regenerate physics / package**. This builds the
   full vehicle from your CAD properties and reviewed template. Check its receipt
   and `manifest.json`. Without a complete authored or imported definition, the component builder is
   not a complete drivable-vehicle generator.
9. In **Verify**, use **Check archive spawn** to load the exact ZIP in an
   isolated BeamNG profile. The result confirms the vehicle and its expected
   nodes and powertrain devices loaded. For a shorter scenario pilot, run
   **settle, supported drivetrain and articulation** using the command below.
   Inspect the resting wheel orientation, suspension motion and captures.
   **Verify scenarios** runs the full 24-test suite. Use **Manage project mod**
   to install the reviewed package once those checks pass.

From the project root, set the paths for your installation and the new build:

```powershell
$calibrationPython = 'C:\BeamNGCad\venv\Scripts\python.exe'
$game = 'D:\SteamLibrary\steamapps\common\BeamNG.drive'
$profile = 'C:\BeamNGCad\harness'
$manifest = 'C:\BeamNGCad\builds\vehicle\manifest.json'
& $calibrationPython tools/test-synthetic-vehicle.py $manifest --scenario settle supported articulation --game $game --profile $profile
```

Despite its historical filename, this pilot tool consumes the exported-vehicle
manifest, not a fixed synthetic frame. Always pass your own game and isolated profile paths as shown.
It stops on failure and records `pilot-verification.json` beside the manifest.
Successful reports are compacted by default; failures retain diagnostic evidence.
