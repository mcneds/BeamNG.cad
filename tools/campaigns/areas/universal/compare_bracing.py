"""Localize topology differences before the numerical fit. Never change either input."""
from collections import Counter
from fractions import Fraction
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from check_seat_camera import ARCHIVE_SHA, FIXTURE, digest


def positions(part):
    rows = [row for row in part["nodes"][1:] if isinstance(row, list)]
    points = {row[0]: row[1:4] for row in rows}
    if not points or len(points) != len(rows):
        raise ValueError("Check frame node IDs")
    return points


def edges(part):
    return Counter(tuple(sorted(row[:2])) for row in part["beams"][1:] if isinstance(row, list))


def fused_norm(vector):
    # Model one binary64 rounding per multiply-add, even on Python without math.fma.
    total = 0.0
    for coordinate in vector:
        value = Fraction(float(coordinate))
        total = float(value * value + Fraction(total))
    return math.sqrt(total)


def lever(points, bar, norm=np.linalg.norm):
    # Re-evaluate the minimum lever in frame_harness.torsion.add_frame_bracing.
    a, b, c, target = (np.asarray(points[key]) for key in bar)
    axis = c - b
    return float(min(norm(np.cross(v, axis)) / norm(axis) for v in (a - b, target - c)))


def compare(generated, destination):
    archive = FIXTURE / "capture.zip"
    if digest(archive) != ARCHIVE_SHA:
        raise ValueError("Review the changed Roadster archive")
    with ZipFile(archive) as source:
        original = json.loads(source.read("frame/identity/source.jbeam"))["mochi"]
    current = json.loads(generated.read_bytes())["mochi"]
    before, after = positions(original), positions(current)
    changed = sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
    old, new = edges(original), edges(current)
    differences = []
    a, b = original["torsionbars"], current["torsionbars"]
    for index, (x, y) in enumerate(zip(a[1:], b[1:]), 1):
        if x[:4] == y[:4]:
            continue
        row = dict(row=index, original=x[:4], generated=y[:4])
        if not changed and x[:4] == [y[0], y[2], y[1], y[3]]:
            u, v = lever(before, x[:4]), lever(after, y[:4])
            row.update(original_lever_m=u, generated_lever_m=v, spacing_m=float(np.spacing(v)))
            row.update(fused_original_lever_m=lever(before, x[:4], fused_norm),
                       fused_generated_lever_m=lever(after, y[:4], fused_norm))
        differences.append(row)
    report = dict(archive_sha256=ARCHIVE_SHA, frame_sha256=digest(generated),
                  original_nodes=len(before), generated_nodes=len(after), changed_points=changed,
                  added_edges=sorted((new - old).elements()), removed_edges=sorted((old - new).elements()),
                  torsion_count_change=len(b) - len(a), changed_torsion_rows=differences)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    print(len(changed), "moved or unmatched points,", len(differences), "changed angular rows,",
          sum(new.values()) - sum(old.values()), "net support beams")
    return int(bool(changed or old != new or len(a) != len(b) or differences))


if __name__ == "__main__":
    sys.exit(compare(*map(Path, sys.argv[1:])))
