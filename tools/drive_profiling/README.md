# Rendered-frame profiling

Use the sampler and reducer to inspect rendered-frame intervals and the elapsed
cost of one game-engine Lua callback. These are development tools. They do not
launch BeamNG, build a fixture, install a mod or score physical behavior.

## Read archived timings

The reducer needs only Python's standard library:

```powershell
python -B -S tools/drive_profiling/summarize.py "PATH/TO/perf.json"
python -B -S tools/drive_profiling/summarize.py "PATH/TO/run" --window 2 4
```

Each argument can identify a JSON file, a directory containing `perf.json`, or a
directory whose immediate child directories contain `perf.json`. Several paths
can be supplied together. The command reads the recordings and prints JSON to
standard output. It does not modify inputs or create output files. Put any
redirected report in a new private run directory outside the source recordings.
Reported source paths belong to local evidence and need review before sharing.

Each result identifies the source and job, case, selected frame count, median
and p95 frame interval, and median and p95 callback cost in milliseconds. The
p95 uses inclusive interpolation. `--window START_S END_S` selects samples on
the simulation clock, including the start and excluding the end. Multiple
rendered frames at the same simulation time remain separate observations.
At least two selected samples are required. Unknown schemas, missing job
identity, nonfinite or negative timings, and decreasing sample times are refused.

The reducer accepts `beamng.cad.frame-profile/v1` records with these columns:

```json
{
  "format": "beamng.cad.frame-profile/v1",
  "id": "example-trial",
  "session_id": "example-owned-session",
  "case": "synthetic timing example",
  "window_s": [2, 4],
  "columns": ["simulation_s", "frame_ms", "update_ms"],
  "samples": [[2, 10, 0.4], [3, 12, 0.6]]
}
```

The numbers above illustrate the format. Historical unversioned strap timing
records with `id`, `count` and `samples` remain readable; reading them makes no
new claim about the fixture's force law.

## Instrument an owned fixture

Load [frame_sampler.lua](frame_sampler.lua) in the fixture's owned game-engine
extension. It uses BeamNG's `hptimer`; Python reduction can run with the game
closed. The sampler returns data in memory and does not choose paths or write
files. Its caller owns the session, fixture inputs, camera, serialization and
recording lifetime.

Create `frameSampler.new(jobId, sessionId, caseName, startSeconds, endSeconds)`
with a finite increasing measurement window. Call
`sampler.measure(simSeconds, dtReal, updateFeature)` once per rendered frame.
The callback runs on every invocation, including warm-up outside the selected
window. Pass a stable function and serialize `sampler.result()` once after the
window. Use the existing harness's ownership rules and a fresh private output
location; preserve source vehicles and archived recordings.

The frame interval includes delays before the next update. Callback cost is
elapsed game-thread time, including native calls; it is not GPU execution time.
Keep the scene, camera, motion and renderer settings fixed. Compare the same
fixture with the feature disabled, repeat trials in both orders, and distinguish
active from settled motion. Record runtime build, GPU, resolution, quality,
frame caps, instance count and trial spread beside any performance claim.

The fixed-input two-mount strap rig and its launcher are outside this source
slice. General fixture planning, strap tensile-law acceptance and native timing
qualification remain separate work. Neither tool is a shipped add-in sidecar or
a new public engineering API operation.
