"""Audit the neutral material boundary without running a mesh tool or a fit."""
import copy
from pathlib import Path
import sys

from check_neutral import benchmark, refusal
from produce_roadster import example
from neutral import load_project
from neutral_generation import inputs
from neutral_materials import prepare_materials
from neutral_template import assemble
from frame_harness.materials import load_snapshot, snapshot_source


def run(assigned, output):
    pin, measured, snapshot = example(assigned, output)
    neutral = load_project(measured, snapshot)
    options = benchmark.read(output / "engineering.json")
    refusal(lambda: inputs(dict(neutral, selections=[])), "Assign the required points")
    refusal(lambda: inputs(dict(neutral, selections=neutral["selections"][1:])), "Unresolved")
    refusal(lambda: inputs(load_project(assigned, pin)), "Attach reviewed body properties")
    fingerprint = inputs(neutral)
    assert not any(key in neutral for key in ("FrameBuildReceipt", "VehicleCalibration", "TemplateDefinitionPath"))
    assert len(neutral["properties"]["bodies"]) == 62

    def stage(name, project):
        folder = output / name
        folder.mkdir()
        vehicle, _ = assemble(project, options, folder)
        vehicle["SourceDocument"] = measured.name
        prepare_materials(project, vehicle, options["configuration"], options["hull"])
        return vehicle

    vehicle = stage("valid", neutral)
    covered = set()
    for component in vehicle["Components"]:
        folder = Path(component["GeometryDirectory"])
        geometry = benchmark.read(folder / "geometry.json")
        assert geometry["MaterialSource"] == "reviewed_neutral"
        path = folder / "material-snapshot.json"
        assert snapshot_source(path) == "neutral"
        rows = load_snapshot(path, [m["Id"] for m in geometry["Meshes"]])
        assert not covered.intersection(rows)
        covered.update(rows)
        for row in rows.values():
            assert row["component"] == component["Id"] and row["provenance"] == benchmark.PROVENANCE
    assert len(covered) == 62
    invalid = [
        ("missing", None, "Review material and provenance"),
        ("blank_name", {"name": "  "}, "Review material name"),
        ("object_name", {"name": {"name": "steel"}}, "Review material name"),
        ("provenance", {"provenance": " "}, "Review material and provenance"),
        ("density", {"density_kg_m3": 10}, "density disagrees"),
        ("modulus", {"young_pa": -1}, "invalid material property"),
        ("strength", {"ultimate_pa": 1}, "below yield strength"),
    ]
    for name, update, message in invalid:
        project = copy.deepcopy(neutral)
        body = project["properties"]["bodies"][0]
        if update is None:
            del body["material"]
        else:
            body["material"].update(update)
        refusal(lambda: stage(name, project), message)
        if name in ("blank_name", "object_name"):
            assert not list((output / name).rglob("material-snapshot.json"))
    changed = copy.deepcopy(neutral)
    changed["properties"]["bodies"][0]["material"]["young_pa"] *= .9
    assert inputs(changed) != fingerprint
    assert inputs(neutral) == fingerprint and benchmark.digest(assigned) == pin
    result = dict(reviewed_bodies=len(covered), components=len(vehicle["Components"]),
                  refused=[name for name, _, _ in invalid], incomplete_projects_refused=3,
                  stiffness_invalidated=True)
    benchmark.write(output / "result.json", result)
    print("PASS", result)


if __name__ == "__main__":
    run(*(Path(arg).resolve() for arg in sys.argv[1:]))
