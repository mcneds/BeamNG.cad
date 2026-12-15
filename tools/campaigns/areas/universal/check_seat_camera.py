"""Drive the shared Windows editor against sealed Roadster data and measure the exported view."""
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "tools/benchmarks"), str(ROOT / "beamng.cad/FramePipeline")]
from vehicle_benchmark import FIXTURE, digest, unpack_capture
from vehicle_capture import build_vehicle

ARCHIVE_SHA = "9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759"


def camera_position(part, expected_height):
    """Resolve the packaged BeamNG camera coordinates in the vehicle frame."""
    variables = part["variables"]
    variable, = (row for row in variables[1:] if row[0] == "$cadSeatHeight")
    height = variable[variables[0].index("default")]
    if height != expected_height:
        raise ValueError(f"Expected {expected_height} m, got {height} m")
    cameras = part["camerasInternal"]
    camera, = (row for row in cameras[1:] if row[0] == "Seat")
    nodes = {row[0]: np.array(row[1:4], dtype=float) for row in part["nodes"][1:] if isinstance(row, list)}
    origin, back, up = (nodes[camera[cameras[0].index(key)]] for key in ("idRef:", "idBack:", "idUp:"))
    forward = origin - back
    forward /= np.linalg.norm(forward)
    left = np.cross(up - origin, forward)
    left /= np.linalg.norm(left)
    position = origin.copy()
    for axis, direction in zip("xyz", (forward, left, np.cross(forward, left))):
        offset = camera[-1]["offset"][axis]
        if isinstance(offset, str):
            base, factor = offset.removeprefix("$=").split(" + $cadSeatHeight * ")
            offset = float(base) + height * float(factor)
        position += direction * offset
    return position


def run(output):
    output.mkdir(parents=True)
    archive = FIXTURE / "capture.zip"
    if digest(archive) != ARCHIVE_SHA:
        raise ValueError("Review the changed Roadster fixture before comparing camera positions")
    parent = unpack_capture(archive, output / "original")
    files = {p: digest(p) for p in parent.parent.rglob("*") if p.is_file()}
    pin = files[parent]
    subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File",
                    str(HERE / "Test-SeatCamera.ps1"), "-Manifest", str(parent), "-Snapshot", pin,
                    "-WorkDirectory", str(output), "-Python", sys.executable], check=True)
    builds = []
    positions = []
    for mm in (400, 650):
        manifest = output / f"seat-{mm}/capture.json"
        target = output / f"build-{mm}"
        receipt = build_vehicle(manifest, digest(manifest), target)
        if receipt["development"]["parentSnapshot"] != pin:
            raise ValueError("The edit did not descend from the selected snapshot")
        pin = receipt["snapshot"]
        record = json.loads((target / "static_frame_build.json").read_bytes())
        package = target / record["zip_file"]
        if digest(package) != receipt["zipSha256"]:
            raise ValueError("Package does not match capture-build receipt")
        with zipfile.ZipFile(package) as vehicle:
            part = json.loads(vehicle.read("vehicles/analytic_roadster_v1/analytic_roadster_v1.jbeam"))
        position = camera_position(part["analytic_roadster_v1"], mm / 1000)
        positions.append(position)
        builds.append(dict(height_mm=mm, position_m=position.tolist(), snapshot=pin,
                           zip_sha256=receipt["zipSha256"], producer=receipt["producer"]))
    delta = positions[1] - positions[0]
    # One micrometre covers rounding of the reference vectors far below a 1 mm edit.
    np.testing.assert_allclose(delta, [0, 0, 0.25], atol=1e-6, rtol=0)
    if digest(archive) != ARCHIVE_SHA or files != {p: digest(p) for p in parent.parent.rglob("*") if p.is_file()}:
        raise ValueError("Editing changed the sealed source or extracted parent")
    report = dict(archive_sha256=ARCHIVE_SHA, parent_snapshot=files[parent], builds=builds,
                  displacement_m=delta.tolist(), tolerance_m=1e-6)
    (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PASS offline seat-camera displacement (m)", delta.tolist())


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
