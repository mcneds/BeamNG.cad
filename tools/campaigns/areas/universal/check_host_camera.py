"""Check both hosts' seat edits against the same calibrated Roadster."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from check_seat_camera import camera_position, digest


def read_package(directory, mm):
    model = "analytic_roadster_v1"
    record = json.loads((directory / "static_frame_build.json").read_bytes())
    with ZipFile(directory / record["zip_file"]) as archive:
        files = {key: hashlib.sha256(archive.read(key)).hexdigest() for key in archive.namelist()}
        if len(files) != len(archive.namelist()):
            raise ValueError("Duplicate package entry")
        main = f"vehicles/{model}/{model}.jbeam"
        content = json.loads(archive.read(main))
    part = content[model]
    point = camera_position(part, mm / 1000)
    variables = part["variables"]
    height, = (row for row in variables[1:] if row[0] == "$cadSeatHeight")
    height[variables[0].index("default")] = None
    unchanged = {key: value for key, value in files.items() if key != main}
    return files, point, (unchanged, content)


def check(offline, addin, output):
    positions = []
    builds = []
    baseline = None
    parent = addin / "original"
    for mm in (400, 650):
        child = offline / f"seat-{mm}"
        data = json.loads((child / "capture.json").read_bytes())
        if data["development"]["parentSnapshot"] != digest(parent / "capture.json"):
            raise ValueError("Wrong parent for seat capture")
        if digest(child / "definition.json") != digest(parent / "definition.json"):
            raise ValueError("The seat edit rewrote the reviewed vehicle definition")
        parent = child
        actual, point, invariant = read_package(offline / f"offline-{mm}", mm)
        expected, reference, _ = read_package(addin / f"addin-{mm}", mm)
        differences = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
        if differences:
            raise ValueError(f"Host payloads differ at {mm} mm in {differences}")
        np.testing.assert_array_equal(point, reference)
        if baseline is not None and invariant != baseline:
            raise ValueError("Changing the height changed more than the seat default")
        baseline = invariant
        positions.append(point)
        builds.append(dict(height_mm=mm, position_m=point.tolist(), entries=actual))
    delta = positions[1] - positions[0]
    np.testing.assert_allclose(delta, [0, 0, .25], atol=1e-6, rtol=0)
    report = dict(displacement_m=delta.tolist(), tolerance_m=1e-6, builds=builds)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print("PASS", len(actual), "matching entries per height, displacement in m", delta.tolist())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("offline", type=Path)
    parser.add_argument("addin", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.offline, args.addin, args.output)
