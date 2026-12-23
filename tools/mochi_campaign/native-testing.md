# Running native physics tests efficiently

Harness-owned profiles inside a development run keep compiled vehicle meshes warm for the whole batch. After the game exits, the session uses its profile lock to remove single-link `.cdae` files with a matching nonempty DAE in an installed mod. The profile's `artifact-cleanup.json` reports the file count, logical bytes, filesystem allocation released and skipped paths. On the next opening of an interrupted profile, the runner checks for a surviving native process before retrying cleanup. Persistent profiles keep their caches.

The campaign, landing and hub runners publish frozen ZIPs under `packages/sha256` in the configured development root. Each native job's `session.json` records the package hash and stored path. The game reads an independent copy. Finalization removes a session-created copy only after checking both it and the stored object. Keep the stored ZIP with the recording when transferring evidence to another drive.

Use one harness-owned Drive process for compatible tests. The campaign runner loads Small Grid once and retires the previous vehicle before issuing the next job. When you know the test matrix up front, submit it in one invocation with `--cases` and `--repeat`. When the next test depends on the previous result, use the warm worker below. [Campaign runner](run.py) · [Session lifecycle](../../dependencies/cad-calibration/Test%20Harness/frame_harness/session.py)

## Running from a pinned checkout

Older harness versions and custom launchers can affect the mouse even when their windows are hidden. On Windows, run those commands through the background desktop launcher from a current checkout. It starts the runner and its children on a desktop in a noninteractive window station, outside the window station that owns the mouse and keyboard. Set `$currentCheckout` to that checkout and `$python` to the full path of the experiment's interpreter. Run this from the pinned checkout after preparing its development storage.

```powershell
$launcher = Join-Path $currentCheckout 'dependencies/cad-calibration/Test Harness/frame_harness/background_desktop.py'
& $python -B $launcher $python -B tools/mochi_campaign/run.py $archive $manifestPath $profile $output --no-ui
```

Use the same prefix for a one-off Python runner and pass `-noui` when it starts Drive. Drive's web UI can hang while loading in a noninteractive window station. The current harness selects `-noui` automatically for its background Drive sessions. Rendering stays enabled. The launcher passes through output and the exit code and keeps the working directory.

## What has been measured

| Comparison | Result | Scope |
| --- | --- | --- |
| First job versus later jobs in one Drive process | 27.52 and 27.45 s to reach recording on the two launches. Median 3.27 s across the 54 warm jobs. | 14 maneuvers × 2 repeats × 2 arms. Times run from job submission to the first recording phase and exclude the preceding retirement. Local development run `constrained-tie-reserve-20261201-162918-dc952194`, `run.log` and per-case session receipts. |
| Two separate Drive workers versus two sequential launches | 54.67 s versus 95.39 s for two acceleration recordings, or 1.74× throughput. All four 500-row telemetry files had the same hash. | Drive 0.39.4.0, warm profiles, deterministic control timing and null rendering. Available physical memory fell to about 277 MiB. This measured separate processes, each with its own profile. [Benchmark evidence](../../docs/evidence/drive-worker-benchmark-20261009.json) |
| Tech without a GPU | The sealed Mochi spawned and returned 1,052 nodes totaling 342.799 kg. | BeamNG.tech 0.40.6.0 with BeamNGpy 1.37. This establishes that the package loaded and the sensor worked. It measures neither driving parity nor throughput. [Local smoke check](../../artifacts/mochi-driving-campaign/beamngpy-tech-20261129-155800/api-smoke.json) |

### Keeping a worker between batches

Use `--keep-open` for successive Mochi batches that share an archive, manifest, protocol, recorder and runtime. From the repository root, run the worker in one terminal. Use the same fixture paths and optional `--protocol` argument as the [campaign procedure](README.md).

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName mochi-warm
$worker = Join-Path $env:BEAMNG_CAD_RUN_ROOT 'worker'
$profile = Join-Path $env:BEAMNG_CAD_RUN_ROOT 'profile'
python -B tools/mochi_campaign/run.py $archive $manifestPath $profile $worker --keep-open
```

In a second terminal, set `$worker` to the worker directory printed at startup. Submit one batch at a time as results come in, then stop the worker when finished.

```powershell
python -B tools/mochi_campaign/run.py submit $worker left --cases step_left_6 --repeat 2
python -B tools/mochi_campaign/run.py submit $worker right --cases step_right_6 --repeat 2
python -B tools/mochi_campaign/run.py stop $worker
```

Each `submit` waits for the recording batch and prints its output directory. It exits with status 1 on failure. `batch-left` and `batch-right` each have their own `reference.json`, `protocol.json` and per-case receipts and recordings. Pass the relevant batch directory to the existing reducer and scorer. Use a new batch name for a retry.

The worker starts BeamNG on the first valid submission and holds the profile lock while the process is warm. It runs one car at a time, retires the car after each batch, and shuts down after five idle minutes by default. Use `--idle-seconds` to set a different window. After a lost process, stale heartbeat or failed reset, a later submission can start fresh. Stop the worker and start a new one for a different package, recorder, protocol or runtime, or for a check that requires a cold start. Use `--game` to select a Drive installation outside the default location.

### Running two tests on Small Grid

BeamNG gives each vehicle its own Lua VM. The map, simulation clock, pause state, gravity and collision geometry are shared. Today's bridge holds one job, vehicle ID, command file and status. Its spawn is at the origin and the campaign road builder replaces a named obstacle and reloads collisions. Moving a second car farther away addresses contact between the cars only. [Engine architecture](https://documentation.beamng.com/beamng_tech/architecture/) · [Current bridge](../../dependencies/cad-calibration/Test%20Harness/frame_harness/lua/session_bridge.lua)

The first same-world experiment should use two flat, straight maneuvers with the same world settings. Spawn by lane, address controls and completion by vehicle and job ID, and give each recorder its own output. Size lanes from the swept paths including stopping distance. Run A alone in lane A and B alone in lane B, then A+B and A+B with lanes swapped. Compare positions in lane-local coordinates. Check applied inputs, physics ticks, completeness, damage and scored telemetry against solo repeats. Record completed cases per wall minute including resets and failures, and peak memory. A shared world earns qualification only for the combinations that pass. Course rebuilds, pause/step, gravity changes and conflicting package versions belong in sequential jobs or separate processes.

## Running headless Tech

Append `--tech-no-gpu <TECH_HOME>` to the ordinary [campaign command](README.md). The argument is the installed Tech directory containing `Bin64`. Keep the profile and outputs on the development drive. The runner uses the same sealed package, native Lua controller and recorder, and records the actual executable and arguments in each case's `session.json`. This path needs no BeamNGpy server. The existing `--no-ui` switch selects a different mode.

Tech's `-headless` removes the window and web UI but still renders. The runner also passes `-gfx null` to skip rendering. Use a rendered run for screenshots, appearance, UI and camera-dependent sensors. For faster-than-real-time physics, benchmark deterministic timing with the foreground and background frame limiters disabled in the owned profile. Fix the simulation and controller clocks for the comparison. Several project controllers sample inputs in `updateGFX`, so changing callback timing can change the trajectory even at 2,000 Hz. Measure simulated seconds per wall second and completed cases per minute separately. [Headless and no-GPU modes](https://documentation.beamng.com/beamng_tech/headless_mode/) · [Deterministic timing](https://documentation.beamng.com/beamng_tech/deterministic_mode/)

## When Tech satisfies a Drive gate

For a physics-only check, qualify the execution mode once for the maneuver family and scored observables. Compare repeated rendered Drive baselines with repeated headless Tech runs using the same vehicle, map, inputs, controller, recorder and scoring limits. Record both builds, launch modes, actual solver tick (normally 0.5 ms), applied-control and sampling cadence, completion and damage. Require the paired differences to meet the declared tolerances and support the same gate decision. If the measured discrepancy could change a near-limit result, resolve that result in Drive.

Later changes within that scope can use the qualified Tech mode directly. Label the evidence **BeamNG.tech, Drive-equivalent for the named check**, and link the parity result. Recheck affected channels when the engine build, execution mode, controller, recorder or fixture behavior changes materially. Higher solver rates, Tech-only interventions that change the tested physics, and stripped diagnostic fixtures have their own scope.

Earlier 2,000 Hz comparisons using `-noui` met the 0.50 m path and 10 mm front-travel limits for left/right steering steps and a brake-turn. Chassis-fit yaw differed by 5.12–6.63 deg/s against a 5 deg/s limit. A separate 16-pair driveline study matched all compared channels exactly. [Steering comparison](../../artifacts/mochi-driving-campaign/matched-runtime-20261129-161038/report.md) · [Driveline comparison](../../artifacts/mochi-driving-campaign/matched-speed-20261201/drive-tech-parity.json)

On 2026-12-01 the sealed 6 m/s left steering step ran twice in no-GPU Tech and twice in rendered Drive, both build 0.40.6.0.312033. The graphics logs confirmed the null device and D3D12 respectively. Both modes reused one process for their two jobs. Each recording completed with zero damage, no reducer flags and 40 ms between samples taken every 80 physics steps. From submission to completion receipt, Tech took 76.9 s then 23.1 s. Drive took 118.9 s then 22.7 s. Each first job used a fresh profile. With one warm job per mode this shows no warm speed advantage for Tech.

Across all four Tech–Drive pairings, peak differences were 0.033 m/s in speed (limit 1), 0.094 m laterally (0.50), 0.276° roll (2), and 2.43/4.26 mm front left/right wheel travel (10). These channels passed for this maneuver and configuration. Chassis-fit yaw narrowly passed at 4.952 deg/s (5), with 4.611 deg/s between the Drive repeats alone. Use rendered Drive for a yaw decision close to the limit. The other maneuvers and driveline channels still need no-GPU comparisons. The development run `no-gpu-warm-parity-20261201-213439-f1f7d5ed` contains the two profiles, raw jobs, `score.py` and per-pair results in `comparison.json`.
