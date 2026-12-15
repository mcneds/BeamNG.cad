"""Record the fixed SolidWorks limit-strap fixture in an isolated Drive profile."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import uuid

if __package__:
    from .score import score
else:
    from score import score

HERE = Path(__file__).resolve().parent
MODEL = "cad_strap_probe"
PROJECT_FILE = "fixture.SLDASM.beamng-project.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def fixture(project, compile_rows):
    strap, = project["LimitStraps"]
    if (strap["TautLengthM"], strap["StiffnessNPerM"], strap["ExtensionDampingNsPerM"]) != (.45, 20000, 0):
        raise ValueError("Use the final saved project from Test-LimitStrap.ps1")
    nodes = [["id", "posX", "posY", "posZ"]]
    fixed = dict(datum=[0, 0, -.12], axisX=[.12, 0, -.12], axisY=[0, .12, -.12], axisZ=[0, 0, .03])
    for name, position in fixed.items():
        nodes.append([name, *position, dict(nodeWeight=20, fixed=True, collision=False, selfCollision=False)])
    beams = [["id1:", "id2:"]]
    cases = []
    for a, b, damping in [("pinA", "pinB", 0), ("pinC", "pinD", 200)]:
        points = {a: dict(position=[0, 0, 0]), b: dict(position=[.4, 0, 0])}
        inputs = project
        if damping:
            variant = dict(strap, Id="damped", ExtensionDampingNsPerM=damping)
            inputs = dict(project, LimitStraps=[variant])
        row, = compile_rows(inputs, points, {a: "ownerA", b: "ownerB"})
        # Translate the second pair together after matching in assembly coordinates.
        for name, point in points.items():
            nodes.append([name, point["position"][0], .3 if damping else 0, 0,
                          dict(nodeWeight=20, collision=False, selfCollision=False)])
        cases.append(dict(a=a, b=b, name=row[2]["name"], case=str(damping)))
        beams.append(row)
    part = dict(information={"name": "Strap probe", "authors": "beamng.cad"}, slotType="main",
                refNodes=[["ref:", "back:", "left:", "up:"], ["datum", "axisY", "axisX", "axisZ"]],
                nodes=nodes, beams=beams)
    return {MODEL: part}, cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument("game", type=Path)
    parser.add_argument("--no-ui", action="store_true")
    args = parser.parse_args()
    run = Path(os.environ["BEAMNG_CAD_RUN_ROOT"]).resolve()
    out = run / "evidence"
    out.mkdir()
    pipeline = args.bundle.resolve() / "FramePipeline"
    sys.path[:0] = [str(pipeline), str(HERE.parents[1] / "dependencies/cad-calibration/Test Harness")]
    from frame_harness.models import HarnessProject
    from frame_harness.session import DriveSession
    from frame_harness.build import write_json
    import limit_straps

    if Path(limit_straps.__file__).resolve() != pipeline / "limit_straps.py":
        raise RuntimeError("Unexpected strap compiler")
    source = args.native / PROJECT_FILE
    saved = json.loads(source.read_text(encoding="utf-8-sig"))
    receipt = json.loads((args.native / "vehicle-configuration-result.json").read_text(encoding="utf-8-sig"))
    if saved["LimitStraps"][0]["Id"] != receipt["edited"]["StrapId"]:
        raise ValueError("Expected the edited fixture strap")
    part, cases = fixture(saved, limit_straps.compile_rows)
    project = HarnessProject(game=args.game.resolve(), userpath=run / "profile", runs=run / "results")
    with DriveSession(project, "vehicle", no_ui=args.no_ui) as session:
        mod = session.root / "mods/unpacked/vehicle_harness"
        folder = mod / "vehicles" / MODEL
        folder.mkdir(parents=True)
        jbeam = folder / (MODEL + ".jbeam")
        write_json(jbeam, part)
        write_json(folder / "base.pc", {"format": 2, "parts": {MODEL: MODEL}})
        write_json(folder / "info.json", {"Name": "Strap probe", "Type": "Prop"})
        shutil.copytree(folder, out / "fixture")
        recorder = HERE / "measure.lua"
        shutil.copy2(recorder, mod / "lua/vehicle/extensions/vehicleharness/recorder.lua")
        # The probe has no render meshes or screenshot requests.
        (mod / "lua/ge/extensions/visuals.lua").write_text(
            "local function noop() end; return {new=function() return "
            "{dispose=noop,draw=noop,camera=noop,update=noop} end}")
        identity = "strap-" + uuid.uuid4().hex
        scratch = session.control / "results" / identity
        scratch.mkdir(parents=True)
        (scratch / "marker.txt").write_text(identity)
        inputs = [args.bundle / "beamng.cad.dll", pipeline / "limit_straps.py", source, jbeam, recorder]
        write_json(out / "hashes.json", {p.name: digest(p) for p in inputs})
        job = dict(id=identity, model=MODEL, config="base.pc", duration=11, gravity=0, spawn_z=1,
                   cases=cases, scenario="axial", changed_files=[], manifest={},
                   output="/settings/vehicle_harness/results/" + identity)
        try:
            session.execute(job, out, scratch, capture=False)
        finally:
            session.close_process()
            session.archive_logs(out)
            write_json(out / "job.json", job)
            if scratch.is_dir():
                session.archive_recording(scratch, out, archive_root=run)
    results = score(out)
    write_json(out / "score.json", results)
    if not all(case["passed"] for case in results.values()):
        raise SystemExit("Strap response failed. See evidence/score.json")
    if "A crash has happened" in (out / "beamng.log").read_text(errors="replace"):
        raise SystemExit("Response passed but Drive reported a crash. Inspect evidence/beamng.log")
    print("PASS both limit strap responses")


if __name__ == "__main__":
    main()
