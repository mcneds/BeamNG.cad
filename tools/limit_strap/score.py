"""Score the two fixed pulls recorded by the limit strap Drive fixture."""
import csv
import json
import math
from pathlib import Path
from statistics import fmean
import sys


def score_case(rows, damping):
    if len(rows) != 22000:
        raise ValueError("Expected 11 seconds at 2 kHz per strap")
    for tick, row in enumerate(rows, 1):
        if (row["tick"] != tick or abs(row["time"] - tick / 2000) > 1e-6
                or not all(map(math.isfinite, row.values()))):
            raise ValueError(f"Invalid sample at tick {tick}")

    def window(start, end):
        return rows[round(start * 2000):round(end * 2000)]

    def spring(row):
        return 20000 * max(row["span"] - .45, 0)

    def error(row):
        return row["pull"] - spring(row) - damping * max(row["velocity"], 0)

    slack = max(abs(r["stress"]) for r in rows if r["span"] < .4499)
    compressed = window(1.3, 1.8)
    unloaded = all(abs(r["span"] - .30) < .0005 and abs(r["pull"]) <= 1 for r in compressed)
    residual = max(abs(r["stress"] - spring(r)) for r in rows)
    passed = unloaded and slack <= 1 and residual <= 3
    pulls = []
    for start, hold, end in [(2, 4, 5), (7, 8, 9)]:
        opening = window(start, hold)
        engagement = next((r["span"] for r in opening if r["stress"] > 1), None)
        if engagement is None:
            raise ValueError(f"No engagement on pull starting at {start} s")
        steady = window(hold + .3, hold + .8)
        span = fmean(r["span"] for r in steady)
        force = fmean(r["pull"] for r in steady)
        if span <= .45:
            raise ValueError(f"No sustained extension at {hold} s")
        stiffness = force / (span - .45)
        static_error = max(abs(r["pull"] - spring(r)) for r in steady)
        # Away from reversals the actuator balances spring plus damping.
        extending = window(hold - .12, hold - .03)
        returning = window(end + .06, end + .12)
        dynamic_error = max(abs(error(r)) for r in extending + returning)
        added = fmean(r["pull"] - r["stress"] for r in extending)
        speed = fmean(r["velocity"] for r in extending)
        release = window(end + 1.3, end + 1.8)
        passed &= (abs(engagement - .45) <= .0005 and abs(stiffness - 20000) <= 400
                   and static_error <= 2 and dynamic_error <= 3 and speed > .06
                   and all(r["span"] > .45 and r["velocity"] > .06 for r in extending)
                   and all(r["velocity"] < -.05 and r["span"] > .45 for r in returning)
                   and all(r["span"] < .4 and abs(r["pull"]) <= 1 for r in release))
        pulls.append(dict(engagement_m=engagement, held_span_m=span, held_force_N=force,
                          stiffness_N_m=stiffness, static_error_N=static_error,
                          speed_m_s=speed, pull_minus_spring_N=added, dynamic_error_N=dynamic_error))
    return dict(passed=passed, compressed_unloaded=unloaded, peak_slack_N=slack, peak_spring_error_N=residual, pulls=pulls)


def score(folder):
    job = json.loads((folder / "job.json").read_bytes())
    session = json.loads((folder / "session.json").read_bytes())
    done = json.loads((folder / "completion.json").read_bytes())
    if (job["model"] != "cad_strap_probe" or job["duration"] != 11 or job["gravity"] != 0
            or job["session_id"] != session["session_id"] or abs(done["simulated_seconds"] - 11) > 1e-6
            or done["status"] != "completed" or done["job_id"] != job["id"]
            or done["session_id"] != job["session_id"]):
        raise ValueError("Missing or mismatched completion")
    cases = {0: [], 200: []}
    with (folder / "telemetry.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row.pop("broken") != "false":
                raise ValueError("Broken strap")
            cases[int(row.pop("case"))].append({k: float(v) for k, v in row.items()})
    return {d: score_case(rows, d) for d, rows in cases.items()}


if __name__ == "__main__":
    results = score(Path(sys.argv[1]))
    print(json.dumps(results, indent=2))
    sys.exit(0 if all(r["passed"] for r in results.values()) else 1)
