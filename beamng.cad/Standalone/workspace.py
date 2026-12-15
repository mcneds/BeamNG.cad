"""Open a pinned vehicle capture in the standalone Windows workspace."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "FramePipeline"))

from binary_stl import read_stl_array
from capture_query import Inventory
from capture_validation import verify_vehicle
from capture_variant import derive_capture


def scene(manifest, snapshot):
    """Send only resolved identities, display geometry and editable settings to the UI."""
    receipt = verify_vehicle(manifest, snapshot)
    source = Inventory(manifest, receipt["snapshot"])
    project = json.loads(source.read("project.json"))
    geometry = source.manifest["vehicleBindings"]["geometry"]
    components = []
    triangles = 0
    with TemporaryDirectory() as directory:
        # Use the same checked bytes for decoding, even if a source file is replaced.
        local = Path(directory) / "body.stl"
        for component in project["Components"]:
            group = geometry.get(component.get("GeometryDirectory"))
            if not group:
                raise ValueError(f"Missing geometry for component {component['Id']}")
            index = json.loads(source.read(group + "/geometry.json"))
            bodies = []
            for mesh in index["Meshes"]:
                raw = source.read(group + "/" + mesh["File"])
                triangles += max(0, len(raw) - 84) // 50
                if triangles > 200_000:
                    raise ValueError("Capture exceeds the viewport budget of 200,000 triangles")
                local.write_bytes(raw)
                vertices = read_stl_array(local, "X-ZY").astype("<f4")
                bodies.append(dict(id=mesh["Id"], vertices=base64.b64encode(vertices).decode("ascii")))
            components.append(dict(id=component["Id"], name=component["Name"], bodies=bodies))
    return dict(components=components, camera=project.get("SeatCamera"),
                projectId=receipt["projectId"], configuration=receipt["configuration"],
                snapshot=receipt["snapshot"])


def open_workspace(executable, manifest, snapshot, destination):
    if destination.exists():
        raise ValueError("Choose a fresh directory for the edited capture")
    data = scene(manifest, snapshot)
    result = subprocess.run([str(executable)], input=json.dumps(data).encode("ascii"),
                            stdout=subprocess.PIPE, check=True)
    if not result.stdout:
        return None
    change = json.loads(result.stdout)
    if change.get("parameter") != "seatCamera":
        raise ValueError("Unexpected workspace edit")
    request = dict(format="beamng.cad.capture-edits", version=1, parentSnapshot=data["snapshot"],
                   projectId=data["projectId"], configuration=data["configuration"], changes=[change])
    raw = json.dumps(request, allow_nan=False).encode("utf-8")
    with TemporaryDirectory() as directory:
        edits = Path(directory) / "edits.json"
        edits.write_bytes(raw)
        return derive_capture(manifest, snapshot, edits, destination, hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path, default=HERE / "bin/Debug/net472/VehicleWorkspace.exe")
    args = parser.parse_args()
    saved = open_workspace(args.executable, args.manifest, args.snapshot, args.output)
    if saved:
        print(json.dumps(saved))
