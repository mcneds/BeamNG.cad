"""Import a directory of binary body STLs and named points into the vehicle workspace."""
import argparse
import base64
import csv
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "FramePipeline"))
from binary_stl import read_stl_array

SCALE = {"m": 1., "mm": .001, "cm": .01, "in": .0254}
TRIANGLE_LIMIT = 200_000
DISPLAY_LIMIT = 16 * 1024 * 1024  # VehicleScene.Read uses JavaScriptSerializer with this character budget.


def valid_name(name):
    return isinstance(name, str) and bool(name) and name == name.strip() and name.isprintable()


def check_identities(records, kind):
    if not isinstance(records, list) or not records:
        raise ValueError(f"Missing {kind} inventory")
    seen = set()
    for record in records:
        name = record.get("id") if isinstance(record, dict) else None
        if not valid_name(name) or name.casefold() in seen:
            raise ValueError(f"Ambiguous or invalid {kind} ID")
        seen.add(name.casefold())


def triple(values):
    if len(values) != 3 or any(isinstance(v, bool) for v in values):
        raise ValueError("Expected three coordinates")
    vector = np.asarray(values, dtype=float)
    if vector.shape != (3,) or not np.isfinite(vector).all():
        raise ValueError("Expected three finite coordinates")
    return vector


def csv_points(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, None) != ["name", "x", "y", "z"]:
        raise ValueError("Expected a UTF-8 point list with header name,x,y,z")
    points, names = {}, set()
    for row in rows:
        if len(row) != 4:
            raise ValueError(f"Expected four fields on line {rows.line_num}")
        name = row[0]
        if not valid_name(name) or name.casefold() in names:
            raise ValueError(f"Blank, ambiguous or invalid point name on line {rows.line_num}")
        try:
            points[name] = triple(row[1:])
        except ValueError as error:
            raise ValueError(f"Invalid XYZ on line {rows.line_num}") from error
        names.add(name.casefold())
    if not points:
        raise ValueError("Point list is empty")
    return points


def direction(points, start, end):
    try:
        delta = points[end] - points[start]
    except KeyError as error:
        raise ValueError(f"Unknown axis point {error}") from error
    length = np.linalg.norm(delta)
    if not np.isfinite(length) or length < 1.e-10:
        raise ValueError("An ordered axis needs two distinct points")
    return delta / length


@dataclass(frozen=True)
class Transform:
    units: str
    origin: tuple
    axes: tuple

    def __post_init__(self):
        if self.units not in SCALE:
            raise ValueError("Choose m, mm, cm or in")
        if any(type(value) not in (int, float) for vector in (self.origin, *self.axes) for value in vector):
            raise ValueError("Use numeric origin and direction coordinates")
        triple(self.origin)
        rotation = np.array([triple(row) for row in self.axes])
        if (rotation.shape != (3, 3)
                or not np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-10, rtol=0)
                or np.linalg.det(rotation) <= 0):
            raise ValueError("Vehicle axes must be right-handed orthonormal directions")

    def vehicle(self, source):
        xyz = (np.asarray(source, dtype=float) - self.origin) @ np.transpose(self.axes) * SCALE[self.units]
        if not np.isfinite(xyz).all():
            raise ValueError("Non-finite coordinate after transformation")
        return xyz


def read_source(path, limit=None):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Linked source is unsupported: {path.name}")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular source file: {path.name}")
    with path.open("rb") as stream:
        raw = stream.read() if limit is None else stream.read(limit + 1)
    if limit is not None and len(raw) > limit:
        raise ValueError(f"Source file is too large: {path.name}")
    return raw


def source_entries(folder):
    # A flat STL is a single-body occurrence. A directory is a user-declared
    # multibody occurrence. Neither implies a physical component role.
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Linked source is unsupported: {path.name}")
        if path.is_dir():
            bodies = sorted(path.iterdir())
            if not bodies:
                raise ValueError(f"No body STLs under {path.name}")
            for body in bodies:
                if body.suffix.lower() != ".stl":
                    raise ValueError(f"Expected only body STL files under {path.name}")
                yield path.name, body
        elif path.suffix.lower() == ".stl":
            yield path.stem, path
        elif path.name != "points.csv":
            raise ValueError(f"Unexpected neutral source file: {path.name}")


def source_project(folder, transform, axes):
    # Never derive identity from enumeration order, geometry or display labels.
    occurrences = {}
    if not folder.is_dir() or folder.is_symlink() or getattr(folder.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Choose a regular source directory")
    counts = 0
    for name, path in source_entries(folder):
        if not valid_name(name) or not valid_name(path.stem):
            raise ValueError("Missing or invalid occurrence or body ID")
        identity = name.casefold()
        directory, group = occurrences.setdefault(identity, (path.parent, dict(id=name, bodies=[])))
        if group["id"] != name or directory != path.parent or (directory == folder and group["bodies"]):
            raise ValueError(f"Ambiguous occurrence ID {name}")
        raw = read_source(path, 84 + (TRIANGLE_LIMIT - counts) * 50)
        counts += max(len(raw) - 84, 0) // 50
        group["bodies"].append(dict(id=path.stem, sha256=hashlib.sha256(raw).hexdigest(),
                                    stl=base64.b64encode(raw).decode("ascii")))
    if not occurrences:
        raise ValueError("No STL bodies")
    return dict(format="beamng.cad.neutral", version=1, projectId=uuid4().hex,
                transform=vars(transform), occurrences=[group for _, group in occurrences.values()],
                locations=read_source(folder / "points.csv", 1024 * 1024).decode("utf-8-sig"),
                axes=axes)


def display(project):
    if project["format"] != "beamng.cad.neutral" or type(project["version"]) is not int or project["version"] != 1:
        raise ValueError("Unsupported neutral project")
    transform = Transform(**project["transform"])
    if not valid_name(project.get("projectId")):
        raise ValueError("Missing neutral project ID")
    check_identities(project["occurrences"], "occurrence")
    points = {name: transform.vehicle(xyz) for name, xyz in csv_points(project["locations"].encode()).items()}
    axes = {}
    names = set()
    for name, start, end in project["axes"]:
        if not valid_name(name) or name.casefold() in names:
            raise ValueError("Missing or duplicate axis name")
        names.add(name.casefold())
        axes[name] = direction(points, start, end).tolist()
    components = []
    triangles = 0
    with TemporaryDirectory() as job:
        local = Path(job) / "mesh.stl"
        for group in project["occurrences"]:
            check_identities(group["bodies"], "body")
            bodies = []
            for record in group["bodies"]:
                raw = base64.b64decode(record["stl"], validate=True)
                if hashlib.sha256(raw).hexdigest() != record["sha256"]:
                    raise ValueError("Changed mesh " + record["id"])
                triangles += max(len(raw) - 84, 0) // 50
                if triangles > TRIANGLE_LIMIT:
                    raise ValueError("Model exceeds the viewport budget of 200,000 triangles")
                local.write_bytes(raw)
                vertices = transform.vehicle(read_stl_array(local)).astype("<f4")
                if not np.isfinite(vertices).all():
                    raise ValueError("Mesh exceeds display range")
                edges = np.diff(vertices.astype(float), axis=1)
                if not np.any(np.cross(edges[:, 0], edges[:, 1])):
                    raise ValueError(f"Body {record['id']} has no displayable triangles")
                bodies.append(dict(id=record["id"], vertices=base64.b64encode(vertices).decode("ascii")))
            components.append(dict(id=group["id"], name=group["id"], bodies=bodies))
    scene = dict(components=components, points=[dict(id=k, position=v.tolist()) for k, v in points.items()],
                 axes=axes, neutral=True, configuration="Neutral assembly")
    if len(json.dumps(scene, allow_nan=False)) > DISPLAY_LIMIT:
        raise ValueError("Scene exceeds the Windows workspace display budget")
    return scene


def workspace_payload(scene):
    # The viewer has no axis control. Keep user-defined names out of JSON keys
    # because JavaScriptSerializer reserves keys such as __type for metadata.
    return json.dumps({k: v for k, v in scene.items() if k != "axes"}, allow_nan=False).encode("ascii")


def create(folder, output, transform, axes=()):
    if folder.resolve() in output.resolve().parents:
        raise ValueError("Save the project outside the source directory")
    project = source_project(folder, transform, axes)
    return save_project(project, output)


def save_project(project, output):
    if output.exists():
        raise FileExistsError("Destination already exists. Choose a fresh project path.")
    scene = display(project)
    raw = json.dumps(project, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    with TemporaryDirectory(dir=output.parent) as temp:
        pending = Path(temp) / "project"
        pending.write_bytes(raw)
        os.link(pending, output)
    return dict(snapshot=hashlib.sha256(raw).hexdigest(), occurrences=len(scene["components"]),
                bodies=sum(len(c["bodies"]) for c in scene["components"]), points=len(scene["points"]), axes=scene["axes"])


def reopen(project, snapshot):
    return display(load_project(project, snapshot))


def load_project(project, snapshot):
    raw = read_source(project)
    if hashlib.sha256(raw).hexdigest() != snapshot:
        raise ValueError("Neutral project changed since import")
    return json.loads(raw)


def source_changes(previous, candidate):
    """Report changes by explicit identity for subsequent review of affected bindings."""
    def bodies(project):
        return {(group["id"], body["id"]): body["sha256"]
                for group in project["occurrences"] for body in group["bodies"]}

    def points(project):
        return {name: xyz.tolist() for name, xyz in csv_points(project["locations"].encode()).items()}

    def diff(before, after):
        return dict(added=sorted(after.keys() - before.keys()), removed=sorted(before.keys() - after.keys()),
                    changed=sorted(key for key in before.keys() & after.keys() if before[key] != after[key]))

    return dict(bodies=diff(bodies(previous), bodies(candidate)),
                points=diff(points(previous), points(candidate)))


def replace_sources(path, snapshot, folder, output):
    if folder.resolve() in output.resolve().parents:
        raise ValueError("Save the project outside the source directory")
    before = load_project(path, snapshot)
    display(before)
    # Reimport uses the saved coordinate system. Changing the basis requires a separate review.
    after = source_project(folder, Transform(**before["transform"]), before["axes"])
    after["projectId"] = before["projectId"]
    changes = source_changes(before, after)
    if "properties" in before:
        from neutral_properties import retain
        changes["propertyReview"] = retain(before, after)
    if "setup" in before:
        from point_assignments import retained_choices
        changes["assignmentReview"] = retained_choices(before, after, changes)
    return dict(save_project(after, output), parentSnapshot=snapshot, changes=changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("import", help="Validate and save a new neutral project")
    build.add_argument("folder", type=Path)
    build.add_argument("project", type=Path)
    build.add_argument("--units", choices=SCALE, required=True)
    build.add_argument("--origin", nargs=3, type=float, required=True, metavar=("X", "Y", "Z"))
    for axis in "xyz":
        build.add_argument(f"--vehicle-{axis}", type=float, nargs=3, required=True,
                           metavar=("X", "Y", "Z"), help=f"Vehicle +{axis.upper()} direction in source coordinates")
    build.add_argument("--axis", action="append", nargs=3, default=[], metavar=("NAME", "START", "END"))
    refresh = commands.add_parser("reimport", help="Compare a replacement source directory and save a fresh revision")
    refresh.add_argument("project", type=Path)
    refresh.add_argument("folder", type=Path)
    refresh.add_argument("output", type=Path)
    refresh.add_argument("--snapshot", required=True)
    properties = commands.add_parser("properties", help="Attach reviewed per-body mass properties to a fresh revision")
    properties.add_argument("project", type=Path)
    properties.add_argument("sidecar", type=Path)
    properties.add_argument("output", type=Path)
    properties.add_argument("--snapshot", required=True)
    intake = commands.add_parser("check-intake", help="Check the reviewed assembly and frame mount plan with the vehicle worker")
    intake.add_argument("project", type=Path)
    intake.add_argument("engineering", type=Path)
    intake.add_argument("--snapshot", required=True)
    assign = commands.add_parser("assign", help="Review references against tagged components and templates")
    assign.add_argument("project", type=Path)
    assign.add_argument("setup", type=Path)
    assign.add_argument("output", type=Path)
    assign.add_argument("--snapshot", required=True)
    assign.add_argument("--executable", type=Path, default=HERE / "bin/Debug/net472/VehicleWorkspace.exe")
    inspect = commands.add_parser("open", help="Open a saved project in the vehicle workspace")
    inspect.add_argument("project", type=Path)
    inspect.add_argument("--snapshot", required=True)
    inspect.add_argument("--executable", type=Path, default=HERE / "bin/Debug/net472/VehicleWorkspace.exe")
    args = parser.parse_args()
    try:
        if args.action == "import":
            transform = Transform(args.units, tuple(args.origin),
                                  tuple(tuple(getattr(args, f"vehicle_{axis}")) for axis in "xyz"))
            print(json.dumps(create(args.folder, args.project, transform, args.axis)))
        elif args.action == "reimport":
            receipt = replace_sources(args.project, args.snapshot, args.folder, args.output)
            print(json.dumps(receipt))
        elif args.action == "properties":
            from neutral_properties import attach
            print(json.dumps(attach(args.project, args.snapshot, args.sidecar, args.output)))
        elif args.action == "check-intake":
            from neutral_template import assemble
            project = load_project(args.project, args.snapshot)
            engineering = json.loads(read_source(args.engineering))
            if engineering["project_snapshot"] != args.snapshot:
                raise ValueError("Review engineering settings against this project snapshot")
            with TemporaryDirectory() as job:
                source, intake = assemble(project, engineering, Path(job))
                plan = intake.mount_plan()
                print(json.dumps(dict(snapshot=args.snapshot, components=len(source["Components"]),
                                      assignments=len(project["selections"]), frameMounts=len(plan))))
        elif args.action == "assign":
            from point_assignments import review_rows, resolve
            project = load_project(args.project, args.snapshot)
            setup = json.loads(read_source(args.setup))
            scene = display(project)
            scene["requests"] = review_rows(project, setup)
            payload = workspace_payload(scene)
            result = subprocess.run([str(args.executable.resolve())], input=payload, stdout=subprocess.PIPE, check=True)
            if not result.stdout:
                return
            choices = json.loads(result.stdout)
            _, values = resolve(project, setup, choices)
            project.update(setup=setup, selections=choices)
            project.pop("repair", None)
            print(json.dumps(dict(save_project(project, args.output), resolved=len(values))))
        else:
            payload = workspace_payload(reopen(args.project, args.snapshot))
            result = subprocess.run([str(args.executable.resolve())], input=payload, stdout=subprocess.PIPE, check=True)
            if result.stdout:
                raise ValueError("Unexpected edit from the neutral inspection workspace")
    except (ValueError, KeyError, TypeError, OSError, csv.Error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
