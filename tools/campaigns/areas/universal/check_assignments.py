"""Exercise reviewed assignments against independent Roadster positions and owners."""
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from check_neutral import FIXTURE, raw_roadster, position_rows, refusal
from neutral import Transform, source_project, load_project, save_project, replace_sources
from point_assignments import project_for, requirements, resolve
from workspace import named_points


def setup_for(recipe):
    groups = {}
    mounts = []
    sites = {"engine": 3, "cvt": 3, "rear_final_drive": 3, "front_diff": 3, "steering_rack": 3,
             "panel_floor": 4, "accessory": 3}
    for record in recipe["components"]:
        key = record["id"]
        groups[key] = dict(role="panel" if key.startswith("panel_") else key,
                           representation="visual_only" if key == "panel_nose" else "physical")
        for index in range(sites.get(key, 0)):
            mounts.append(dict(id=f"{key}_{index}", parent="frame", child=key))
    return dict(templates=recipe["templates"], groups=groups, componentOrder=list(groups),
                mounts=mounts, mirrorPlane="vehicle-x=0")


def exercise_dialog(output, label, neutral, setup, expected, checks):
    project = output / (label + ".json")
    assigned = output / (label + "-assigned.json")
    config = output / (label + "-setup.json")
    config.write_text(json.dumps(setup), encoding="utf-8")
    receipt = save_project(neutral, project)
    launcher = Path(__file__).resolve().parents[4] / "beamng.cad/Standalone/neutral.py"
    result = subprocess.run([sys.executable, "-B", str(launcher), "assign", str(project), str(config),
                             str(assigned), "--snapshot", receipt["snapshot"], "--executable", str(checks)],
                            capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace"))
    saved = load_project(assigned, json.loads(result.stdout)["snapshot"])
    _, values = resolve(saved, saved["setup"], saved["selections"])
    assert values == expected
    return int(result.stderr.decode().split("Review actions ")[1].strip())


def test_reimport(output, source, checks, asymmetry):
    import hashlib
    assigned = output / "reduced-assigned.json"
    pin = hashlib.sha256(assigned.read_bytes()).hexdigest()
    saved = load_project(assigned, pin)
    header, *records = saved["locations"].splitlines()
    csv_path = source / "points.csv"
    # A direct measurement arriving after review must not be hidden by the earlier mirror.
    csv_path.write_text(json.loads((output / "asymmetric.json").read_bytes())["locations"], encoding="utf-8", newline="")
    extra = output / "new-measurement.json"
    receipt = replace_sources(assigned, pin, source, extra)
    held = load_project(extra, receipt["snapshot"])
    assert len(held["selections"]) == 69 and set(held["repair"]) == {"FR.upper_ball"}
    refusal(lambda: resolve(held, held["setup"], held["selections"]), "Unresolved")
    assert exercise_dialog(output, "confirm", held, saved["setup"], asymmetry, checks) == 1
    csv_path.write_text("\n".join([header, *reversed(records)]) + "\n", encoding="utf-8")
    unchanged = replace_sources(assigned, pin, source, output / "unchanged.json")
    assert unchanged["changes"]["assignmentReview"] == dict(retained=70, repair={}, groups=[])
    original = next(row for row in records if row.startswith("FL.hub,"))
    hub = original.split(",")
    hub[1] = str(float(hub[1]) + .002)
    records[records.index(original)] = ",".join(hub)
    csv_path.write_text("\n".join([header, *records]) + "\n", encoding="utf-8")
    changed = output / "moved.json"
    receipt = replace_sources(assigned, pin, source, changed)
    repair = receipt["changes"]["assignmentReview"]
    assert set(repair["repair"]) == {"FL.hub", "FR.hub", "fl_halfshaft.outer_joint", "fr_halfshaft.outer_joint"}
    assert repair["retained"] == 66
    updated = load_project(changed, receipt["snapshot"])
    refusal(lambda: resolve(updated, updated["setup"], updated["selections"]), "Unresolved")
    _, expected = resolve(updated, saved["setup"], saved["selections"])
    assert exercise_dialog(output, "repair", updated, saved["setup"], expected, checks) == 3
    body = source / "accessory/accessory_body_000.stl"
    body.write_bytes((source / "engine/engine_body_000.stl").read_bytes())
    second = replace_sources(changed, receipt["snapshot"], source, output / "replaced.json")
    again = second["changes"]["assignmentReview"]
    assert again["retained"] == 63 and set(again["repair"]) == set(repair["repair"]) | {
        "accessory_0", "accessory_1", "accessory_2"}
    assert hashlib.sha256(assigned.read_bytes()).hexdigest() == pin
    return dict(reordered=70, moved=repair["retained"], replaced=again["retained"])


def run(output, checks):
    source = output / "sources"
    raw_roadster(source)
    neutral = source_project(source, Transform("m", (0, 0, 0), ((1, 0, 0), (0, 0, -1), (0, 1, 0))), [])
    setup = setup_for(json.loads((FIXTURE / "recipe.json").read_bytes()))
    rows = requirements(project_for(neutral, setup), setup)
    reopened = project_for(neutral, json.loads(json.dumps(setup, sort_keys=True)))
    assert [c["Id"] for c in reopened["Components"]] == list(setup["groups"])
    assert [t["Category"] for t in reopened["MvpTemplates"]] == list(setup["templates"])
    refusal(lambda: project_for(neutral, dict(setup, componentOrder=["frame"] * 33)), "component order")
    for role in ("fl_upper_wishbone", "fl_halfshaft"):
        groups = dict(setup["groups"], panel_nose=dict(role=role, representation="visual_only"))
        refusal(lambda: project_for(neutral, dict(setup, groups=groups)), "multiple owners")
    direct = [dict(id=key, owner=row["owner"], mode="point", source=key) for key, row in rows.items()]
    _, baseline = resolve(neutral, setup, direct)
    with ZipFile(FIXTURE / "capture.zip") as archive:
        definition = json.loads(archive.read("definition.json"))
        reference = position_rows(definition)
        sealed = named_points(json.loads(archive.read("project.json")), definition)
    assert baseline == {p["id"]: (p["owner"], p["position"]) for p in sealed}
    assert len(baseline) == 70 and {key: xyz for key, (_, xyz) in baseline.items()} == reference
    mirrors = {key: key[0] + "L" + key[2:] for key in rows if key.startswith(("FR.", "RR."))}
    mirrors.update({"fr_halfshaft.inner_joint": "fl_halfshaft.inner_joint",
                    "rr_halfshaft.inner_joint": "rl_halfshaft.inner_joint"})
    reuse = {corner.lower() + "_halfshaft.outer_joint": corner + ".hub" for corner in ("FL", "FR", "RL", "RR")}
    reduced = []
    for choice in direct:
        key = choice["id"]
        if key in mirrors:
            choice = dict(choice, mode="mirror", source=mirrors[key])
        elif key in reuse:
            choice = dict(choice, mode="reuse", source=reuse[key])
        reduced.append(choice)
    csv_rows = list(csv.reader(io.StringIO(neutral["locations"])))
    keep = [r for r in csv_rows if r[0] not in mirrors and r[0] not in reuse]
    def subset(records):
        stream = io.StringIO()
        csv.writer(stream).writerows(records)
        return dict(neutral, locations=stream.getvalue())
    smaller = subset(keep)
    project, actual = resolve(smaller, setup, reduced)
    assert len(keep) - 1 == 46 and actual == baseline
    assert len(project["Connections"]) == 22 and len(project["JointWorkspace"]["Bindings"]) == 48
    refusal(lambda: resolve(smaller, setup, reduced[1:]), "Unresolved request")
    refusal(lambda: resolve(smaller, setup, [dict(reduced[0], owner="engine"), *reduced[1:]]), "foreign owner")
    refusal(lambda: resolve(smaller, dict(setup, mirrorPlane=None), reduced), "confirm")
    key = "FR.upper_ball"
    x, y, z = reference[key]
    keep.append([key, x + .002, z, -y])
    overrides = [dict(row, mode="point", source=key) if row["id"] == key else row for row in reduced]
    _, asymmetry = resolve(subset(keep), setup, overrides)
    assert asymmetry == dict(baseline, **{key: (baseline[key][0], [x + .002, y, z])})
    result = dict(full=len(direct), supplied=len(keep)-2, mirrors=len(mirrors), reuses=len(reuse),
                  manual_exception=key, asymmetric_rows=len(keep)-1, unresolved=0)
    result["full_actions"] = exercise_dialog(output, "full", neutral, setup, baseline, checks)
    renamed = dict(neutral, locations=neutral["locations"].replace("FL.upper_ball,", "measurement 42,"))
    assert exercise_dialog(output, "renamed", renamed, setup, baseline, checks) == 2
    result["reduced_actions"] = exercise_dialog(output, "reduced", smaller, setup, baseline, checks)
    result["asymmetric_actions"] = exercise_dialog(output, "asymmetric", subset(keep), setup, asymmetry, checks)
    assert (result["full_actions"], result["reduced_actions"], result["asymmetric_actions"]) == (1, 3, 3)
    result["retained"] = test_reimport(output, source, checks, asymmetry)
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("PASS", result)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
