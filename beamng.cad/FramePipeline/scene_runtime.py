"""Stage exact packages, run a revision-attested scene and query its recorded vehicle sessions."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import time
import zipfile

from capture_manifest import digest
from runtime_record import inspect_revision


def vector(value, positive=False):
    if not isinstance(value, list) or len(value) != 3 or not all(
        type(x) in (float,int) and math.isfinite(x) and (not positive or x > 0) for x in value
    ):
        raise ValueError("Supply three finite coordinates or three positive box dimensions")
    return value


def prepare(spec):
    if spec.get("version") != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]+", spec["map"]):
        raise ValueError("Invalid scene version or map")
    seconds = spec.get("seconds", 1)
    if type(seconds) not in (float,int) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Specify a positive finite duration in simulation seconds")
    boxes = []
    for box in spec.get("primitives", []):
        if box["kind"] != "box":
            raise ValueError("Select the box primitive")
        boxes.append(dict(kind="box", size=vector(box["size"], True), position=vector(box["position"])))
    vehicles, packages = [], {}
    for car in spec["vehicles"]:
        revision = car["revision"]
        build, archive, raw, marker = inspect_revision(car["package"], revision)
        model = json.loads(raw)["model"]
        if model in packages and packages[model][1] != build["zip_sha256"]:
            raise ValueError("The same vehicle model cannot mount two different packages in one scene")
        packages[model] = (archive, build["zip_sha256"])
        vehicles.append(dict(model=model, revision=revision, position=vector(car["position"]),
                             deviceId=marker["deviceId"], effectiveRatio=marker["effectiveRatio"]))
    if not vehicles:
        raise ValueError("A scene requires at least one pinned vehicle")
    return dict(version=1,map=spec["map"],seconds=seconds,primitives=boxes,vehicles=vehicles), packages


def requirements(spec, runtime, no_ui, native_api):
    requested = spec.get("requirements", {})
    if not isinstance(requested, dict) or set(requested) - {"runtime","noUI","noGPU","nativeAPI","physicsHz"}:
        raise ValueError("Select runtime, noUI, noGPU, nativeAPI or physicsHz in scene requirements")
    for key in ("noUI","noGPU","nativeAPI"):
        if key in requested and type(requested[key]) is not bool:
            raise ValueError("Use a boolean for " + key)
    if requested.get("runtime", runtime) != runtime or requested.get("noUI", no_ui) != no_ui:
        raise ValueError("Select the matching scene executor and UI launch option")
    if not native_api and (requested.get("noGPU") or requested.get("nativeAPI") or requested.get("physicsHz", 2000) != 2000):
        raise ValueError("Use scene.runTech for null rendering, a custom physics rate or the native Tech API")
    if "physicsHz" in requested and (type(requested["physicsHz"]) is not int or requested["physicsHz"] < 1):
        raise ValueError("Select a positive integer physicsHz")
    return requested


def inspect_scene(receipt, session_id, view, member=None, receipt_hash=None, revision=None):
    receipt = Path(receipt)
    raw = receipt.read_bytes()
    if receipt_hash is not None and hashlib.sha256(raw).hexdigest() != receipt_hash:
        raise ValueError("Scene receipt differs from the requested hash")
    meta = json.loads(raw)
    matches = [v for v in meta["vehicles"] if v["vehicleSessionId"] == session_id]
    if len(matches) != 1:
        raise ValueError("Vehicle session is absent from this scene receipt")
    car, = matches
    if revision is not None and car["revision"] != revision:
        raise ValueError("Vehicle session observed a different revision")
    if view == "telemetry":
        trace = (receipt.parent / car["telemetry"]).resolve()
        if not trace.is_relative_to(receipt.parent.resolve()):
            raise ValueError("Recorded telemetry path differs")
        raw = trace.read_bytes()
        if hashlib.sha256(raw).hexdigest() != car["telemetrySha256"]:
            raise ValueError("Recorded telemetry hash or path differs")
        return dict(vehicle=car, units=meta["units"], timeBase=meta["timeBase"], samples=json.loads(raw))
    if view == "summary":
        return dict(vehicle=car, nodeCount=car["nodeCount"], beamCount=car["beamCount"])
    package = meta["packages"][car["model"]]
    if digest(Path(package["source"])) != package["sha256"]:
        raise ValueError("Vehicle package changed")
    with zipfile.ZipFile(package["source"]) as z:
        files = sorted(n for n in z.namelist() if n.startswith("vehicles/"+car["model"]+"/") and n.endswith(".jbeam"))
        if member is None:
            return dict(vehicleSessionId=session_id,revision=car["revision"],members=files)
        if member not in files:
            raise ValueError("Select a JBeam member of this vehicle package")
        data=z.read(member)
        return dict(vehicleSessionId=session_id,revision=car["revision"],member=member,sha256=hashlib.sha256(data).hexdigest(),
                    text=data.decode("utf-8-sig"))


def run_scene(spec, project, output, session_type, no_ui, native_probe=None):
    from frame_harness.build import write_json
    requested = requirements(spec, "BeamNG.tech" if native_probe else "BeamNG.drive", no_ui, bool(native_probe))
    req, packages = prepare(spec)
    output = Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    with session_type(project, "vehicle", no_ui=no_ui) as session:
        if not session.artifacts.disposable:
            raise ValueError("Select an owned profile under the development runs directory")
        req["sessionId"]=session.id
        ui = Path(__file__).with_name("game_ui")
        mod = session.root / "mods/unpacked" / session.namespace
        for name in ("lua/ge/extensions/cadScene.lua","lua/vehicle/extensions/cadTune.lua"):
            target = mod / name
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ui/name, target)
        inventory = {}
        for model,(archive,sha) in packages.items():
            session.artifacts.stage(archive,"scene-"+sha+".zip",sha)
            inventory[model]=dict(source=str(session.artifacts.object_path(sha)),sha256=sha)
        mailbox = session.root / "settings/cad-scene"
        write_json(mailbox/"request.json", req)
        (mailbox/"reply.json").unlink(missing_ok=True)
        session.start(output)
        write_json(output/"session.json",session.launch)
        deadline = time.monotonic()+project.startup_timeout+project.test_timeout
        try:
            while True:
                try:
                    reply = json.loads((mailbox/"reply.json").read_bytes())
                    break
                except (FileNotFoundError, PermissionError, json.JSONDecodeError):
                    pass
                if session.process.poll() is not None or time.monotonic()>=deadline:
                    raise RuntimeError("Scene executor exited or timed out before acknowledgement")
                time.sleep(.2)
            if reply.get("state")!="completed":
                raise ValueError(reply.get("reason","Scene incomplete"))
            if reply["sessionId"]!=session.id or reply["map"]!=req["map"] or len(reply["vehicles"])!=len(req["vehicles"]):
                raise ValueError("Scene identity, map or spawn count differs")
            if len(reply.get("primitives",[]))!=len(req["primitives"]):
                raise ValueError("Primitive count differs")
            for actual, expected in zip(reply.get("primitives",[]),req["primitives"]):
                if actual["size"]!=expected["size"] or math.dist(actual["position"],expected["position"])>1e-4:
                    raise ValueError("Primitive dimensions or position differ")
            traces=reply.pop("samples")
            if len(traces)!=len(req["vehicles"]) or len({v["vehicleId"] for v in reply["vehicles"]})!=len(traces):
                raise ValueError("Expected distinct recorded instances")
            for car, expected, samples in zip(reply["vehicles"], req["vehicles"], traces):
                if any(car.get(k)!=expected[k] for k in ("model","revision","deviceId","effectiveRatio")) or not samples:
                    raise ValueError("Recorded vehicle differs from its pinned request")
                name="vehicle-"+str(car["vehicleId"])+".json"
                write_json(output/name,samples)
                car.update(telemetry=name,telemetrySha256=digest(output/name))
            if native_probe:
                reply["nativeApi"]=native_probe(session,reply)
            settings = dict(runtime="BeamNG.tech" if native_probe else "BeamNG.drive", noUI=no_ui,
                            noGPU="null" in reply["renderer"].lower(), nativeAPI=bool(native_probe),
                            physicsHz=reply["physicsHz"])
            if any(settings[key] != value for key, value in requested.items()):
                raise ValueError("Effective executor settings differ from requested requirements: " + json.dumps(settings))
            reply.update(requestedSettings=requested, effectiveSettings=settings)
            reply.update(request=req,packages=inventory, executable=project.executable.name,
                         requestedNoUI=no_ui, units={"t":"s","position":"m","velocity":"m/s"},
                         timeBase="Accumulated GE simulation time since all requested instances acknowledged",
                         qualificationStatus="not_qualified")
            write_json(output/"scene.json",reply)
            return dict(receipt=str(output/"scene.json"), sha256=digest(output/"scene.json"), sessionId=session.id)
        finally:
            (mailbox/"request.json").unlink(missing_ok=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    ops=parser.add_subparsers(dest="op",required=True)
    run=ops.add_parser("scene.run")
    for key in ("spec","game","profile","output"):
        run.add_argument("--"+key,type=Path,required=True)
    run.add_argument("--no-ui",action="store_true")
    read=ops.add_parser("scene.inspect")
    read.add_argument("receipt",type=Path)
    read.add_argument("--vehicle-session",required=True)
    read.add_argument("--view",choices=["telemetry","summary","jbeam"],required=True)
    read.add_argument("--member")
    read.add_argument("--receipt-sha256")
    read.add_argument("--revision")
    args=parser.parse_args()
    if args.op=="scene.inspect":
        return inspect_scene(args.receipt,args.vehicle_session,args.view,args.member,args.receipt_sha256,args.revision)
    from calibration_worker import HARNESS
    from frame_harness.models import HarnessProject
    from frame_harness.session import DriveSession
    class SceneSession(DriveSession):
        def extension_command(self):
            return "extensions.addModulePath('/mods/unpacked/vehicle_harness/lua/ge/extensions/');extensions.load('cadScene')"
    project=HarnessProject(game=args.game.resolve(),userpath=args.profile.resolve(),runs=args.output.resolve(),
                           startup_timeout=300,test_timeout=120)
    return run_scene(json.loads(args.spec.read_text(encoding="utf-8-sig")),project,args.output,SceneSession,args.no_ui)

if __name__=="__main__":
    try:
        print(json.dumps(main()))
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        print(json.dumps({"error":str(exc)}))
        raise SystemExit(1)
