"""Build a timed teleprompter, microphone recorder, shot list and SRT captions for a picture-locked video."""
import argparse
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from voiceover import video_duration


def clock(seconds, subtitle=False):
    ms = round(seconds * 1000)
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    sec, ms = divmod(ms, 1000)
    if subtitle:
        return f"{hours:02}:{minutes:02}:{sec:02},{ms:03}"
    return f"{60 * hours + minutes}:{sec:02}"


def build(manifest, picture, output):
    spec = json.loads(manifest.read_text(encoding="utf-8-sig"))
    title = spec["title"]
    wpm = float(spec["wpm"])
    if not math.isfinite(wpm) or wpm <= 0:
        raise ValueError("wpm must be positive")
    word_time = 60 / wpm
    shots, words, cues = [], [], []
    notes = [title, f"Voiceover guide · {wpm:g} words per minute", ""]
    start = 0.0
    for shot in spec["shots"]:
        duration = float(shot["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError(f"Invalid shot duration: {shot['title']}")
        phrases, starts = [], []
        cursor = 0.0
        for cue in shot["phrases"]:
            line = cue["text"].strip()
            at = float(cue["at"]) if "at" in cue else cursor + float(cue.get("pause", .12))
            tokens = line.split()
            end = at + len(tokens) * word_time
            if not tokens or not math.isfinite(at) or at < cursor - .001 or end > duration + .001:
                raise ValueError(f"Cue outside its reading window in {shot['title']}: {line}")
            starts.extend(round(at + i * word_time, 6) for i in range(len(tokens)))
            cues.append((start + at, start + end, line))
            phrases.append(line)
            cursor = end
        if not phrases:
            raise ValueError(f"Missing narration in {shot['title']}")
        narration = " ".join(phrases)
        shot_end = start + duration
        visual = shot.get("visual", "")
        shots.append([start, shot_end, shot["title"], visual, narration])
        words.append(starts)
        notes.extend([f"{clock(start)}–{clock(shot_end)}  {shot['title']}", visual, "", narration, ""])
        start = shot_end

    if not shots or abs(video_duration(picture) - start) > .05:
        raise ValueError(f"Shot durations total {start:.3f} s and must match the picture")
    if output.exists():
        raise FileExistsError(f"Choose a new kit directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    data = {"title": title, "video": "Picture.mp4", "wpm": wpm, "shots": shots, "wordStarts": words}
    payload = json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
    template = Path(__file__).with_name("teleprompter.html").read_text(encoding="utf8")
    with TemporaryDirectory(dir=output.parent) as work:
        kit = Path(work) / "kit"
        kit.mkdir()
        shutil.copyfile(picture, kit / "Picture.mp4")
        (kit / "Teleprompter.html").write_text(template.replace("__DESK_DATA__", payload), encoding="utf8")
        (kit / "Script-and-shot-list.md").write_text("\n".join(notes), encoding="utf8")
        captions = [f"{i}\n{clock(a, True)} --> {clock(b, True)}\n{text}\n"
                    for i, (a, b, text) in enumerate(cues, 1)]
        (kit / "Voiceover-guide.srt").write_text("\n".join(captions), encoding="utf8")
        kit.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("picture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.manifest, args.picture, args.output)
