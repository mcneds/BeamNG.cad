# Limit strap engagement in Drive

This development check runs the final saved project from [Test-LimitStrap.ps1](../Test-LimitStrap.ps1). It uses the add-in bundle's strap compiler, the two measured pin positions and a fixed axial loading fixture. It does not install a vehicle, simulate a complete suspension, model webbing failure or expose an automation operation.

## Reproduce

Use a registration-disabled build and run the SolidWorks check as described in the [testing guide](../../website/src/content/docs/contributors/testing.md#limit-strap-response). Retain the entire native output folder. Its final project contains the API edit made after the initial strap row was checked. The IDs can differ between those two steps.

Reserve Drive and use a separate background desktop. From the checkout, using the harness Python environment, set the absolute paths to the bundle, native output directory, Drive directory containing Bin64 and background desktop launcher. Run the following in one PowerShell invocation.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName strap-response
python $launcher (Get-Command python).Source -B tools/limit_strap/record.py $bundle $native $game
```

Use the development desktop launcher from a current checkout when testing a revision without it. The runner uses a fresh profile under the run, with normal Drive graphics by default. Append `--no-ui` to test that mode separately. Inspect the exit status and log even after a complete recording. To rescore without Drive, run `python tools/limit_strap/score.py <run>/evidence`. Keep CAD references and raw recordings private.

## Acceptance

Two independent pairs of 20 kg pins start 400 mm apart in zero gravity. Each pair receives the same displacement command through force actuators. The second is a translated control with extension damping set to 200 N s/m. The saved input has zero damping. The actuator target differs from the measured span under load.

- Require 22,000 consecutive, finite samples per pair in 11 seconds, matching job and session, with no broken beam.
- At 300 mm the actuator must unload within 1 N. Check for less than or equal to 1 N spring load below 449.9 mm and on release. On both pulls the first spring force above 1 N must occur within 0.5 mm of 450 mm.
- Compare spring stress on every tick with 20,000 N/m times positive stretch beyond 450 mm, within 3 N. During holds require actuator force within 2 N and stiffness within 2 percent.
- During steady extension and return compare the actuator reaction to spring force plus damping times positive separation speed, within 3 N. Use the constant-speed windows in [score.py](score.py) to exclude pin acceleration at reversals. Drive's logged stress channels alone do not resolve the extra damping force here.

## December 14, 2026 comparison

Drive 0.40.6.0.312033, no UI, identical saved two-occurrence project and load sequence. The generator on `ca2069f` applied an extra 1,000 N on engagement, counting all 50 mm of slack as stretch. Both pulls switched repeatedly between unloaded and loaded near the threshold. Moving that slack into the beam's resting length removed the step. The corrected peak spring error was under 0.001 N. The extra actuator load from enabling damping was 15.45 N and 18.18 N at 0.0773 and 0.0909 m/s. The peak dynamic force error was 1.37 N or less. Both recordings completed before Drive reported a shutdown crash.

| SHA-256 | Artifact |
| --- | --- |
| `f77093e1df09db4e5144162ab2eca8cf820f81505a69d6da0deec6ea7f840720` | Saved project used for both runs |
| `cec231697022e5267cf2eaa68bfe258367e951fbc70b03b348fd9b153d87ab48` | Corrected bundled limit_straps.py |
| `658e2dc4a848663827c2dc650834407910feeead284eb9e42ac0e117a3511e0b` | Corrected fixture JBeam |
| `82b27a311dbf6701cb2c1347398e8890f382bc6c0c9ab185bf6e42e84d1b8c5a` | Baseline telemetry |
| `36c8ae2ba6274d3ba594308c71ce3b98c42ece0cd448429add48d1d6f63b5e21` | Corrected telemetry |

Each new SolidWorks project receives fresh identities. Compare the row settings and scores across builds, and retain the hashes for each run.
