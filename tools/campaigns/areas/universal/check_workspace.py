"""Exercise the production workspace on a sealed Roadster copy in a Windows STA."""
import json
from pathlib import Path
import sys

from check_seat_camera import ARCHIVE_SHA, FIXTURE, ROOT, digest, unpack_capture

sys.path.insert(0, str(ROOT / "beamng.cad/Standalone"))
from capture_manifest import CaptureError
from workspace import named_points, open_workspace, scene


def expect_refusal(manifest, pin, code):
    try:
        scene(manifest, pin)
    except CaptureError as error:
        if error.diagnostic["code"] != code:
            raise
    else:
        raise AssertionError(f"Workspace accepted {code}")


def expect_points_unavailable(archive, destination, edit_definition, message):
    # Re-pin the edited template so this exercises the engineering check, not the hash guard.
    manifest = unpack_capture(archive, destination)
    data = json.loads(manifest.read_bytes())
    path = manifest.parent / "definition.json"
    definition = json.loads(path.read_bytes())
    edit_definition(definition)
    path.write_text(json.dumps(definition), encoding="utf-8")
    next(row for row in data["files"] if row["path"] == path.name)["sha256"] = digest(path)
    manifest.write_text(json.dumps(data), encoding="utf-8")
    loaded = scene(manifest, digest(manifest))
    if loaded["points"] or message not in (loaded["pointError"] or ""):
        raise ValueError(f"Expected no points and a warning containing {message!r}")
    if len(loaded["components"]) != 33 or sum(len(c["bodies"]) for c in loaded["components"]) != 62:
        raise ValueError("A point warning removed verified geometry")


def run(output, checks):
    archive = FIXTURE / "capture.zip"
    if digest(archive) != ARCHIVE_SHA:
        raise ValueError("Unexpected Roadster fixture")
    output.mkdir(parents=True)
    parent = unpack_capture(archive, output / "original")
    files = {p: digest(p) for p in parent.parent.rglob("*") if p.is_file()}
    pin = files[parent]
    expect_refusal(parent, "0" * 64, "snapshot_mismatch")
    project = json.loads((parent.parent / "project.json").read_bytes())
    definition = json.loads((parent.parent / "definition.json").read_bytes())
    points = named_points(project, definition)
    if len(points) != 70 or len({tuple(p["position"]) for p in points}) != 66:
        raise ValueError("Point multiplicity changed")
    by_id = {p["id"]: p for p in points}
    catalog = json.loads((ROOT / "beamng.cad/FramePipeline/template_catalog.json").read_bytes())
    roles = {row["id"]: row["role"] for group in catalog["mvp_template_sets"] for option in group["options"]
             if option["id"] == definition["templates"][group["id"]] for row in option.get("joint_requests", [])}
    if len(roles) != 36:
        raise ValueError("Unexpected Roadster suspension inventory")
    for corner, joints in definition["hardpoints"].items():
        for key, position in joints.items():
            record = by_id[f"{corner}.{key}"]
            # This fixture names the physical components after their catalog roles.
            if record["position"] != position or record["owner"] != roles[record["id"]]:
                raise ValueError("A suspension point moved or changed owner")
    wheel = next(c for c in project["Components"] if c["Id"] == "fl_wheel")
    wheel["Representation"] = "visual_only"
    try:
        named_points(project, definition)
    except ValueError as error:
        if "physical owner" not in str(error):
            raise
    else:
        raise AssertionError("A visual wheel was accepted as a hub owner")
    wheel["Representation"] = "physical"
    for owner, rows in definition["fixed_mounts"].items():
        for index, position in enumerate(rows):
            record = by_id[f"{owner}_{index}"]
            if record["owner"] != owner or record["position"] != position:
                raise ValueError("The fixed mount moved or changed owner")
    for family, suffixes in (("halfshafts", ("inner_joint", "outer_joint")),
                             ("shafts", ("input_joint", "output_joint"))):
        for owner, shaft in definition[family].items():
            for end, suffix in zip(("inner", "outer"), suffixes):
                record = by_id[owner + "." + suffix]
                if record["owner"] != owner or record["position"] != shaft[end]:
                    raise ValueError("The shaft endpoint moved or changed owner")
    definition["halfshafts"]["foreign"] = definition["halfshafts"].pop("fl_halfshaft")
    try:
        named_points(project, definition)
    except ValueError as error:
        if "Unknown physical owner" not in str(error):
            raise
    else:
        raise AssertionError("Missing endpoint owner was accepted")
    child = output / "edited"
    receipt = open_workspace(checks, parent, pin, child)
    if receipt["parentSnapshot"] != pin or receipt["snapshot"] != digest(child / "capture.json"):
        raise ValueError("Wrong camera edit lineage")
    cancelled = output / "cancelled"
    reopened = open_workspace(checks, child / "capture.json", receipt["snapshot"], cancelled)
    if reopened is not None or cancelled.exists():
        raise ValueError("Closing the workspace wrote another capture")
    if digest(archive) != ARCHIVE_SHA or files != {p: digest(p) for p in parent.parent.rglob("*") if p.is_file()}:
        raise ValueError("Workspace changed a source artifact")

    # Re-pin a separate malformed copy so the ownership check runs past hash verification.
    manifest = unpack_capture(archive, output / "missing")
    data = json.loads(manifest.read_bytes())
    project = json.loads((manifest.parent / "project.json").read_bytes())
    del data["vehicleBindings"]["geometry"][project["Components"][0]["GeometryDirectory"]]
    manifest.write_text(json.dumps(data), encoding="utf-8")
    expect_refusal(manifest, digest(manifest), "missing_binding")
    expect_points_unavailable(archive, output / "missing-hub",
                              lambda definition: definition["hardpoints"]["FL"].pop("hub"), "hub")
    expect_points_unavailable(archive, output / "missing-shaft",
                              lambda definition: definition["halfshafts"].pop("fl_halfshaft"),
                              "Missing reviewed halfshaft endpoints for fl_halfshaft")
    expect_points_unavailable(archive, output / "missing-shafts", lambda definition: definition.pop("halfshafts"),
                              "Missing reviewed halfshaft endpoints for fl_halfshaft")
    for parent_id in ("foreign", "panel_nose", "engine"):
        def set_fastener(definition):
            definition["attachment_contract"] = [
                dict(id="suspect", parent=parent_id, child="engine", position=[0, 0, 0])
            ]
        expect_points_unavailable(archive, output / f"fastener-{parent_id}", set_fastener,
                                  "Invalid physical parent for fastener suspect")
    result = dict(archive_sha256=ARCHIVE_SHA, parent_snapshot=pin, edited_snapshot=receipt["snapshot"],
                  components=33, bodies=62, triangles=28224, center_hit="panel_floor",
                  named_points=len(points), coincident_pairs=4)
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("PASS", result)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
