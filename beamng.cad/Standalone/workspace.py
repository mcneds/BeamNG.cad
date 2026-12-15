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
from capture_manifest import CaptureError
from capture_bindings import bound_files
from vehicle_capture import _stage_inputs
from capture_variant import derive_capture
from full_vehicle_worker import definition_for_project
from joint_authoring import point, requests
from mvp_inventory import configuration
from shaft_chains import SHAFT_ROLES


def named_points(project, definition):
    """Resolve named locations in vehicle metres. Keep coincident requests distinct."""
    owners = {c["Id"]: c for c in project["Components"] if c.get("Representation") != "visual_only"}
    result = {}

    def add(key, owner, position):
        if owner not in owners:
            raise ValueError(f"Unknown physical owner for {key}")
        if key in result:
            raise ValueError(f"Duplicate point ID {key}")
        result[key] = dict(id=key, owner=owner, position=point(position).tolist())

    for request in requests(project):
        key = request["id"]
        matches = [k for k, c in owners.items() if c.get("MvpRole") == request["role"]]
        if len(matches) != 1:
            raise ValueError(f"Expected one physical owner for {key}")
        corner, name = key.split(".", 1)
        add(key, matches[0], definition["hardpoints"][corner][name])

    for family, endpoints in (("halfshafts", ("inner_joint", "outer_joint")),
                              ("shafts", ("input_joint", "output_joint"))):
        for owner, shaft in definition.get(family, {}).items():
            if owner not in owners:
                raise ValueError(f"Unknown physical owner for {owner}")
            role = owners[owner].get("MvpRole")
            if family == "halfshafts":
                if shaft["corner"] not in definition["hardpoints"] or role != shaft["corner"].lower() + "_halfshaft":
                    raise ValueError(f"Wrong halfshaft owner for {owner}")
            elif role not in SHAFT_ROLES:
                raise ValueError(f"Wrong shaft owner for {owner}")
            for end, suffix in zip(("inner", "outer"), endpoints):
                add(f"{owner}.{suffix}", owner, shaft[end])
    if not definition.get("driveline"):
        catalog = json.loads((HERE.parent / "FramePipeline/template_catalog.json").read_bytes())
        _, active_roles, _ = configuration(catalog, project)
        declared = definition.get("halfshafts", {})
        for role in sorted(r for r in active_roles if r.endswith("_halfshaft")):
            matches = [owner for owner, component in owners.items() if component.get("MvpRole") == role]
            if len(matches) != 1 or matches[0] not in declared:
                raise ValueError(f"Missing reviewed halfshaft endpoints for {role}")
    if "attachment_contract" in definition:
        for mount in definition["attachment_contract"]:
            if mount["parent"] not in owners or mount["parent"] == mount["child"]:
                raise ValueError(f"Invalid physical parent for fastener {mount['id']}")
            add("fastener_" + mount["id"], mount["child"], mount["position"])
    else:
        # The worker names ordered template mounts within this snapshot by owner and slot.
        for owner, locations in definition.get("fixed_mounts", {}).items():
            for index, location in enumerate(locations):
                add(f"{owner}_{index}", owner, location)
    return list(result.values())


def scene(manifest, snapshot):
    """Send only resolved identities, display geometry and editable settings to the UI."""
    components = []
    triangles = 0
    with TemporaryDirectory() as directory:
        # Stage through the worker so reviewed templates and sidecars resolve inside the capture.
        receipt, metadata, _, project, external = _stage_inputs(manifest, snapshot, Path(directory))
        for component in project["Components"]:
            if not component.get("GeometryDirectory"):
                raise ValueError(f"Missing geometry for component {component['Id']}")
            group = Path(component["GeometryDirectory"])
            index = json.loads((group / "geometry.json").read_bytes())
            bodies = []
            for mesh in index["Meshes"]:
                path = group / mesh["File"]
                triangles += max(0, path.stat().st_size - 84) // 50
                if triangles > 200_000:
                    raise ValueError("Capture exceeds the viewport budget of 200,000 triangles")
                vertices = read_stl_array(path, "X-ZY").astype("<f4")
                bodies.append(dict(id=mesh["Id"], vertices=base64.b64encode(vertices).decode("ascii")))
            components.append(dict(id=component["Id"], name=component["Name"], bodies=bodies))

        # Incomplete engineering inputs must not prevent inspection of verified bodies.
        point_error = None
        try:
            with bound_files(external):
                points = named_points(project, definition_for_project(project))
        except CaptureError:
            raise
        except (ValueError, KeyError, TypeError) as error:
            points = []
            point_error = f"Named points unavailable. Check the saved template and assignments. {error}"
    return dict(components=components, points=points, pointError=point_error, camera=project.get("SeatCamera"),
                projectId=metadata["projectId"], configuration=metadata["configuration"],
                snapshot=receipt["snapshot"])


def open_workspace(executable, manifest, snapshot, destination):
    if destination.exists():
        raise ValueError("Choose a fresh directory for the edited capture")
    data = scene(manifest, snapshot)
    result = subprocess.run([str(executable)], input=json.dumps(data).encode("ascii"),
                            stdout=subprocess.PIPE, check=True)
    if not result.stdout:
        return None
    return save_camera(manifest, data, json.loads(result.stdout), destination)


def save_camera(manifest, data, change, destination):
    """Apply an editor result to the snapshot originally displayed by either launcher."""
    snapshot = data["snapshot"]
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
