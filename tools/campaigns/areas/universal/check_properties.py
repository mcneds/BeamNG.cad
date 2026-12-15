"""Compare neutral component moments with the independently sealed Roadster capture."""
import copy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "beamng.cad/Standalone"))
import neutral
import neutral_properties as props
from check_neutral import benchmark, raw_roadster, refusal
from check_seat_camera import ARCHIVE_SHA, FIXTURE
from components import read_geometry


def measured_sidecar(recipe, project, snapshot):
    bodies = props.body_inventory(project)
    entries = []
    policies = {}
    for component in recipe["components"]:
        owner = component["id"]
        density = benchmark.MATERIAL["density_kg_m3"]
        for index, shape in enumerate(component["primitives"]):
            body = f"{owner}_body_{index:03d}"
            entry = dict(occurrence=owner, body=body, mesh_sha256=bodies[owner, body], density_kg_m3=density,
                         provenance="Synthetic Roadster closed-form primitive in recipe.json")
            if shape["kind"] == "sheet":
                x, y = shape["size"][:2]
                center = np.array(shape["center"])
                specific = np.diag([y*y, x*x, x*x+y*y]) / 12
                entry.update(kind="surface", area_m2=x*y, perimeter_m=2*(x+y))
                policy = dict(mode=component["surface_mass_mode"])
                if policy["mode"] == "thickness":
                    policy["thickness_m"] = component["thickness"]
                policies[owner] = policy
            else:
                volume, center, inertia = benchmark.primitive_moments(shape, 1.)
                specific = inertia / volume
                # Use the producer's directly evaluated mass. Rounding the volume before
                # applying density can perturb the calibration optimizer's starting point.
                mass, _, _ = benchmark.primitive_moments(shape, density)
                entry.update(kind="solid", volume_m3=volume, area_m2=benchmark.native_boundary_measure(shape),
                             mass_kg=mass)
            rotation = props.ASSEMBLY_TO_VEHICLE
            entry.update(center_source=(rotation.T @ center).tolist(),
                         central_specific_inertia_source_m2=(rotation.T @ specific @ rotation).tolist())
            entries.append(entry)
    return dict(format="beamng.cad.neutral-properties", version=1, project_snapshot=snapshot,
                bodies=entries, sheet_policy=policies)


def rotated_check(entry):
    transform = neutral.Transform("mm", (100., 200., 300.), ((0., 1., 0.), (-1., 0., 0.), (0., 0., 1.)))
    row = dict(entry, center_source=[1100., 2200., 3300.],
               central_specific_inertia_source_m2=[[2., .25, .1], [.25, 3., .05], [.1, .05, 4.]])
    from components import native_moments
    record = props.worker_record(row, transform)
    center, tensor = native_moments(record, row["mass_kg"], [[[-10., -10., -10.], [10., 10., 10.], [0., 0., 0.]]])
    np.testing.assert_allclose(center, [2., -1., 3.], atol=1e-12, rtol=0.)
    np.testing.assert_allclose(tensor / row["mass_kg"], [[3., -.25, .05], [-.25, 2., -.1], [.05, -.1, 4.]],
                               atol=1e-12, rtol=0.)


def run(output):
    output.mkdir()
    recipe = benchmark.read(FIXTURE / "recipe.json")
    archive = FIXTURE / "capture.zip"
    assert benchmark.digest(archive) == ARCHIVE_SHA
    benchmark.verify_recipe(recipe)
    source = output / "raw"
    raw_roadster(source)
    transform = neutral.Transform("m", (0, 0, 0), props.ASSEMBLY_TO_VEHICLE.tolist())
    original, attached = output / "neutral.json", output / "measured.json"
    receipt = neutral.create(source, original, transform)
    pin = receipt["snapshot"]
    sidecar = measured_sidecar(recipe, neutral.load_project(original, pin), pin)
    sidepath = output / "properties.json"
    sidepath.write_text(json.dumps(sidecar), encoding="utf-8")
    command = [sys.executable, "-B", neutral.__file__, "properties", str(original), str(sidepath),
               str(attached), "--snapshot", pin]
    receipt = json.loads(subprocess.check_output(command))
    project = neutral.load_project(attached, receipt["snapshot"])
    neutral_components = props.materialize(project, output / "normalized")
    manifest = benchmark.unpack_capture(archive, output / "sealed")
    base_project = benchmark.read(manifest.parent / "project.json")
    directories = benchmark.read(manifest)["vehicleBindings"]["geometry"]
    baseline = {item["Id"]: dict(item, GeometryDirectory=str(manifest.parent / directories[item["GeometryDirectory"]]))
                for item in base_project["Components"]}
    assert {c["Id"] for c in neutral_components} == baseline.keys()
    errors = np.zeros(3)
    count = 0
    total_mass = 0.
    for comp in neutral_components:
        meshes, actual, _ = read_geometry(comp)
        refs, target, _ = read_geometry(baseline[comp["Id"]])
        total_mass += actual[0]
        count += len(meshes)
        assert {r["Id"] for r, _ in meshes} == {r["Id"] for r, _ in refs}
        ref_meshes = {r["Id"]: vertices for r, vertices in refs}
        for record, vertices in meshes:
            np.testing.assert_array_equal(vertices, ref_meshes[record["Id"]])
            assert record["MassSource"] == "reviewed_neutral_properties"
        for i, (observed, reference) in enumerate(zip(actual, target)):
            errors[i] = max(errors[i], np.abs(observed-reference).max())
            np.testing.assert_allclose(observed, reference, atol=2e-11, rtol=1e-12)
    rotated_check(sidecar["bodies"][0])

    sidepath = output / "invalid-properties.json"
    rejected = {}
    for field, value, reason in [
        ("provenance", "", "provenance"), ("mesh_sha256", "0"*64, "replaced mesh"),
        ("occurrence", "foreign", "unknown body"), ("center_source", [0., 2000., 0.], "COM"),
        ("mass_kg", -1., "positive"), ("density_kg_m3", 1., "disagrees"),
        ("center_source", [0., False, 0.], "Invalid center"),
        ("central_specific_inertia_source_m2", [[1, 0, 0], [0, 1, 0], [0, 0, 3]], "Nonphysical"),
        ("central_specific_inertia_source_m2", [[1, 0, 0], [1, 1, 0], [0, 0, 1]], "symmetric")
    ]:
        invalid = copy.deepcopy(sidecar)
        invalid["bodies"][0][field] = value
        sidepath.write_text(json.dumps(invalid), encoding="utf-8")
        failed = output / "refused.json"
        refusal(lambda: props.attach(original, pin, sidepath, failed), reason)
        assert not failed.exists()
        rejected[reason] = True
    invalid = dict(sidecar, project_snapshot="0"*64)
    sidepath.write_text(json.dumps(invalid), encoding="utf-8")
    refusal(lambda: props.attach(original, pin, sidepath, failed), "snapshot")
    assert not failed.exists()
    mesh = next((source / "accessory").glob("*.stl"))
    raw = bytearray(mesh.read_bytes())
    raw[0] ^= 1
    mesh.write_bytes(raw)
    revised = output / "reimport.json"
    changed = neutral.replace_sources(attached, receipt["snapshot"], source, revised)
    expected = [["accessory", mesh.stem]]
    assert changed["changes"]["propertyReview"] == dict(retained=count-1, review=[tuple(expected[0])])
    stale = neutral.load_project(revised, changed["snapshot"])
    refusal(lambda: props.materialize(stale, output / "stale"), "every imported body")
    repeated = neutral.replace_sources(revised, changed["snapshot"], source, output / "reimport-again.json")
    assert repeated["changes"]["propertyReview"] == changed["changes"]["propertyReview"]
    assert benchmark.digest(original) == pin and benchmark.digest(archive) == ARCHIVE_SHA
    report = dict(components=len(baseline), bodies=count, total_mass_kg=total_mass,
                  max_abs_component_mass_kg=errors[0], max_abs_center_m=errors[1],
                  max_abs_inertia_kg_m2=errors[2], source_sha256=ARCHIVE_SHA,
                  refusal_cases=len(rejected)+1, review_after_replaced_stl=expected,
                  retained_after_replaced_stl=count-1, rotated_mm_check=True)
    (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
