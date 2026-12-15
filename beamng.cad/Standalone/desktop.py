"""Private file protocol between the Windows desktop and its installed capture workers."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace import save_camera, scene
from capture_manifest import digest
from vehicle_capture import build_vehicle


def respond(job, result):
    (job / "response.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


def run(job):
    request = json.loads((job / "request.json").read_bytes())
    manifest = Path(request["manifest"]).resolve(strict=True)
    if request["operation"] == "open":
        result = scene(manifest, digest(manifest))
        if (job / "cancel").exists():
            raise InterruptedError("Cancelled")
        return respond(job, result)

    target = Path(request["output"]).resolve()
    if target.is_relative_to(manifest.parent) or target.exists():
        raise ValueError("Choose a new folder outside the source capture.")
    cancel = job / "cancel"
    # Keep the destination invisible until the edit or build has completed and
    # the user can no longer cancel it. Renames stay on the destination volume.
    with TemporaryDirectory(dir=target.parent) as temporary:
        staged = Path(temporary) / "result"
        if request["operation"] == "edit":
            receipt = save_camera(manifest, request, request["change"], staged)
            result = scene(staged / "capture.json", receipt["snapshot"])
        elif request["operation"] == "export":
            receipt = build_vehicle(manifest, request["snapshot"], staged, cancel_file=cancel)
            package = json.loads((staged / "static_frame_build.json").read_bytes())["zip_file"]
            if digest(staged / package) != receipt["zipSha256"]:
                raise ValueError("The exported package does not match its build receipt.")
            result = {"package": str(target / package)}
        else:
            raise ValueError("Unknown desktop operation.")
        respond(job, result)
        if cancel.exists():
            raise InterruptedError("Cancelled")
        staged.rename(target)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    try:
        run(directory)
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
