"""Exercise the production template intake, mount plan, input seals and reimport repairs."""
import copy
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "beamng.cad/Standalone"))
import neutral
import neutral_properties
from neutral_template import assemble
from point_assignments import project_for, requirements
from check_assignments import setup_for
from check_neutral import benchmark, refusal
from check_seat_camera import ARCHIVE_SHA, FIXTURE
from vehicle_calibration import input_seals, validate_inputs
from vehicle_templates import frame_mount_plan


def engineering(recipe):
    options = {}
    shafts = {}
    for c in recipe["components"]:
        key = c["id"]
        options[key] = {"Method": "rigid" if key == "steering_rack" else "auto"}
        if c["surface_mass_mode"] == "ignore":
            options[key]["VisualParentId"] = "frame"
        if key.endswith("_halfshaft"):
            shafts[key] = dict(plunge_m=.06)
        if key in ("front_propshaft", "cvt_output_shaft"):
            shafts[key] = dict(inner_role="cvt" if key == "cvt_output_shaft" else "front_diff",
                               outer_role="rear_final_drive", plunge_m=.03)
    return dict(configuration="AnalyticRoadster", namespace="neutral_roadster", components=options,
                shafts=shafts, provenance="Reviewed synthetic fixture settings for the neutral intake test",
                steering="frame_fixed_rack", parameters=dict(travel_m=.16, steer_degrees=28., tire_radius_m=.28,
                    tire_width_m=.16, frequency_hz=1.5, damping_ratio=.65))


def run(parent, output):
    output.mkdir()
    archive = FIXTURE / "capture.zip"
    assert benchmark.digest(archive) == ARCHIVE_SHA
    recipe = benchmark.read(FIXTURE / "recipe.json")
    raw = neutral.load_project(parent / "measured.json", benchmark.digest(parent / "measured.json"))
    setup = setup_for(recipe)
    rows = requirements(project_for(raw, setup), setup)
    raw.update(setup=setup, selections=[dict(id=k, owner=v["owner"], mode="point", source=k) for k,v in rows.items()])
    config = engineering(recipe)
    path = output/"reviewed.json"
    engineering_file = output/"engineering.json"
    pin = neutral.save_project(raw, path)["snapshot"]
    config["project_snapshot"] = pin
    engineering_file.write_text(json.dumps(config), encoding="utf-8")
    command = [sys.executable, "-B", neutral.__file__, "check-intake", str(path),
               str(engineering_file), "--snapshot", pin]
    receipt = json.loads(subprocess.check_output(command))
    assert receipt == dict(snapshot=pin, components=33, assignments=70, frameMounts=40)
    invalid = output / "stale-settings.json"
    invalid.write_text(json.dumps(dict(config, project_snapshot="0" * 64)), encoding="utf-8")
    result = subprocess.run([*command[:5], str(invalid), *command[6:]], capture_output=True)
    assert result.returncode and b"Review engineering settings" in result.stderr
    wrong_parent = copy.deepcopy(config)
    wrong_parent["components"]["panel_nose"]["VisualParentId"] = "panel_nose"
    (output / "invalid-parent").mkdir()
    refusal(lambda: assemble(raw, wrong_parent, output / "invalid-parent"), "physical parent")
    def staged(model, folder, settings=config):
        target = output / folder
        target.mkdir()
        return assemble(model, settings, target)

    for owner in ("steering_rack", "engine"):
        model = copy.deepcopy(raw)
        sites = model["setup"]["mounts"]
        missing_ids = {site["id"] for site in sites if site["child"] == owner}
        model["setup"]["mounts"] = [site for site in sites if site["id"] not in missing_ids]
        model["selections"] = [row for row in model["selections"] if row["id"] not in missing_ids]
        refusal(lambda: staged(model, "missing-" + owner), "mounting sites for " + owner)

    model = copy.deepcopy(raw)
    for site in model["setup"]["mounts"]:
        if site["child"] == "accessory":
            site["child"] = "fl_halfshaft"
    for row in model["selections"]:
        if row["owner"] == "accessory":
            row["owner"] = "fl_halfshaft"
    refusal(lambda: staged(model, "overlap"), "Moving component fl_halfshaft")

    model = copy.deepcopy(raw)
    outer = next(row for row in model["selections"] if row["id"] == "fl_halfshaft.outer_joint")
    outer.update(mode="reuse", source="fl_halfshaft.inner_joint")
    refusal(lambda: staged(model, "coincident"), "invalid shaft length")
    excessive = copy.deepcopy(config)
    excessive["shafts"]["front_propshaft"]["plunge_m"] = 3.
    refusal(lambda: staged(raw, "plunge", excessive), "invalid shaft length")
    visual = copy.deepcopy(config)
    visual["components"]["panel_nose"]["VisualParentId"] = "fl_halfshaft"
    staged(raw, "zero-mass", visual)
    model = copy.deepcopy(raw)
    model["properties"]["sheet_policy"]["panel_nose"] = dict(mode="thickness", thickness_m=.002)
    refusal(lambda: staged(model, "visual", visual), "endpoint mass approximation")
    invalid_method = copy.deepcopy(config)
    invalid_method["components"]["steering_rack"]["Method"] = "invalid"
    refusal(lambda: staged(raw, "method", invalid_method), "generation method")

    project, intake = staged(raw, "first")
    definition = intake.as_tuple()[0]
    sealed = parent / "sealed"
    target = benchmark.read(sealed / "definition.json")
    assert definition == {k:v for k,v in target.items() if k != "declaration_source"}
    mount_plan = frame_mount_plan(target, benchmark.read(sealed/"project.json")["Components"])
    assert intake.mount_plan() == mount_plan
    # These two sealed files are comparison inputs to the invalidation test only.
    frame_part, = benchmark.read(sealed/"frame/identity/source.jbeam").values()
    reference = benchmark.read(sealed/"frame/calibration/reference.json")
    seals = input_seals(project, definition, frame_part, reference, "neutral_roadster", precision_version=2)
    profile = dict(inputs=seals, internal_capacity={}, input_precision_version=2)
    def validate(current, template):
        validate_inputs(profile, current, template, frame_part, reference, "neutral_roadster")

    reordered = dict(raw, occurrences=list(reversed(raw["occurrences"])), selections=list(reversed(raw["selections"])))
    header, *lines = raw["locations"].splitlines()
    reordered["locations"] = "\n".join([header,*reversed(lines)]) + "\n"
    other, other_intake = staged(reordered, "reordered")
    validate(other, other_intake.as_tuple()[0])
    assert other_intake.mount_plan() == mount_plan

    altered = copy.deepcopy(raw)
    entry, = [e for e in altered["properties"]["bodies"] if e["occurrence"] == "accessory"]
    entry["mass_kg"] *= 1.01
    entry["density_kg_m3"] *= 1.01
    other, next_intake = staged(altered, "mass")
    refusal(lambda: validate(other, next_intake.as_tuple()[0]), "Changed inputs: accessory.")

    adjusted = dict(raw)
    row = next(r for r in lines if r.startswith("FL.upper_ball,"))
    name, x, y, z = row.split(",")
    adjusted["locations"] = raw["locations"].replace(row, ",".join([name, str(float(x)+.002), y, z]))
    other, next_intake = staged(adjusted, "pickup")
    refusal(lambda: validate(other, next_intake.as_tuple()[0]), "resolved joints, steering, driveline or fasteners")

    missing = dict(raw, occurrences=[c for c in raw["occurrences"] if c["id"] != "accessory"])
    from point_assignments import retained_choices
    first = retained_choices(raw, missing, neutral.source_changes(raw, missing))
    again = missing.copy()
    second = retained_choices(missing, again, neutral.source_changes(missing, again))
    assert second == first and len(second["repair"]) == 3 and second["groups"] == ["accessory"]
    restored = raw.copy()
    third = retained_choices(again, restored, neutral.source_changes(again, restored))
    assert third["retained"] == 67 and third["repair"] == first["repair"]
    refusal(lambda: staged(restored, "refused"), "Repair changed")
    assert not (output/"refused/geometry").exists()
    assert neutral_properties.worker_id("left","body") != neutral_properties.worker_id("right","body")
    assert benchmark.digest(archive) == ARCHIVE_SHA
    report = dict(reference_locations=len(rows), worker_component_seals=len(seals["components"]),
                  mount_plan_sites=len(mount_plan), definition_and_mount_plan_match=True,
                  stable_after_reorder=True, density_mass_change_stale="accessory", moved_pickup_stale="definition",
                  remaining_after_owner_removed_twice=second["retained"], forced_review_after_owner_restored=3,
                  source_sha256=ARCHIVE_SHA)
    (output/"result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
