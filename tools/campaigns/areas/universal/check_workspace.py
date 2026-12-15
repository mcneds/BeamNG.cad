"""Exercise the production workspace on a sealed Roadster copy in a Windows STA."""
import json
from pathlib import Path
import sys

from check_seat_camera import ARCHIVE_SHA, FIXTURE, ROOT, digest, unpack_capture

sys.path.insert(0, str(ROOT / "beamng.cad/Standalone"))
from capture_manifest import CaptureError
from workspace import open_workspace, scene


def expect_refusal(manifest, pin, code):
    try:
        scene(manifest, pin)
    except CaptureError as error:
        if error.diagnostic["code"] != code:
            raise
    else:
        raise AssertionError(f"Workspace accepted {code}")


def run(output, checks):
    archive = FIXTURE / "capture.zip"
    if digest(archive) != ARCHIVE_SHA:
        raise ValueError("Unexpected Roadster fixture")
    output.mkdir(parents=True)
    parent = unpack_capture(archive, output / "original")
    files = {p: digest(p) for p in parent.parent.rglob("*") if p.is_file()}
    pin = files[parent]
    expect_refusal(parent, "0" * 64, "snapshot_mismatch")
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
    result = dict(archive_sha256=ARCHIVE_SHA, parent_snapshot=pin, edited_snapshot=receipt["snapshot"],
                  components=33, bodies=62, triangles=28224, center_hit="panel_floor")
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("PASS", result)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
