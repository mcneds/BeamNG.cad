# Engineering video production

These are development tools. Run them from the repository root with Python, FFmpeg and ffprobe on PATH. Use the project storage launcher to create a run for outputs. A completed project can be rebuilt from its shot manifest, source clips and recording. Keep those inputs with the run.

Install the optional Python rendering and preview dependencies with `python -m pip install -r tools/content_creation/requirements.txt`. FFmpeg and ffprobe are separate executables. Camera capture uses Windows `gdigrab`; editing, recording-kit generation, rendering and audio export can run wherever their dependencies are installed. The recording desk needs a browser with microphone support.

Video file exports publish a completed staged file without replacing an existing destination, including one created during rendering. The output filesystem must support hard links (for example NTFS or ext4); unsupported filesystems fail without replacing another file.

To check the recording desk, install the handbook's Node dependencies (`npm ci` in `website`) and its pinned browser (`npx playwright install chromium` there), then run `node tools/content_creation/test_breath_breaks.cjs RUN_DIRECTORY` from the repository root. This generates synthetic picture and microphone inputs and verifies that breathing breaks do not enter the exported take.

## Create the picture and recording desk

A shot manifest uses seconds relative to the beginning of each shot. `clip` resolves relative to the manifest. Each phrase has spoken `text`. Set `at` to anchor its first word to a camera change or event, or set `pause` to leave space after the preceding phrase. Unanchored phrases default to a 0.12 s pause. The editor calculates shot duration from the words and WPM unless you give a fixed `duration`. It reports overlaps when a new pace cannot meet a fixed anchor.

```json
{
  "title": "Baja suspension verification",
  "wpm": 185,
  "shots": [{
    "title": "Front wheel travel",
    "clip": "whoops.mp4",
    "visual": "Mark the orange and green traces at three simulation seconds.",
    "playback": "native",
    "duration": 8,
    "phrases": [
      {"at": 0.1, "text": "Watch the front left wheel over both bumps."},
      {"at": 6, "text": "Here the traces separate."}
    ]
  }]
}
```

With a half-speed source, three simulation seconds occur six seconds into the video. Use `native` for filmed events. Use `stretch` for diagrams or `hold-first` and `hold-last` to extend a still endpoint. Optional `in` and `out` are seconds on the source clip. For a new WPM, adjust only anchors and fixed shot lengths that the revised read cannot meet.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName engineering-video
$run = $env:BEAMNG_CAD_RUN_ROOT
$tools = "tools/content_creation"
python "$tools/cut.py" $manifest "$run/cut" --wpm 185
python "$tools/recording_kit.py" "$run/cut/timing.json" "$run/cut/Picture.mp4" "$run/Recording kit"
python "$tools/preview.py" "$run/Recording kit/Teleprompter.html" --port 18743
```

Pass a new directory for each output. For an existing locked picture, start at `recording_kit.py` with the same manifest format, explicit shot durations, and the locked MP4. The desk also opens directly in Chrome. It provides microphone selection, a signal check, count-in, word highlighting, scene pickups and local take downloads. The SRT follows the planned read. Check actual speech timing before using it as publication captions.

The desk pauses at each clip change and shows **Breathe** with a countdown. Both playback and microphone recording resume automatically. The break defaults to one second. Adjust **Break between clips (seconds)** or enter zero for a continuous take. The desk joins the captured clips into one mono WAV using the picture timestamps. The WAV skips the breath breaks and can go straight into the narrated export.

## Source footage and engineering visuals

| Tool | Inputs and output |
| --- | --- |
| [capture_camera.py](capture_camera.py) | Record a named Windows game window and sample a running harness job’s `progress.json`. Produces `camera.mp4`, `sync.json` and the FFmpeg PTS log. Keep the matching job’s `drive.json` alongside them for its event epoch. The harness or driver controls the scenario and camera. |
| [telemetry_video.py](telemetry_video.py) | Combine that capture with two traces into a synchronized video. Input NPZ arrays are `t` and `measured`, plus `pt` and `expected`. Times are simulation seconds from the common event. Specify the measured channel, units, playback speed and optional discrepancy marker. |
| [assembly_video.py](assembly_video.py) | Render a tagged SolidWorks `project.snapshot.json` and its assembly-space STL exports. Use `--highlight` for a component role or `--spread` for an exploded assembly. |
| [structure_video.py](structure_video.py) | Use `wrap` for a saved CGAL case, `tune` for calibration endpoints, and `linkage` for a front double-wishbone sweep solved from the generated manifest. The calibration colour scale is shared between endpoints. |
| [Existing wrapping atlas](../generate-docs-wrap.py) and [graph builder](../generate-docs-graph.py) | Regenerate backend evidence when source geometry or algorithms change. The video renderer consumes saved outputs. |

For a saved wrapping case, run `python tools/content_creation/structure_video.py wrap website/public/assets/wrapping/a7-o100.json "$run/wrap.mp4"`. For the measured bump example, run `python tools/content_creation/telemetry_video.py $capture $trace "$run/whoops.mp4" --title "Full-width whoops" --channel "Front left wheel travel (mm)" --unit mm --duration 13 --speed .5 --zero --mark 3`. Use NumPy and OpenCV for rendered clips, VTK for CAD bodies, and the existing Python vehicle toolchain for the linkage solver.

## Make a thumbnail from project assets

[thumbnail.py](thumbnail.py) composites the source pixels into a 1920 × 1080 title card. Pass a gameplay image, or pass a video and `--at` in seconds. Use a transparent CAD render when available. `--key-left-edge` also works for a studio render whose left edge contains only the viewport background. Adjust `--focus X Y` to the vehicle's position in the footage (0–1) and `--zoom` to frame it. The tool uses Pillow and NumPy, plus FFmpeg for video frames.

```powershell
python "$tools/thumbnail.py" $cadRender $trailClip "$run/Thumbnail.jpg" --at 7.1 --title "From SOLIDWORKS" "to BeamNG" --team "UBC Baja" --logo $teamLogo --key-left-edge --focus 0.479 0.606 --zoom 1.51
```

Use `--partner-logo` to place a second wordmark beside the team in the header. Inspect the headline, logos and vehicle at feed size. Save the selected thumbnail beside the narrated MP4. Supply font files with `--font` and `--team-font` on systems without Bahnschrift and Segoe UI.

## Finish a recorded take

```powershell
python "$tools/voiceover.py" $take
python "$tools/voiceover.py" $take --picture "$run/cut/Picture.mp4" --output "$run/Narrated.mp4" --gain-db -5
python "$tools/preview.py" "$run/Narrated.mp4" --port 18744
```

The first command measures decoded duration, programme loudness and true peak. The export accepts a full take aligned to the picture start, copies the video stream, mixes AAC narration and decodes the finished file for verification. A near-zero time mismatch up to 0.35 s is padded or trimmed. Line up a pickup at the start time in its download name before mixing it with the full take.

`--gain-db` attenuates the level after loudness matching. For local corrections, pass `--gain-edits edits.json` with an ordered array such as `[{"start": 2.1, "end": 2.4, "gain_db": -6}]`. Times describe reviewed intervals in the actual recording. Each edit fades in and out within that interval. Compare a short section at the same speech level before deciding whether to re-record.

The preview server uses Flask and binds to loopback. Keep the process available while the owner uses the desk or reviews a film. For an A/B comparison, use `--include` to serve an additional sibling file.
