"""Plan and run the harness's spring instrument, flex and torsion screening protocols."""
import argparse
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

from calibration_worker import HARNESS
from capture_manifest import digest
from frame_harness.build import spring_fixture, write_json
from frame_harness.generation import inputs, load_artifact, load_calibration_report, scenario
from frame_harness.models import HarnessProject, ParameterSet, TestScenario
from frame_harness.runner import run_test, saved_recording_failure
from frame_harness.session import DriveSession
from frame_harness.verification import screen_result
from harness_jobs import canonical, protocol_digest


def _reference_for_screens(reference, names):
    """Check the measurements the selected screens consume before starting a recording."""
    def positive(value):
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    try:
        if not positive(reference["mass"]["target_mass_kg"]):
            raise ValueError("Offline report requires a positive finite target mass")
        for name in set(names) - {"spring"}:
            if not positive(reference["responses"][name]["reference"]["compliance_m_n"]):
                raise ValueError("Offline report requires positive finite " + name + " compliance")
    except (KeyError, TypeError) as error:
        raise ValueError("Offline report lacks the selected screen's reference measurements") from error


def plan(names, project, calibration, report):
    if (not isinstance(names, (list, tuple)) or not names or any(not isinstance(name, str) for name in names)
            or set(names)-{"spring","flex","torsion"} or len(set(names)) != len(names)):
        raise ValueError("Select spring, flex or torsion")
    receipt={"version":1,"implementation":protocol_digest(),"fixtureImplementation":digest(Path(__file__)), "protocols":{}}
    config={}
    if set(names)-{"spring"}:
        if not calibration or not report:
            raise ValueError("Flex and torsion require the calibration and its offline report")
        evidence=load_calibration_report(calibration,report,project=project)
        spec,reference=evidence.spec,evidence.report
        if reference["offline_accepted"] is not True:
            raise ValueError("Select a calibration that passed offline acceptance")
        _reference_for_screens(reference, names)
        config=spec["reference_config"]
        generation=inputs(project)
        files=set(generation["sources"])|set(generation["assets"])
        if (project.source/"generation.json").is_file(): files.add("generation.json")
        for name in files:
            if Path(name).is_absolute() or ".." in Path(name).parts or not (project.source/name).resolve().is_relative_to(project.source.resolve()):
                raise ValueError("Invalid fixture source path: " + name)
        source_hashes = {k:digest(project.source/k) for k in sorted(files)}
        if {k:source_hashes[k] for k in generation["sources"]} != spec["source_hashes"]:
            raise ValueError("Fixture source changed during planning")
        evidence.recheck()
        receipt.update(calibrationSha256=evidence.artifact_sha256,reportSha256=evidence.report_sha256,
                       calibratedVehicle=spec["vehicle_file"],calibratedSha256=spec["vehicle_sha256"],
                       sourceHashes=source_hashes)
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


@dataclass(frozen=True, slots=True, init=False)
class VerifiedFixturePlan:
    """Owner-issued inputs; saved plan JSON remains an editable transport record."""
    source: str
    calibration: str | None
    report: str | None
    _json: str

    def __init__(self, names, project, calibration=None, report=None):
        source = str(project.source.resolve())
        calibration = Path(calibration).resolve() if calibration is not None else None
        report = Path(report).resolve() if report is not None else None
        verified = plan(names, replace(project, source=Path(source)), calibration, report)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "calibration", str(calibration) if calibration else None)
        object.__setattr__(self, "report", str(report) if report else None)
        object.__setattr__(self, "_json", canonical(verified))

    def as_dict(self):
        return json.loads(self._json)

    @classmethod
    def from_saved(cls, saved, project, calibration=None, report=None):
        if not isinstance(saved, dict) or not isinstance(saved.get("protocols"), dict):
            raise ValueError("Supply a fixture plan from fixture.plan")
        verified = cls(list(saved["protocols"]), project, calibration, report)
        submitted = canonical(saved)
        # Preserve numeric round trips from external clients while rejecting Boolean substitutes.
        def numbers(raw):
            return json.loads(raw, parse_int=lambda value:("number", Decimal(value)),
                              parse_float=lambda value:("number", Decimal(value)))
        if numbers(submitted) != numbers(verified._json):
            raise ValueError("Fixture or implementation changed after planning")
        object.__setattr__(verified, "_json", submitted)
        return verified


def _checked_record(record, definition, recordings, session_id, pin):
    """A returned measurement must name the requested fixture and its saved runtime attempt."""
    folder = Path(record["path"]).resolve()
    if folder.parent != recordings.resolve() or record.get("scenario") != definition["schedule"]["name"]:
        raise ValueError("Fixture recording belongs to another scenario or output directory")
    result_bytes = (folder / "result.json").read_bytes()
    if canonical(json.loads(result_bytes)) != canonical(record):
        raise ValueError("Fixture measurement differs from its saved result")
    invalid = saved_recording_failure(folder)
    completed = record.get("status") == "completed" and invalid is None
    if completed:
        manifest = json.loads((folder / "build_manifest.json").read_bytes())
        if canonical(manifest.get("scenario")) != canonical(definition["schedule"]):
            raise ValueError("Fixture result was built for another requested scenario")
        if record["scenario"] != "spring":
            if (digest(folder / "calibration.json") != pin["calibrationSha256"]
                    or digest(folder / "build/calibrated.jbeam") != pin["calibratedSha256"]
                    or manifest.get("source_hashes") != pin["sourceHashes"]):
                raise ValueError("Fixture recording belongs to another calibrated input")
        location = json.loads((folder / "telemetry_location.json").read_bytes())["directory"]
        attempt = (folder / location).resolve()
        if attempt.parent != folder or not attempt.name.startswith("attempt-"):
            raise ValueError("Fixture recording has an invalid telemetry location")
        job = json.loads((folder / ("job-" + attempt.name.removeprefix("attempt-") + ".json")).read_bytes())
        completion = json.loads((attempt / "completion.json").read_bytes())
        expected = dict(definition["schedule"])
        test = TestScenario(**expected)
        expected["load_vectors"] = test.resolved_load_vectors()
        if (canonical(job.get("scenario")) != canonical(expected) or job.get("session_id") != session_id
                or completion.get("session_id") != session_id or completion.get("status") != "completed"):
            raise ValueError("Fixture recording belongs to another requested runtime attempt")
    return folder, invalid, completed, hashlib.sha256(result_bytes).hexdigest()


def run(verified, project, output):
    if type(verified) is not VerifiedFixturePlan:
        raise TypeError("Run a VerifiedFixturePlan issued by the fixture planner")
    project = replace(project, source=Path(verified.source))
    calibration = Path(verified.calibration) if verified.calibration else None
    report = Path(verified.report) if verified.report else None
    pin = VerifiedFixturePlan.from_saved(verified.as_dict(), project, calibration, report).as_dict()
    output = Path(output).resolve()
    evidence = load_calibration_report(calibration, report, project=project) if calibration else None
    if evidence is not None and (evidence.artifact_sha256 != pin["calibrationSha256"]
                                 or evidence.report_sha256 != pin["reportSha256"]):
        raise ValueError("Calibration changed after fixture planning")
    # Freeze and recheck all engineering bytes before publishing output or opening a native session.
    with tempfile.TemporaryDirectory(prefix="beamng-fixture-") as temp:
        frozen=Path(temp)
        for name,expected in pin.get("sourceHashes",{}).items():
            (frozen/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(project.source/name,frozen/name)
            if digest(frozen/name)!=expected: raise ValueError("Fixture input changed: "+name)
        owned=replace(project,source=frozen,runs=output/"recordings")
        frozen_calibration=None
        reference={}
        if "calibrationSha256" in pin:
            selected=frozen/"candidate";selected.mkdir()
            frozen_calibration=selected/"calibration.json"
            for src,dst,sha in ((calibration,frozen_calibration,pin["calibrationSha256"]),
                                (report,selected/"report.json",pin["reportSha256"]),
                                (calibration.parent/pin["calibratedVehicle"],selected/pin["calibratedVehicle"],pin["calibratedSha256"])):
                shutil.copyfile(src,dst)
                if digest(dst)!=sha: raise ValueError("Calibration changed: "+src.name)
            reference=evidence.report
            load_artifact(owned, frozen_calibration)
            # The original owner checks the historical study; frozen inputs retain its verified bytes.
            evidence.recheck()
        output.mkdir(parents=True,exist_ok=False)
        receipts=[]
        with DriveSession(owned) as session:
            for name,definition in pin["protocols"].items():
                test=TestScenario(**definition["schedule"])
                params=ParameterSet(calibration=str(frozen_calibration)) if name!="spring" else ParameterSet()
                record=asdict(run_test(owned,test,params,session=session,retries=0,save_report=False))
                folder,invalid,completed,result_hash=_checked_record(record,definition,owned.runs,session.id,pin)
                reasons=[invalid] if invalid else screen_result(record,reference)
                receipts.append(dict(protocol=definition["id"],recordingCompleted=completed,
                                     screenPassed=completed and not reasons,reasons=reasons,qualificationStatus="not_qualified",
                                     metrics=record["metrics"],result=str(folder/"result.json"),sha256=result_hash,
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
        verified=VerifiedFixturePlan.from_saved(json.loads(args.plan.read_text(encoding="utf-8-sig")),project,args.calibration,args.report)
        result=run(verified,project,args.output.resolve())
    return {"receipt":str(result),"sha256":digest(result)}

if __name__=="__main__":
    print(json.dumps(main()))
