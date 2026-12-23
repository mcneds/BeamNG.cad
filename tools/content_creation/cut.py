"""Retiming and editing for technical films. Assemble shot clips at a narration WPM while preserving camera and telemetry timing."""
import argparse
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from voiceover import video_duration


FPS = 30


def schedule(shot, wpm):
    phrases = []
    end = 0.0
    for cue in shot["phrases"]:
        text = cue["text"].strip()
        at = float(cue["at"]) if "at" in cue else end + float(cue.get("pause", .12))
        if not text or not math.isfinite(at) or at < end - .001:
            raise ValueError(f"Narration overlaps an anchor in {shot['title']}: {text}")
        end = at + len(text.split()) * 60 / wpm
        phrases.append({"text": text, "at": at})
    if not phrases:
        raise ValueError(f"Missing phrases in {shot['title']}")
    duration = float(shot.get("duration", end + .25))
    if not math.isfinite(duration) or duration < end - .001:
        raise ValueError(f"Narration exceeds the fixed duration in {shot['title']}")
    return phrases, math.ceil(duration * FPS - 1e-8)


def prepare_clip(source, shot, frames, dest):
    start = float(shot.get("in", 0))
    available = video_duration(source)
    finish = float(shot.get("out", available))
    if not 0 <= start < finish <= available + .001:
        raise ValueError(f"Invalid source range for {source}")
    duration = frames / FPS
    length = finish - start
    mode = shot.get("playback", "native")
    if mode == "native" and duration > length + .5 / FPS:
        raise ValueError(f"More native footage is needed for {shot['title']}")
    filters = [f"trim=duration={length:.8f}", "setpts=PTS-STARTPTS"]
    if mode == "stretch":
        filters.append(f"setpts=PTS*{duration / length:.10f}")
    elif mode in ("hold-first", "hold-last"):
        side = "start" if mode == "hold-first" else "stop"
        filters.append(f"tpad={side}_mode=clone:{side}_duration={max(0, duration-length):.8f}")
    elif mode != "native":
        raise ValueError(f"Unknown playback mode: {mode}")
    filters += [f"fps={FPS}", "scale=1280:720:force_original_aspect_ratio=decrease",
                "pad=1280:720:(ow-iw)/2:(oh-ih)/2", "setsar=1",
                "tpad=stop_mode=clone:stop_duration=0.1"]
    subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(source),
                    "-an", "-vf", ",".join(filters), "-frames:v", str(frames),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                    "-video_track_timescale", "15360", str(dest)], check=True)


def edit(manifest, output, wpm):
    spec = json.loads(manifest.read_text(encoding="utf-8-sig"))
    pace = float(spec["wpm"] if wpm is None else wpm)
    if not math.isfinite(pace) or pace <= 0 or not spec["shots"]:
        raise ValueError("Provide positive WPM and at least one shot")
    if output.exists():
        raise FileExistsError(f"Choose a new cut directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        result = work / "cut"
        result.mkdir()
        timing = []
        clips = []
        for i, shot in enumerate(spec["shots"]):
            phrases, frames = schedule(shot, pace)
            clip = work / f"clip{i}.mp4"
            prepare_clip(manifest.parent / shot["clip"], shot, frames, clip)
            if abs(video_duration(clip) - frames / FPS) > .001:
                raise ValueError(f"Incomplete clip for {shot['title']}")
            clips.append(f"file '{clip.name}'")
            timing.append({"title": shot["title"], "visual": shot.get("visual", ""),
                           "duration": frames / FPS, "phrases": phrases})
        listing = work / "edit.ffconcat"
        listing.write_text("\n".join(clips) + "\n", encoding="utf8")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c", "copy", "-movflags", "+faststart", str(result / "Picture.mp4")], check=True)
        (result / "timing.json").write_text(json.dumps(
            {"title": spec["title"], "wpm": pace, "shots": timing}, indent=2, ensure_ascii=False
        ) + "\n", encoding="utf8")
        result.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wpm", type=float)
    args = parser.parse_args()
    edit(args.manifest, args.output, args.wpm)

