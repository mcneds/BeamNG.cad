---
title: "Verify a generated package"
description: "Test a particular vehicle revision and distinguish a successful build, a complete recording, a passing scenario and physical qualification."
sidebar:
  order: 12
---

Start with the completed build directory for the revision you want to test. Use its `manifest.json` and a dedicated BeamNG harness profile. The [build receipt](/reference/files/#identify-the-package-you-tested) identifies the archive and manifest by hash.

## Choose the right check

| Check | Question it answers |
| --- | --- |
| Check archive spawn | Does the completed ZIP load in an isolated profile with the nodes and powertrain devices required by its manifest? |
| Vehicle pilot | Does the vehicle settle, run its drivetrain while supported, and articulate through the pilot scenarios? |
| Verify scenarios | Does this vehicle pass the complete repeated driving schedule? |
| Frame Quick | Do the spring instrument, idle, flex and torsion recordings pass the nondestructive screen? |
| Frame Full | How does the frame perform across the calibration case's full schedule, including damage and repeatability checks where supported? Welded-panel frames receive an elastic screen. |
| Attachment verification | How does the specified mount respond to loading, commanded release and force-driven release? |

## First vehicle pilot

From the repository root, substitute paths for your calibration Python interpreter, completed vehicle build, game installation and dedicated harness profile. Keep `static_frame_build.json` and its packaged ZIP with the manifest.

```powershell
$calibrationPython = 'C:\BeamNGCad\venv\Scripts\python.exe'
$manifest = 'C:\BeamNGCad\builds\vehicle\manifest.json'
$game = 'D:\SteamLibrary\steamapps\common\BeamNG.drive'
$profile = 'C:\BeamNGCad\harness'
& $calibrationPython tools/test-synthetic-vehicle.py $manifest --scenario settle supported articulation --game $game --profile $profile
```

The script accepts your exported vehicle manifest. By default the pilot stops at the first failed scenario and writes `pilot-verification.json` beside the manifest. Inspect wheel orientation at rest, suspension motion and the captures. If the pilot fails, read the failing run's checks and keep its diagnostics before making another revision.

## Full driving acceptance

**Verify scenarios** runs settle, supported drivetrain, articulation, acceleration, braking, reverse, left turn and right turn. Each scenario needs three passing recordings. The batch stops on the first failure. Read `tests/acceptance.json` for the required and completed run counts, individual results and manual review items.

## Read evidence and recover

| Question | Evidence to read |
| --- | --- |
| Did generation finish? | In the build receipt, `generation_status` records whether the package was generated. A new vehicle build can show `succeeded` while `recording_status` is still `not_run`. |
| Did the recorder finish? | Read each run's `recording_status`. A `completed` recording can contain measurements that fail a check. |
| Did the model pass its numerical checks? | For frame calibration, review the fit to the CAD reference and the geometry checks. For vehicle scenarios, read the run's `status`, `checks` and `metrics` to see which limits it met or missed. |
| What is qualified? | A passing full vehicle batch sets the build receipt's `qualification_status` to `template_acceptance_passed`. This covers the tested driving scenarios. CAD hardpoint accuracy and clearance through full travel need separate review. Claims about real material rupture or separation need physical evidence. |

A failed ordinary vehicle check marks the build's qualification as failed. A later passing pilot cannot restore full driving acceptance. Keep the manifest and the failed run together so a later build can be compared against the same scenario.

Successful runs may compact raw telemetry. For the command above, add `--save-report` before running if you need the raw samples later. Failures retain diagnostics. Once you have reviewed the result and its limits, follow [Package and install](/guides/install-package/).
