"""Verify the in-game variant extension against two selectable real revisions in an isolated Drive profile."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
PIPELINE=ROOT/"beamng.cad/FramePipeline"
sys.path.insert(0,str(PIPELINE))
from calibration_worker import HARNESS
from frame_harness.models import HarnessProject
from frame_harness.runner import exclusive_userpath, prepare_userpath
from game_variant import process
from runtime_record import inspect_revision


def check(args):
    parents=[args.other,args.parent]
    revision=json.loads((args.parent/"capture-build.json").read_bytes())["revision"]
    build,archive,raw,variant=inspect_revision(args.parent,revision)
    manifest=json.loads(raw)
    if args.run.exists():
        raise ValueError("Select a fresh experiment directory")
    args.run.mkdir(parents=True)
    outputs=args.run/"children"
    outputs.mkdir()
    project=HarnessProject(game=args.game,userpath=args.run/"profile",runs=args.run)
    folder=prepare_userpath(project)
    mailbox=folder/"settings/cad-variants"
    mailbox.mkdir(parents=True)
    if abs(variant["effectiveRatio"])==args.ratio:
        raise ValueError("Choose a distinct preview ratio")
    plan=dict(model=manifest["model"],config=manifest["config"],parent=revision,ratio=args.ratio)
    (mailbox/"probe-plan.json").write_text(json.dumps(plan))
    mod=folder/"mods/unpacked/cad_api"
    shutil.copytree(PIPELINE/"game_ui",mod)
    shutil.copy2(Path(__file__).with_name("variant_probe.lua"),mod/"lua/ge/extensions/variantProbe.lua")
    shutil.copy2(archive,folder/"mods/cad-api-parent.zip")
    command=[str(project.executable),"-userpath",str(project.userpath.resolve()),"-lua",
             "extensions.addModulePath('/mods/unpacked/cad_api/lua/ge/extensions/');extensions.load('variantProbe')"]
    if args.no_ui:
        command.append("-noui")
    with exclusive_userpath(project), (args.run/"drive.log").open("w") as log:
        game=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,cwd=args.game)
        print(f"Owned BeamNG PID {game.pid}",flush=True)
        try:
            stop=time.monotonic()+args.timeout
            while time.monotonic()<stop and game.poll() is None:
                process(mailbox,parents,args.capture,variant["snapshot"],outputs,args.cgal)
                for reply in mailbox.glob("reply-*.json"):
                    outcome=json.loads(reply.read_bytes())
                    if outcome.get("state")=="failed":
                        raise RuntimeError(f"Variant build failed: {outcome.get('reason')}")
                time.sleep(.5)
        finally:
            if game.poll() is None:
                game.terminate()
            game.wait(timeout=30)
    status=json.loads((mailbox/"probe-status.json").read_bytes()) if (mailbox/"probe-status.json").is_file() else {}
    if status.get("phase")!="complete":
        raise RuntimeError(f"Drive probe stopped before child confirmation: {status}")
    observed={kind:json.loads((mailbox/f"observed-{kind}.json").read_bytes()) for kind in ("parent","preview","child")}
    if not (observed["parent"]["revision"]==observed["preview"]["revision"]==revision
            and observed["preview"]["vehicleId"]==observed["parent"]["vehicleId"]
            and observed["parent"]["effectiveRatio"]==variant["effectiveRatio"]
            and abs(observed["child"]["effectiveRatio"])==args.ratio
            and observed["child"]["effectiveRatio"]==observed["preview"]["effectiveRatio"]):
        raise ValueError("The parent, preview and child observations do not match")
    child=next(outputs.glob("*/capture-build.json"))
    pin=json.loads(child.read_bytes())
    if pin["revision"]!=observed["child"]["revision"] or pin["parentRevision"]!=revision or pin["revision"]==revision:
        raise ValueError("The loaded child differs from the built revision")
    print(json.dumps(dict(parent=revision,child=pin["revision"],observations=observed,noUi=args.no_ui)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("run","parent","other","game","capture"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--cgal")
    parser.add_argument("--ratio",type=float,required=True)
    parser.add_argument("--timeout",type=int,default=1200)
    parser.add_argument("--no-ui",action="store_true")
    check(parser.parse_args())
