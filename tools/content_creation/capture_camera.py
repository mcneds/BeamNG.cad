"""Record a named Windows BeamNG camera window with a wall-clock to simulation-time mapping for telemetry overlays."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import time


def record(window, progress, output, duration, fps):
    if not math.isfinite(duration) or duration <= 0 or fps < 1:
        raise ValueError("Provide a positive recording duration and frame rate")
    if not progress.is_file():
        raise FileNotFoundError(progress)
    output.mkdir(parents=True, exist_ok=False)
    command = ["ffmpeg", "-hide_banner", "-f", "gdigrab", "-framerate", str(fps), "-draw_mouse", "0",
               "-i", f"title={window}", "-copyts", "-vf", "showinfo,crop=trunc(iw/2)*2:trunc(ih/2)*2,setpts=PTS-STARTPTS",
               "-an", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
               "-t", str(duration), str(output / "camera.mp4")]
    samples = []
    with (output / "capture.log").open("w") as log:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=log) as process:
            try:
                deadline = time.monotonic() + duration + 12
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        value = float(json.loads(progress.read_bytes())["simulated_seconds"])
                    except (OSError, KeyError, TypeError, ValueError):
                        time.sleep(.025)
                        continue
                    if math.isfinite(value):
                        samples.append([time.time(), value])
                    time.sleep(.025)
            finally:
                if process.poll() is None:
                    try:
                        process.communicate(b"q", timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                (output / "sync.json").write_text(json.dumps(samples), encoding="utf8")
    if process.returncode or len({v for _, v in samples}) < 2:
        raise RuntimeError(f"No usable synchronized capture. See {output / 'capture.log'}")
    print(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--window", required=True, help="Exact title of the game window")
    p.add_argument("--progress", required=True, type=Path, help="Recording job's live progress.json")
    p.add_argument("--seconds", required=True, type=float, help="Wall-clock seconds")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("output", type=Path, help="New capture directory")
    args = p.parse_args()
    record(args.window, args.progress, args.output, args.seconds, args.fps)

