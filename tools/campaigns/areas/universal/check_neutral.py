"""Rebuild the raw Roadster and check the imported display against its sealed capture."""
import base64
import csv
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from zipfile import ZipFile

import numpy as np

from check_seat_camera import ARCHIVE_SHA, FIXTURE, ROOT

sys.path.insert(0, str(ROOT / "tools/benchmarks"))
import vehicle_benchmark as benchmark

sys.path.insert(0, str(ROOT / "beamng.cad/Standalone"))
from neutral import Transform, create, load_project, reopen, replace_sources


def position_rows(definition):
    rows = {f"{corner}.{name}": xyz for corner, group in definition["hardpoints"].items()
            for name, xyz in group.items()}
    for owner, mounts in definition["fixed_mounts"].items():
        rows.update({f"{owner}_{index}": xyz for index, xyz in enumerate(mounts)})
    for table, keys in (("halfshafts", ("inner_joint", "outer_joint")),
                        ("shafts", ("input_joint", "output_joint"))):
        for owner, shaft in definition[table].items():
            for end, key in zip(("inner", "outer"), keys):
                rows[f"{owner}.{key}"] = shaft[end]
    return rows


def raw_roadster(folder):
    recipe = benchmark.read(FIXTURE / "recipe.json")
    benchmark.verify_recipe(recipe)
    rows = {f"{corner}.{name}": point for corner, group in recipe["hardpoints"].items()
            for name, point in group.items()}
    # These are the measured sites in the public synthetic design. A neutral
    # import has no knowledge of which bodies are mounted or where.
    mounted = {"engine", "cvt", "rear_final_drive", "front_diff", "steering_rack", "panel_floor", "accessory"}
    for component in recipe["components"]:
        owner = component["id"]
        occurrence = folder / owner
        occurrence.mkdir(parents=True)
        for index, primitive in enumerate(component["primitives"]):
            benchmark.write_mesh(occurrence / f"{owner}_body_{index:03d}.stl", benchmark.triangles(primitive))
        if owner in mounted:
            shape, = component["primitives"]
            _, center, _ = benchmark.component_moments(component)
            if owner == "steering_rack":
                span = abs(shape["a"][0] - shape["b"][0])
                half_width, half_length = 0.4 * span, 0.015
            else:
                half_width, half_length = [0.4 * v for v in shape["size"][:2]]
            signs = [(-1, -1), (1, -1)]
            signs.extend([(-1, 1), (1, 1)] if owner == "panel_floor" else [(0, 1)])
            for index, (sx, sy) in enumerate(signs):
                rows[f"{owner}_{index}"] = center + [sx * half_width, sy * half_length, 0]
        elif owner.endswith("_halfshaft") or owner in ("front_propshaft", "cvt_output_shaft"):
            shaft, = component["primitives"]
            start, end = ("inner_joint", "outer_joint") if owner.endswith("_halfshaft") else ("input_joint", "output_joint")
            rows[f"{owner}.{start}"] = shaft["a"]
            rows[f"{owner}.{end}"] = shaft["b"]
    with (folder / "points.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("name", "x", "y", "z"))
        for name, (x, y, z) in rows.items():
            writer.writerow((name, x, z, -y))


def refusal(call, expected):
    try:
        call()
    except (ValueError, OSError) as error:
        if expected not in str(error):
            raise
    else:
        raise AssertionError(f"Expected refusal containing {expected!r}")


def check_small(output):
    source = output / "millimetres"
    source.mkdir()
    facet = (0, 0, 1, 100, 200, 300, 100, 1200, 300, -900, 200, 300, 0)
    body = source / "test-body.stl"
    mesh = bytes(80) + struct.pack("<I12fH", 1, *facet)
    body.write_bytes(mesh)
    points = source / "points.csv"
    points.write_text("name,x,y,z\norigin,100,200,300\nside,100,1200,300\n", encoding="utf-8")
    transform = Transform("mm", (100, 200, 300), ((0, 1, 0), (-1, 0, 0), (0, 0, 1)))
    file = output / "millimetres.json"
    receipt = create(source, file, transform, [("direction", "origin", "side")])
    assert receipt["axes"] == {"direction": [1., 0., 0.]}
    scene = reopen(file, receipt["snapshot"])
    vertices = base64.b64decode(scene["components"][0]["bodies"][0]["vertices"])
    np.testing.assert_array_equal(np.frombuffer(vertices, dtype="<f4").reshape(-1, 3),
                                  [[0, 0, 0], [1, 0, 0], [0, 1, 0]])
    refusal(lambda: reopen(file, "0" * 64), "changed since import")
    original = file.read_bytes()
    refusal(lambda: create(source, file, transform), "exists")
    assert file.read_bytes() == original
    failure = output / "refused.json"
    refusal(lambda: create(source, source / "nested.json", transform), "outside the source")
    assert not (source / "nested.json").exists()
    (source / "test-body").mkdir()
    (source / "test-body/one.stl").write_bytes(mesh)
    refusal(lambda: create(source, failure, transform), "Ambiguous occurrence")
    (source / "test-body").rename(output / "ambiguous-group")
    refusal(lambda: create(source, failure, transform, [("bad", "origin", "origin")]), "two distinct points")
    refusal(lambda: create(source, failure, transform, [("bad", "missing", "side")]), "Unknown axis point")
    refusal(lambda: Transform("mm", (0, 0, 0), np.diag([-1, 1, 1]).tolist()), "right-handed")
    body.write_bytes(mesh[:-1])
    refusal(lambda: create(source, failure, transform), "binary STL")
    body.write_bytes(mesh)
    points.write_text("name,x,y,z\npoint,1,inf,0\n", encoding="utf-8")
    refusal(lambda: create(source, failure, transform), "Invalid XYZ")
    points.write_text("name,x,y,z\npoint,1,0,0\nPoint,2,0,0\n", encoding="utf-8")
    refusal(lambda: create(source, failure, transform), "ambiguous")
    assert not failure.exists()


def check_reimport(output, project, receipt, source):
    rows = source / "points.csv"
    header, *locations = rows.read_text(encoding="utf-8").splitlines()
    rows.write_text("\n".join([header, *reversed(locations)]) + "\n", encoding="utf-8")
    reordered = output / "reordered.json"
    old = project.read_bytes()
    same = replace_sources(project, receipt["snapshot"], source, reordered)
    assert all(not names for category in same["changes"].values() for names in category.values())
    assert load_project(project, receipt["snapshot"])["projectId"] == load_project(reordered, same["snapshot"])["projectId"]
    member = source / "accessory/accessory_body_000.stl"
    replacement = bytearray(member.read_bytes())
    # Move one facet vertex. A body hash changes regardless of its stable filename.
    value, = struct.unpack_from("<f", replacement, 96)
    struct.pack_into("<f", replacement, 96, value + 0.002)
    member.write_bytes(replacement)
    edited = []
    for row in reversed(locations):
        name, *coordinates = next(csv.reader([row]))
        if name == "FR.upper_ball":
            coordinates[0] = str(float(coordinates[0]) + .002)
        edited.append([name, *coordinates])
    with rows.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("name", "x", "y", "z"))
        writer.writerows(edited)
    changed = replace_sources(project, receipt["snapshot"], source, output / "changed.json")
    assert changed["changes"] == {
        "bodies": {"added": [], "removed": [], "changed": [("accessory", "accessory_body_000")]},
        "points": {"added": [], "removed": [], "changed": ["FR.upper_ball"]},
    }
    rows.write_text("name,x,y,z\nmissing,0,0,0\n", encoding="utf-8")
    rejected = output / "missing-axle.json"
    refusal(lambda: replace_sources(project, receipt["snapshot"], source, rejected), "Unknown axis point")
    assert not rejected.exists() and project.read_bytes() == old


def run(output, checks=None):
    output.mkdir(parents=True)
    source = output / "roadster-source"
    raw_roadster(source)
    project = output / "roadster.json"
    built = subprocess.run([sys.executable, "-B", str(ROOT / "beamng.cad/Standalone/neutral.py"),
                            "import", str(source), str(project), "--units", "m", "--origin", "0", "0", "0",
                            "--vehicle-x", "1", "0", "0", "--vehicle-y", "0", "0", "-1",
                            "--vehicle-z", "0", "1", "0", "--axis", "front axle", "FR.hub", "FL.hub",
                            "--axis", "__type", "FL.hub", "FR.hub"],
                           capture_output=True)
    if built.returncode:
        raise ValueError(built.stderr.decode(errors="replace"))
    receipt = json.loads(built.stdout)
    assert receipt["axes"] == {"front axle": [1., 0., 0.], "__type": [-1., 0., 0.]}
    source.rename(output / "source-relocated")
    loaded = reopen(project, receipt["snapshot"])
    assert loaded["axes"] == receipt["axes"]
    assert loaded["neutral"] and all("owner" not in row for row in loaded["points"])
    archive = FIXTURE / "capture.zip"
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == ARCHIVE_SHA
    with ZipFile(archive) as sealed:
        expected_points = position_rows(json.loads(sealed.read("definition.json")))
        actual_points = {row["id"]: row["position"] for row in loaded["points"]}
        assert actual_points.keys() == expected_points.keys()
        for key, position in expected_points.items():
            np.testing.assert_array_equal(actual_points[key], position, err_msg=key)
        meshes = {Path(name).stem: name for name in sealed.namelist() if name.endswith(".stl")}
        for component in loaded["components"]:
            for body in component["bodies"]:
                raw = sealed.read(meshes.pop(body["id"]))
                expected = np.ndarray(((len(raw) - 84) // 50, 3, 3), dtype="<f4", buffer=raw,
                                      offset=96, strides=(50, 12, 4))
                actual = np.frombuffer(base64.b64decode(body["vertices"]), dtype="<f4").reshape(-1, 3, 3)
                np.testing.assert_array_equal(actual, expected[..., [0, 2, 1]] * [1, -1, 1])
        assert not meshes
    check_small(output)
    replacement = shutil.copytree(output / "source-relocated", output / "replacement")
    check_reimport(output, project, receipt, replacement)
    if checks:
        subprocess.run([sys.executable, "-B", str(ROOT / "beamng.cad/Standalone/neutral.py"),
                        "open", str(project), "--snapshot", receipt["snapshot"], "--executable", str(checks)],
                       check=True)
    receipt["controls_checked"] = bool(checks)
    (output / "result.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print("PASS", receipt)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve() if len(sys.argv) == 3 else None)
