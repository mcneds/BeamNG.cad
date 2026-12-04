"""Pin and reduce one archived Mochi maneuver with its original datum and protocol."""
import argparse
import hashlib
import inspect
import json
from pathlib import Path
import re
import shutil
import tempfile

import numpy as np
from reduce import reduce, rigid_fit


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plan(native, recording, plant):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+-[1-9][0-9]*", recording):
        raise ValueError("Select one named maneuver repeat")
    paths = {"plant.npz":plant, "reference.json":native/"reference.json", "protocol.json":native/"protocol.json"}
    for name in ("drive.json","parameters.json","completion.json","course.json"):
        paths[name] = native/recording/name
    owners = [Path(__file__), Path(inspect.getfile(reduce)), Path(inspect.getfile(rigid_fit))]
    pin = dict(version=1, protocol="mochi.maneuverReduction/v1", recording=recording, numpy=np.__version__,
               implementation={p.name:digest(p) for p in owners}, hashes={name:digest(path) for name,path in paths.items()})
    return pin, paths


def run(pin, native, plant, output):
    actual, paths = plan(native, pin["recording"], plant)
    if actual != pin:
        raise ValueError("Reduction inputs or implementation differ from the pinned plan")
    if output.exists():
        raise ValueError("Choose a fresh reduction directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        for name,path in paths.items():
            shutil.copyfile(path, root/name)
            if digest(root/name) != pin["hashes"][name]:
                raise ValueError("Recording input changed during reduction: " + name)
        meta = json.loads((root/"reference.json").read_bytes())
        spec = json.loads((root/"protocol.json").read_bytes())
        parameters = json.loads((root/"parameters.json").read_bytes())
        case_id = pin["recording"].rsplit("-",1)[0]
        cases = [c for c in spec["cases"] if c["id"] == case_id]
        if cases != [parameters["case"]] or spec["baseline_sha256"] != meta["archive_sha256"]:
            raise ValueError("Recording parameters or baseline differ from the archived protocol")
        with np.load(root/"plant.npz") as reference:
            if reference["source"][0] != meta["manifest_sha256"]:
                raise ValueError("Plant datum differs from the native reference")
            channels, quality = reduce(root,meta,cases[0],reference["matched"][1:4])
        staged = root/"published"
        staged.mkdir()
        data = staged/"channels.npz"
        np.savez_compressed(data, **channels)
        units = {"t":"s"}
        for channel in channels:
            if channel == "t":
                continue
            suffixes = (("_deg_s","deg/s"),("_rad_s","rad/s"),("_m_s","m/s"),("_mm","mm"),
                        ("_deg","deg"),("_rad","rad"),("_N","N"),("_m","m"))
            units[channel] = next((unit for suffix,unit in suffixes if channel.endswith(suffix)), "1")
        receipt = dict(plan=pin, channels=list(channels), units=units, recordingValid=not quality["flags"], quality=quality,
                       data=data.name, sha256=digest(data))
        (staged/"reduction.json").write_text(json.dumps(receipt,allow_nan=False),encoding="utf-8")
        staged.rename(output)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    ops = parser.add_subparsers(dest="op", required=True)
    for operation in ("recording.planReduction","recording.reduce"):
        sub = ops.add_parser(operation)
        sub.add_argument("--native",type=Path,required=True)
        sub.add_argument("--plant",type=Path,required=True)
        if operation == "recording.planReduction":
            sub.add_argument("--recording",required=True)
        else:
            sub.add_argument("--plan",type=Path,required=True)
            sub.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    try:
        if args.op == "recording.reduce":
            reply = run(json.loads(args.plan.read_text(encoding="utf-8-sig")),args.native,args.plant,args.output)
        else:
            reply,_ = plan(args.native,args.recording,args.plant)
        print(json.dumps(reply,allow_nan=False))
    except (OSError,ValueError,KeyError) as error:
        print(json.dumps({"error":str(error)}))
        raise SystemExit(2)
