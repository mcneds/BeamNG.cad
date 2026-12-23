---
name: rigidify
description: Test whether component-node flex changes a BeamNG vehicle response by bracing selected nodes to the moving frame in an isolated control/trial experiment.
---

# Rigidify

Use this intervention when motion at a particular mount or group of nodes could explain a response such as delayed front compression or steering under load. Name the suspected motion, the event where it matters and the vehicle channel it could change. Treat the frame as a rigid reference for this experiment. The braces themselves carry load and can distort the frame response.

Choose exact node IDs from the generated JBeam and confirm their owners in the manifest. Choose separated anchor nodes on the frame. For a suspension pickup, brace the **chassis side** of the joint so the link can still pivot. Cross-bracing an upright to the chassis removes suspension or steering travel too. If deliberately locking a moving part, describe the result as sensitivity to the combined motions removed. To isolate deformation within a moving component, use a reference that follows its intended rigid-body motion.

From the project root, copy the accepted setup into an isolated experiment using the helper. It reads a generated strict-JSON JBeam part inside a vehicle ZIP, checks that the brace directions span all three translations at each target, and writes a separate `rigidify-diagnostic.zip`. For example, substitute verified IDs and rates for the placeholders below.

```text
python .agents/skills/rigidify/scripts/brace_nodes.py VEHICLE.zip RUN_DIR --part PART_ID --targets MOUNT_NODE --anchors FRAME_A FRAME_B FRAME_C --spring N_PER_M --damp NS_PER_M
```

Use finite rates compatible with the lightest participating node and the physics timestep. Check the reported weakest direction. Confirm the package diff contains only the intended braces. Match the baseline's input, entry state and runtime. Check for preload, instability or damage, then measure how much motion was actually suppressed under load. If needed, use a second stable rate to check convergence.

Fit the moving frame pose from separate chassis witness nodes. Compare target displacement in that coordinate system, frame distortion near the anchors, intended joint travel, and the vehicle response across repeats. Plot the unbraced and braced traces with the event marked. A vehicle change alongside suppressed node motion localizes a sensitive load path. Little change after strong suppression bounds its contribution for that maneuver. Continued target motion, changed joint motion or substantial frame distortion limits attribution.

**Diagnostic use only.** Keep braces out of the accepted vehicle, generator defaults and add-in. Braced runs cannot qualify frame response, close a physical criterion or serve as the proposed repair. Carry a positive result back to the unbraced model and test a change supported by the real component, joint or mounting geometry.
