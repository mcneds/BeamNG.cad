"""Plan and run the harness's spring instrument, flex and torsion screening protocols."""
import argparse
from contextlib import redirect_stdout
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

from calibration_worker import HARNESS
from capture_manifest import digest
from frame_harness.build import spring_fixture, write_json
from frame_harness.generation import inputs, load_artifact, scenario
from frame_harness.models import HarnessProject, ParameterSet, TestScenario
from frame_harness.runner import run_test, saved_recording_failure
from frame_harness.session import DriveSession
from frame_harness.verification import screen_result
from harness_jobs import canonical, protocol_digest


def plan(names, project, calibration, report):
    if not names or set(names)-{"spring","flex","torsion"}:
        raise ValueError("Select spring, flex or torsion")
    receipt={"version":1,"implementation":protocol_digest(),"fixtureImplementation":digest(Path(__file__)), "protocols":{}}
    config={}
    if set(names)-{"spring"}:
        if not calibration or not report:
            raise ValueError("Flex and torsion require the calibration and its offline report")
        spec, vehicle=load_artifact(project,calibration)
        if not spec.get("offline_accepted") or not json.loads(report.read_bytes()).get("offline_accepted"):
            raise ValueError("Select a calibration that passed offline acceptance")
        config=spec["reference_config"]
        generation=inputs(project)
        files=set(generation["sources"])|set(generation["assets"])
        if (project.source/"generation.json").is_file(): files.add("generation.json")
        for name in files:
            if Path(name).is_absolute() or ".." in Path(name).parts or not (project.source/name).resolve().is_relative_to(project.source.resolve()):
                raise ValueError("Invalid fixture source path: " + name)
        receipt.update(calibrationSha256=digest(calibration),reportSha256=digest(report),
                       calibratedVehicle=vehicle.name,calibratedSha256=digest(vehicle),
                       sourceHashes={k:digest(project.source/k) for k in sorted(files)})
    for name in names:
        test=TestScenario.named("spring") if name=="spring" else scenario(config,name)
        entry={"id":"frame."+name+"/v1","schedule":asdict(test),"units":{"time":"s","force":"N","displacement":"m",
               "apparent_stiffness_n_m":"N/m","measured_mass_kg":"kg"}}
        if name == "torsion":
            entry["units"].update(torsional_stiffness_nm_rad="N m/rad", torsional_moment_nm="N m")
        if name=="spring":
            entry["fixtureSha256"]=hashlib.sha256(canonical(spring_fixture(ParameterSet())).encode()).hexdigest()
        receipt["protocols"][name]=entry
    return receipt


def run(pin, project, calibration, report, output):
    if pin!=plan(list(pin["protocols"]),project,calibration,report):
        raise ValueError("Fixture or implementation changed after planning")
    output.mkdir(parents=True,exist_ok=False)
    receipts=[]
    reference={}
    with tempfile.TemporaryDirectory(dir=output) as temp:
        frozen=Path(temp)
        for name,expected in pin.get("sourceHashes",{}).items():
            (frozen/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(project.source/name,frozen/name)
            if digest(frozen/name)!=expected: raise ValueError("Fixture input changed: "+name)
        owned=replace(project,source=frozen,runs=output/"recordings")
        frozen_calibration=None
        if "calibrationSha256" in pin:
            selected=frozen/"candidate";selected.mkdir()
            frozen_calibration=selected/"calibration.json"
            for src,dst,sha in ((calibration,frozen_calibration,pin["calibrationSha256"]),
                                (report,selected/"report.json",pin["reportSha256"]),
                                (calibration.parent/pin["calibratedVehicle"],selected/pin["calibratedVehicle"],pin["calibratedSha256"])):
                shutil.copyfile(src,dst)
                if digest(dst)!=sha: raise ValueError("Calibration changed: "+src.name)
            reference=json.loads((selected/"report.json").read_bytes())
        with DriveSession(owned) as session:
            for name,definition in pin["protocols"].items():
                test=TestScenario(**definition["schedule"])
                params=ParameterSet(calibration=str(frozen_calibration)) if name!="spring" else ParameterSet()
                record=asdict(run_test(owned,test,params,session=session,retries=0,save_report=False))
                folder=Path(record["path"])
                invalid=saved_recording_failure(folder)
                reasons=[invalid] if invalid else screen_result(record,reference)
                receipts.append(dict(protocol=definition["id"],recordingCompleted=invalid is None,
                                     screenPassed=not reasons,reasons=reasons,qualificationStatus="not_qualified",
                                     metrics=record["metrics"],result=str(folder/"result.json"),sha256=digest(folder/"result.json"),
                                     sessionId=session.id))
                write_json(output/"fixture-result.json",dict(version=1,plan=pin,receipts=receipts))
    return output/"fixture-result.json"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    ops=parser.add_subparsers(dest="op",required=True)
    for op in ("fixture.plan","fixture.run"):
        sub=ops.add_parser(op)
        for key in ("source","calibration","report"):
            sub.add_argument("--"+key,type=Path)
        if op=="fixture.plan":
            sub.add_argument("--scenario",action="append",required=True)
        else:
            for key in ("plan","output","profile","game"):
                sub.add_argument("--"+key,type=Path,required=True)
    args=parser.parse_args()
    project=HarnessProject()
    if args.source: project=replace(project,source=args.source.resolve())
    if args.op=="fixture.plan":
        return plan(args.scenario,project,args.calibration,args.report)
    project=replace(project,userpath=args.profile.resolve(),game=args.game.resolve(),startup_timeout=320)
    with redirect_stdout(sys.stderr):
        result=run(json.loads(args.plan.read_text(encoding="utf-8-sig")),project,args.calibration,args.report,args.output.resolve())
    return {"receipt":str(result),"sha256":digest(result)}

if __name__=="__main__":
    print(json.dumps(main()))
