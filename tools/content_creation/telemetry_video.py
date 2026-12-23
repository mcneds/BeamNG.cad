"""Synchronize BeamNG camera footage to simulation time and plot a recorded channel against its reference prediction."""
import argparse
import json
from pathlib import Path
import re

import cv2
import numpy as np

from frames import caption, write_clip


def camera_clock(folder):
    samples = np.asarray(json.loads((folder / "sync.json").read_bytes()), dtype=float)
    log = (folder / "capture.log").read_text(errors="replace")
    base = re.search(r"config in time_base:\s*(\d+)/(\d+)", log)
    first = re.search(r"\bn:\s*0 pts:\s*(-?\d+)", log)
    if not base or not first:
        raise ValueError("Need the original capture.log containing FFmpeg showinfo and first input PTS")
    origin = int(first[1]) * int(base[1]) / int(base[2])
    if not np.isfinite(samples).all() or np.any(np.diff(samples, axis=0) < 0):
        raise ValueError("The capture contains a clock reset or a nonfinite sample")
    sim, first_indices = np.unique(samples[:, 1], return_index=True)
    return sim, samples[first_indices, 0] - origin


def render(args):
    with np.load(args.trace) as data:
        pairs = [(data["pt"], data["expected"]), (data["t"], data["measured"])]
    if not 0 < args.speed or not 0 < args.duration:
        raise ValueError("Playback speed and output duration must be positive")
    end = args.speed * args.duration
    traces = []
    for t, values in pairs:
        if (len(t) < 2 or t.shape != values.shape or not np.isfinite([t, values]).all()
                or np.any(np.diff(t) <= 0) or t[0] > .0001 or t[-1] < end - .0001):
            raise ValueError("Both event-relative traces must cover the selected interval")
        traces.append((t, values - np.interp(0, t, values) if args.zero else values))
    sim, video = camera_clock(args.capture)
    epoch = float(json.loads((args.capture / "drive.json").read_bytes())["epoch"])
    if sim[0] > epoch or sim[-1] < epoch + end - args.speed / 30:
        raise ValueError("Camera sync does not cover the chosen simulation interval")
    cap = cv2.VideoCapture(str(args.capture / "camera.mp4"))
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0 or np.interp(epoch, sim, video) < 0:
        raise ValueError("The launch precedes the first camera frame or the video is unreadable")
    visible = np.concatenate([np.interp(np.linspace(0, end, 1000), t, v) for t, v in traces])
    pad = max(float(np.ptp(visible)) * .10, 1)
    lo, hi = visible.min() - pad, visible.max() + pad
    orange, green = (106, 175, 255), (172, 221, 100)
    previous = -1
    frame = None

    def pixels(t, v):
        return np.int32(np.column_stack((831 + 405 * t / end, 511 - (v-lo) * 295 / (hi-lo))))

    def draw(seconds, progress):
        nonlocal previous, frame
        t = seconds * args.speed
        index = round(np.interp(epoch + t, sim, video) * fps)
        while previous < index:
            ok, frame = cap.read()
            if not ok:
                raise ValueError(f"Camera ended at frame {previous}")
            previous += 1
        im = np.full((720, 1280, 3), (30, 35, 23), np.uint8)
        caption(im, args.title, (38, 71), 1.15)
        h, w = frame.shape[:2]
        ratio = min(730 / w, 437 / h)
        resized = cv2.resize(frame, (round(w*ratio), round(h*ratio)), interpolation=cv2.INTER_AREA)
        h, w = resized.shape[:2]
        im[158:158+h, 38:38+w] = resized
        caption(im, args.channel, (812, 148))
        caption(im, "Prediction", (832, 185), .6, orange)
        caption(im, "Recording", (1040, 185), .6, green)
        for value in np.linspace(lo, hi, 4):
            y = int(pixels(np.array([0]), np.array([value]))[0, 1])
            cv2.line(im, (831, y), (1236, y), (75, 88, 76))
            caption(im, f"{value:.0f}", (771, y+5), .43)
        now = np.linspace(0, t, max(2, round(t*90)))
        for (x, y), color in zip(traces, [orange, green]):
            cv2.polylines(im, [pixels(now, np.interp(now, x, y))], False, color, 3, cv2.LINE_AA)
        caption(im, f"0                         {end:g} s", (828, 554), .66)
        caption(im, f"Simulation time   {t:.2f} s", (38, 645))
        if args.mark is not None and t >= args.mark:
            vals = [np.interp(args.mark, x, y) for x, y in traces]
            pts = pixels(np.full(2, args.mark), np.array(vals))
            cv2.line(im, tuple(pts[0]), tuple(pts[1]), (235, 239, 223), 2)
            caption(im, f"At {args.mark:g} s   {vals[1]-vals[0]:+.1f} {args.unit}", (821, 631))
        return im

    try:
        if args.mark is not None and not 0 <= args.mark < end:
            raise ValueError("Marker must fall inside the displayed simulation interval")
        write_clip(args.output, args.duration, draw)
    finally:
        cap.release()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture", type=Path, help="camera.mp4, sync.json, capture.log and drive.json")
    p.add_argument("trace", type=Path, help="NPZ: pt/expected and t/measured arrays in event-relative seconds")
    p.add_argument("output", type=Path)
    p.add_argument("--title", required=True)
    p.add_argument("--channel", required=True)
    p.add_argument("--unit", required=True)
    p.add_argument("--duration", required=True, type=float, help="Output seconds")
    p.add_argument("--speed", type=float, default=1, help="Simulation seconds per output second")
    p.add_argument("--zero", action="store_true", help="Subtract each trace's own value at event origin")
    p.add_argument("--mark", type=float, help="Mark recorded minus predicted at this simulation second")
    render(p.parse_args())

