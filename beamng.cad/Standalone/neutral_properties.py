"""Reviewed mass properties for explicitly identified neutral bodies."""
import base64
import hashlib
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np

from neutral import Transform, display, load_project, read_source, save_project, valid_name
from prepare_frame import write_stl

# Production mesh and moment files store positions in assembly metres.
ASSEMBLY_TO_VEHICLE = np.array([[1., 0., 0.], [0., 0., -1.], [0., 1., 0.]])


def body_inventory(project):
    return {(c["id"], b["id"]): b["sha256"] for c in project["occurrences"] for b in c["bodies"]}


def worker_id(owner, body):
    # The portable worker uses one body-id namespace across all occurrences.
    if re.fullmatch(re.escape(owner) + "_body_[0-9]{3}", body) and re.fullmatch("[a-zA-Z0-9_]+", owner):
        return body
    key = json.dumps([owner, body], ensure_ascii=True, separators=(",", ":")).encode()
    return "neutral_" + hashlib.sha256(key).hexdigest()


def positive(value, field):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"Expected positive finite {field}")
    return value


def array(value, shape, field):
    # Inspect the input types before NumPy coerces mixed boolean and numeric rows to floats.
    raw = np.asarray(value, dtype=object)
    if raw.shape != shape or any(type(v) not in (int, float) or not math.isfinite(v) for v in raw.flat):
        raise ValueError(f"Invalid {field}")
    return raw.astype(float)


def worker_record(entry, transform):
    provenance = entry["provenance"]
    if not valid_name(provenance):
        raise ValueError("A reviewed body needs source provenance")
    center = transform.vehicle(array(entry["center_source"], (3,), "center"))
    tensor = array(entry["central_specific_inertia_source_m2"], (3, 3), "central specific inertia")
    if not np.allclose(tensor, tensor.T, atol=1e-15, rtol=1e-12):
        raise ValueError("Central inertia must be symmetric")
    moments = np.linalg.eigvalsh(tensor)
    if moments[0] <= 0 or moments[-1] > moments[:2].sum() + max(1e-15, moments[-1] * 1e-10):
        raise ValueError("Nonphysical central inertia")
    density = positive(entry["density_kg_m3"], "density")
    kind = entry["kind"]
    if kind == "solid":
        measure = positive(entry["volume_m3"], "volume")
        boundary = positive(entry["area_m2"], "surface area")
        mass = positive(entry["mass_kg"], "mass")
        if not math.isclose(mass, density * measure, rel_tol=1e-6):
            raise ValueError("Solid mass disagrees with declared uniform density and volume")
    elif kind == "surface":
        measure = positive(entry["area_m2"], "sheet area")
        boundary = positive(entry["perimeter_m"], "perimeter")
        mass = None
    else:
        raise ValueError("Choose solid or surface mass properties")
    rotation = ASSEMBLY_TO_VEHICLE.T @ np.asarray(transform.axes)
    central = rotation @ tensor @ rotation.T * measure
    xyz = (ASSEMBLY_TO_VEHICLE.T @ center).tolist()
    return dict(Id=worker_id(entry["occurrence"], entry["body"]), Body=entry["body"],
                Component=entry["occurrence"], BodyKind=kind,
                DensityKgM3=density, MassKg=mass, NativeAxesAssembly=np.eye(3).tolist(),
                NativeCenterAssembly=xyz, NativeUnitDensityProperties=xyz + [measure, boundary, measure,
                *np.diag(central).tolist(), -central[0, 1], -central[0, 2], -central[1, 2]],
                GeometrySource="neutral_stl", MassSource="reviewed_neutral_properties",
                SourceMeshSha256=entry["mesh_sha256"], Provenance=provenance)


def validate(project, properties):
    inventory = body_inventory(project)
    transform = Transform(**project["transform"])
    records = {}
    sheets = set()
    for entry in properties["bodies"]:
        key = entry["occurrence"], entry["body"]
        if key in records or key not in inventory:
            raise ValueError(f"Duplicate or unknown body owner {key}")
        if entry["mesh_sha256"] != inventory[key]:
            raise ValueError(f"Review replaced mesh {key}")
        records[key] = worker_record(entry, transform)
        if entry["kind"] == "surface":
            sheets.add(key[0])
    if records.keys() != inventory.keys():
        raise ValueError("Review mass properties of every imported body")
    if sheets != properties["sheet_policy"].keys():
        raise ValueError("Review sheet mass policy for each occurrence with surfaces")
    for owner, policy in properties["sheet_policy"].items():
        if policy == {"mode": "ignore"}:
            continue
        if policy.get("mode") != "thickness":
            raise ValueError(f"Review sheet mass policy for {owner}")
        positive(policy["thickness_m"], "sheet thickness")
    return records


def attach(path, snapshot, sidecar, output):
    project = load_project(path, snapshot)
    properties = json.loads(read_source(sidecar))
    if (properties["format"] != "beamng.cad.neutral-properties" or type(properties["version"]) is not int
            or properties["version"] != 1 or properties["project_snapshot"] != snapshot):
        raise ValueError("Expected reviewed properties for this project snapshot")
    project["properties"] = properties
    from components import read_geometry
    with TemporaryDirectory() as scratch:
        for component in materialize(project, Path(scratch) / "geometry"):
            read_geometry(component)
    project.pop("propertyRepair", None)
    return save_project(project, output)


def retain(before, after):
    """Keep reviewed body measurements only while both owner identity and source bytes agree."""
    properties = before["properties"]
    inventory = body_inventory(after)
    kept = [row for row in properties["bodies"]
            if inventory.get((row["occurrence"], row["body"])) == row["mesh_sha256"]]
    keys = {(row["occurrence"], row["body"]) for row in kept}
    missing = sorted(inventory.keys() - keys)
    sheets = {row["occurrence"] for row in kept if row["kind"] == "surface"}
    after["properties"] = dict(properties, bodies=kept,
                               sheet_policy={k: v for k, v in properties["sheet_policy"].items() if k in sheets})
    if missing:
        after["propertyRepair"] = missing
    return dict(retained=len(kept), review=missing)


def materialize(project, root):
    """Stage normalized files for the production component worker in a fresh private directory."""
    records = validate(project, project["properties"])
    scene = display(project)
    root.mkdir()
    components = []
    for index, group in enumerate(scene["components"]):
        owner = group["id"]
        directory = root / str(index)
        directory.mkdir()
        meshes = []
        for number, body in enumerate(group["bodies"]):
            record = records[owner, body["id"]].copy()
            record["File"] = f"{number}.stl"
            vertices = np.frombuffer(base64.b64decode(body["vertices"]), dtype="<f4").reshape(-1, 3, 3)
            write_stl(directory / record["File"], vertices @ ASSEMBLY_TO_VEHICLE)
            meshes.append(record)
        geometry = dict(Format="beamng-cad-frame-geometry", Version=1, Units="metres",
                        CoordinateSystem="assembly", MaterialSource="reviewed_neutral_properties",
                        Meshes=meshes)
        (directory / "geometry.json").write_text(json.dumps(geometry, allow_nan=False), encoding="utf-8")
        # The add-in writes zero-valued doubles as 0. Use its representation before hashing a mass review.
        component = dict(Id=owner, Name=owner, GeometryDirectory=str(directory.resolve()), MassPolicy="cad",
                         CustomMassKg=0, Thickness=0,
                         BodyIds=[record["Id"] for record in meshes])
        policy = project["properties"]["sheet_policy"].get(owner)
        if policy:
            component.update(SurfaceMassMode=policy["mode"], Thickness=policy.get("thickness_m", 0) or 0)
        components.append(component)
    return components
