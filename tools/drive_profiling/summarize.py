"""Report rendered frame time and timed Lua update cost from archived Drive profiling runs."""
import argparse
import json
import math
from pathlib import Path
import statistics

FORMAT = "beamng.cad.frame-profile/v1"
COLUMNS = ["simulation_s", "frame_ms", "update_ms"]


def summarize(profile, window=None):
    if profile.get("format") == FORMAT:
        if profile.get("columns") != COLUMNS or not profile.get("case"):
            raise ValueError("Incomplete frame-profile schema")
        case = profile["case"]
    elif "format" not in profile and "count" in profile:
        case = f"{profile['count']} straps"
    else:
        raise ValueError("Unknown frame profile format")
    if not profile.get("id"):
        raise ValueError("Missing job identity")

    frames, updates = [], []
    previous = -math.inf
    for row in profile["samples"]:
        if len(row) != 3 or not all(type(v) in (float, int) and math.isfinite(v) for v in row):
            raise ValueError("Expected three finite timing values per frame")
        sim, frame, update = row
        if sim < previous or frame < 0 or update < 0:
            raise ValueError("Invalid sample order or negative duration")
        previous = sim
        if window is None or window[0] <= sim < window[1]:
            frames.append(frame)
            updates.append(update)
    if len(frames) < 2:
        raise ValueError("Fewer than two frames in the requested interval")

    def p95(values):
        return statistics.quantiles(values, n=100, method="inclusive")[94]

    return dict(job_id=profile["id"], case=case, frames=len(frames),
                frame_median_ms=statistics.median(frames), frame_p95_ms=p95(frames),
                update_median_ms=statistics.median(updates), update_p95_ms=p95(updates))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="perf.json or its run/evidence directory")
    parser.add_argument("--window", type=float, nargs=2, metavar=("START_S", "END_S"))
    args = parser.parse_args()
    if args.window and not (all(math.isfinite(v) for v in args.window) and args.window[0] < args.window[1]):
        parser.error("Use a finite increasing simulation-time window")
    rows = []
    for path in args.paths:
        if path.is_file():
            files = [path]
        elif (path / "perf.json").is_file():
            files = [path / "perf.json"]
        else:
            files = sorted(path.glob("*/perf.json"))
        if not files:
            parser.error(f"No archived frame profiles at {path}")
        for file in files:
            try:
                row = summarize(json.loads(file.read_bytes()), args.window)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                parser.error(f"{file}: {exc}")
            rows.append(dict(source=str(file), **row))
    print(json.dumps(rows, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
