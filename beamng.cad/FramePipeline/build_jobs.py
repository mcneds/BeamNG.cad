"""Pinned inputs and committed package receipts for durable variant jobs."""
from dataclasses import dataclass
import json
import math
from pathlib import Path

import capture_manifest as capture
from runtime_record import inspect_revision


@dataclass(frozen=True, slots=True, init=False)
class PreparedBuild:
    """Immutable job payload issued only after checking the selected capture and override."""
    payload: str

    def __init__(self, manifest, snapshot, device, ratio, cgal=None):
        if not isinstance(snapshot, str) or not snapshot:
            raise ValueError("Supply the pinned capture snapshot")
        manifest = Path(manifest).resolve()
        raw, identity, _ = capture.load_manifest(manifest, snapshot)
        if not isinstance(device, str) or not device.strip() or type(ratio) not in (int, float) or not math.isfinite(ratio) or ratio <= 0:
            raise ValueError("Supply the authored reduction ID and a positive finite ratio")
        meta = json.loads(raw)
        request = {"manifest": str(manifest), "cgal": str(Path(cgal).resolve()) if cgal else None,
                   "plan": {"operation": "build.run", "version": 1, "snapshot": identity,
                            "projectId": meta["projectId"], "configuration": meta["configuration"],
                            "deviceId": device, "requestedRatio": ratio}}
        object.__setattr__(self, "payload", json.dumps(request, allow_nan=False))


def verify_package(directory, plan):
    receipt = json.loads((directory / "capture-build.json").read_bytes())
    build, archive, _, variant = inspect_revision(directory, receipt["revision"])
    for key in ("snapshot", "deviceId", "requestedRatio"):
        if receipt[key] != plan[key] or variant[key] != plan[key]:
            raise ValueError("Built package differs from submitted " + key)
    if capture.digest(archive) != receipt["zipSha256"] or build["zip_sha256"] != receipt["zipSha256"]:
        raise ValueError("Built ZIP differs from the original build receipt")
    return receipt


def execute_build(db, folder, token):
    from harness_jobs import execution_request
    from vehicle_capture import build_vehicle
    request = execution_request(db, folder.name, "build.run")
    plan = request["plan"]
    directory = folder / "package"
    # build_vehicle publishes by rename. Only a fully published package can be recovered.
    if not directory.exists():
        build_vehicle(Path(request["manifest"]), plan["snapshot"], directory, request["cgal"],
                      device=plan["deviceId"], ratio=plan["requestedRatio"], cancellation=token.is_set)
    verify_package(directory, plan)
    receipt_hash = capture.digest(directory / "capture-build.json")
    with db:
        db.execute("INSERT OR IGNORE INTO build_receipts(job,sha256) VALUES(?,?)",
                   (folder.name, receipt_hash))
        saved = db.execute("SELECT sha256 FROM build_receipts WHERE job=?", (folder.name,)).fetchone()
        if saved[0] != receipt_hash:
            raise ValueError("Build receipt differs from the original committed evidence")


def build_result(db, root, summary):
    if summary["state"] != "completed":
        return dict(version=1, **summary, build=None)
    job = summary["jobId"]
    directory = root / job / "package"
    row = db.execute("SELECT sha256 FROM build_receipts WHERE job=?", (job,)).fetchone()
    if row is None or capture.digest(directory / "capture-build.json") != row[0]:
        raise ValueError("Build receipt differs from committed job evidence")
    return dict(version=1, **summary, build=verify_package(directory, summary["plan"]),
                package=str(directory), receiptSha256=row[0])
