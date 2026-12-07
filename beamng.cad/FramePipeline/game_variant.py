"""Serve in-game ratio variant requests against explicitly selected parents and a pinned CAD capture."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

from capture_manifest import digest
from runtime_record import inspect_revision
from vehicle_capture import build_vehicle


def publish_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        json.dump(data, file, allow_nan=False)
    os.replace(file.name, path)


def resolve_parent(parents, observation, snapshot):
    for folder in parents:
        receipt = folder / "capture-build.json"
        if not receipt.is_file():
            continue
        pin = json.loads(receipt.read_bytes())
        if pin.get("revision") != observation.get("revision"):
            continue
        build, _, _, variant = inspect_revision(folder, pin["revision"])
        if (pin["zipSha256"] != build["zip_sha256"] or variant["snapshot"] != snapshot or
                any(variant[key] != observation.get(key) for key in ("deviceId","runtimeDevice"))):
            raise ValueError("Selected parent differs from the observed device, capture or archive")
        return variant
    raise ValueError("Register the exact captured build loaded by the player as a parent")


def save(parents, observation, capture, snapshot, output, cgal):
    parent = resolve_parent(parents, observation, snapshot)
    value = observation.get("effectiveRatio")
    if (type(observation.get("vehicleId")) is not int or type(value) not in (int,float)
            or not math.isfinite(value) or value * parent["effectiveRatio"] <= 0):
        raise ValueError("Expected an observed finite ratio with the parent's driveline direction")
    return build_vehicle(capture, snapshot, output, cgal, device=parent["deviceId"], ratio=abs(value),
                         parent_revision=parent["revision"])


def process(mailbox, parents, capture, snapshot, outputs, cgal):
    request = mailbox / "request.json"
    if not request.is_file():
        return False
    try:
        data = json.loads(request.read_bytes())
    except (OSError,ValueError):
        return False  # The game is still publishing the request.
    if not isinstance(data, dict):
        return False
    key = data.get("id")
    if data.get("version") != 1 or not isinstance(key,str) or not re.fullmatch(r"[a-z0-9-]{1,80}",key):
        return False
    reply_path = mailbox / ("reply-" + key + ".json")
    if reply_path.exists():
        return False
    output = outputs / key
    try:
        observed = data["observed"]
        if not isinstance(observed, dict):
            raise ValueError("Supply the observation from the spawned vehicle")
        parent = resolve_parent(parents, observed, snapshot)
        publish_json(mailbox / ("progress-" + key + ".json"), dict(phase="building",parent=parent["revision"]))
        if output.exists():
            receipt = json.loads((output / "capture-build.json").read_bytes())
            if (receipt.get("parentRevision") != parent["revision"] or receipt.get("effectiveRatio") != observed["effectiveRatio"]
                    or receipt.get("snapshot") != snapshot):
                raise ValueError("The request ID already belongs to a different build")
        else:
            receipt = save(parents, observed, capture, snapshot, output, cgal)
        build, archive, manifest, _ = inspect_revision(output, receipt["revision"])
        package = mailbox / (receipt["revision"] + ".zip")
        with tempfile.NamedTemporaryFile(dir=mailbox, delete=False) as file:
            staging = Path(file.name)
        try:
            shutil.copyfile(archive, staging)
            if digest(staging) != build["zip_sha256"]:
                raise ValueError("Staged package differs from the built ZIP")
            os.replace(staging, package)
        finally:
            staging.unlink(missing_ok=True)
        meta=json.loads(manifest)
        response=dict(state="built",revision=receipt["revision"],parent=parent["revision"],model=meta["model"],
                      config=meta["config"],effectiveRatio=receipt["effectiveRatio"])
        parents.append(output)
    except (ValueError,OSError,KeyError,TypeError,RuntimeError) as error:
        response=dict(state="failed",reason=str(error))
    publish_json(reply_path,dict(id=key,**response))
    return True


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",type=Path,required=True)
    parser.add_argument("--snapshot",required=True)
    parser.add_argument("--parent",type=Path,action="append",required=True)
    parser.add_argument("--outputs",type=Path,required=True)
    parser.add_argument("--mailbox",type=Path,required=True)
    parser.add_argument("--cgal")
    parser.add_argument("--once",action="store_true")
    args=parser.parse_args()
    args.outputs.mkdir(parents=True,exist_ok=True)
    args.mailbox.mkdir(parents=True,exist_ok=True)
    parents=list(args.parent)
    parents.extend(p.parent for p in args.outputs.glob("*/capture-build.json"))
    # One consumer owns the mailbox. The lock is released if it exits.
    from harness_jobs import execution_lock
    with execution_lock(args.mailbox) as acquired:
        if not acquired:
            parser.exit(1,"Another variant service owns this mailbox\n")
        while True:
            process(args.mailbox,parents,args.capture,args.snapshot,args.outputs,args.cgal)
            if args.once:
                break
            time.sleep(.5)
