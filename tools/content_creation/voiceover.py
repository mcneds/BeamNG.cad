"""Inspect a microphone take for silence or export a loudness-matched narrated MP4 with the picture stream intact."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


def video_duration(path):
    report = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=duration:format=duration", "-of", "json", str(path),
    ])
    info = json.loads(report)
    if not info["streams"]:
        raise ValueError(f"No video stream in {path}")
    return float(info["streams"][0].get("duration", info["format"]["duration"]))


def measure(take):
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", str(take),
        "-map", "0:a:0", "-af", "loudnorm=I=-16:LRA=11:TP=-2:print_format=json",
        "-f", "null", "-",
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    start = result.stderr.rfind("{")
    report, _ = json.JSONDecoder().raw_decode(result.stderr[start:])
    timestamps = re.findall(r"^out_time_us=(\d+)$", result.stdout, re.M)
    return report, int(timestamps[-1]) / 1_000_000


def gain_filter(edits, duration):
    """Apply short fades inside reviewed, non-overlapping intervals on the take clock."""
    windows = []
    previous_end = 0.0
    for edit in edits:
        start, end, gain = (float(edit[k]) for k in ("start", "end", "gain_db"))
        if not (previous_end <= start < end <= duration and math.isfinite(gain) and gain <= 0):
            raise ValueError(f"Invalid gain edit: {edit}")
        fade = min(.035, (end - start) / 2)
        depth = 1 - 10 ** (gain / 20)
        windows.append(f"{depth}*clip(min((t-{start})/{fade},({end}-t)/{fade}),0,1)")
        previous_end = end
    if not windows:
        return ""
    return ",asetnsamples=n=240:p=0,volume='1-" + "-".join(windows) + "':eval=frame"


def export(picture, take, output, report, duration, gain_db, edits):
    if output.exists():
        raise FileExistsError(f"Choose a new export path: {output}")
    if not math.isfinite(float(report["input_i"])):
        raise ValueError("No measurable programme loudness. Check the microphone take before exporting.")
    length = video_duration(picture)
    if abs(length - duration) > .35:
        raise ValueError(f"Picture is {length:.2f} s and take is {duration:.2f} s. Align the take first.")
    output.parent.mkdir(parents=True, exist_ok=True)
    levels = (
        "loudnorm=I=-16:LRA=11:TP=-2"
        f":measured_I={report['input_i']}:measured_LRA={report['input_lra']}"
        f":measured_TP={report['input_tp']}:measured_thresh={report['input_thresh']}"
        f":offset={report['target_offset']},volume={gain_db}dB,aresample=48000"
        + gain_filter(edits, duration) + ",apad"
    )
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "export.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(picture), "-i", str(take),
            "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-c:v", "copy",
            "-af", levels, "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-t", str(length), "-movflags", "+faststart", str(stage),
        ], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(stage),
                        "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"], check=True)
        os.link(stage, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take", type=Path)
    parser.add_argument("--picture", type=Path, help="Picture-locked cut at the same time origin")
    parser.add_argument("--output", type=Path, help="New narrated MP4 path")
    parser.add_argument("--gain-db", type=float, default=0,
                        help="Trim narration after loudness matching, for example -5")
    parser.add_argument("--gain-edits", type=Path,
                        help="JSON array with start/end in take seconds and gain_db per interval")
    args = parser.parse_args()
    if bool(args.picture) != bool(args.output):
        parser.error("--picture and --output go together")
    if not math.isfinite(args.gain_db) or args.gain_db > 0:
        parser.error("--gain-db must be a finite attenuation in dB (zero or less)")
    report, duration = measure(args.take)
    print(f"{duration:.2f} s, {report['input_i']} LUFS integrated, {report['input_tp']} dBTP")
    if args.picture:
        edits = json.loads(args.gain_edits.read_text(encoding="utf-8-sig")) if args.gain_edits else []
        export(args.picture, args.take, args.output, report, duration, args.gain_db, edits)
        print(args.output)


if __name__ == "__main__":
    main()
