"""Inspect the installed desktop's output with just the standard library."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile


def read(path):
    return json.loads(path.read_bytes())


def invalid_inputs(root):
    # Re-pin each fixture to reach the saved setting check after integrity validation.
    for name, owner, height in [("foreign", "foreign", .4), ("height", "accessory", 3.5)]:
        folder = shutil.copytree(root / "parent", root / name)
        project = folder / "project.json"
        data = read(project)
        data["SeatCamera"] = {"ComponentId": owner, "HeightM": height}
        project.write_text(json.dumps(data), encoding="utf-8")
        manifest = folder / "capture.json"
        capture = read(manifest)
        entry, = (row for row in capture["files"] if row["path"] == project.name)
        entry["sha256"] = sha256(project.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(capture), encoding="utf-8")


def check(root):
    export = root / "export"
    receipt = read(export / "capture-build.json")
    producer = receipt["producer"]
    if producer["python"] != "3.12.16" or producer["dependencies"] != {
            "numpy": "2.3.5", "scipy": "1.17.0", "Pillow": "13.0.0"}:
        raise ValueError(f"Unexpected desktop producer {producer}")
    parent = sha256((root / "parent/capture.json").read_bytes()).hexdigest()
    child = sha256((root / "edited capture/capture.json").read_bytes()).hexdigest()
    if receipt["snapshot"] != child or receipt["development"]["parentSnapshot"] != parent:
        raise ValueError("Export did not use the reopened child")
    if (root / "parent/definition.json").read_bytes() != (root / "edited capture/definition.json").read_bytes():
        raise ValueError("The camera edit changed the vehicle definition")
    package = export / read(export / "static_frame_build.json")["zip_file"]
    if sha256(package.read_bytes()).hexdigest() != receipt["zipSha256"]:
        raise ValueError("Package digest mismatch")
    with ZipFile(package) as vehicle:
        part = json.loads(vehicle.read("vehicles/analytic_roadster_v1/analytic_roadster_v1.jbeam"))["analytic_roadster_v1"]
    variables = part["variables"]
    setting, = (row for row in variables[1:] if row[0] == "$cadSeatHeight")
    camera, = (row for row in part["camerasInternal"][1:] if row[0] == "Seat")
    if setting[variables[0].index("default")] != .65 or "$cadSeatHeight" not in str(camera[-1]["offset"]):
        raise ValueError("Expected a Seat camera driven by the edited 650 mm height")
    print("PASS installed rebuild", json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[2:] == ["--prepare-invalid"]:
        invalid_inputs(Path(sys.argv[1]))
    else:
        check(Path(sys.argv[1]))
