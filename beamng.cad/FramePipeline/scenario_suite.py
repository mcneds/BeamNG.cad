"""Run the established three-repeat Drive vehicle acceptance suite on a pinned package."""
import argparse
import json
import os
from pathlib import Path
import uuid

from build_static_frame import digest
from runtime_record import frozen_manifest, numerical_acceptance
from verification_receipts import pinned_package, publish_check_index, spawn_profile


def attempt(result, directory, manifest):
    from frame_harness.component_tests import matches_spawn
    from frame_harness.vehicle_protocols import SCENARIO_LIMITS
    run = Path(result["directory"]).resolve()
    if run.parent != directory or not run.is_dir():
        raise ValueError("invalid_evidence: attempt is outside its assigned suite directory")
    def read(name):
        file = run / name
        return json.loads(file.read_bytes()) if file.is_file() else {}
    job = read("job.json")
    spawn = read("spawn.json")
    completion = read("completion.json")
    limits = SCENARIO_LIMITS.get(result["scenario"], {})
    checks = result.get("checks", {})
    recording = result.get("recording_status", "incomplete")
    if recording == "completed":
        if (job.get("scenario") != result["scenario"] or not (run / "vehicle.csv").is_file()
                or not job.get("id") or not job.get("session_id")
                or not matches_spawn(manifest, completion, spawn, job["id"], job["session_id"])):
            raise ValueError("wrong_instance: recorded attempt does not match the requested fixture, scenario and vehicle")
        if (not isinstance(checks, dict) or any(type(value) is not bool for value in checks.values())
                or json.dumps(read("result.json"), sort_keys=True) != json.dumps(result, sort_keys=True)
                or digest(run / "vehicle.csv") != result.get("telemetry_sha256")):
            raise ValueError("invalid_evidence: attempt differs from the original scored recording")
        if (result.get("status") not in ("passed", "failed") or not checks
                or (result["status"] == "passed") != all(checks.values())):
            raise ValueError("invalid_evidence: scenario verdict differs from its checks")
        if result["status"] == "passed" and any(key not in checks for key in limits):
            raise ValueError("invalid_evidence: passing scenario omitted named protocol checks")
    score = numerical_acceptance(checks, limits, recording == "completed")["status"]
    files = ("vehicle.csv", "spawn.json", "completion.json", "result.json", "session.json", "job.json",
             "final.png", "motion.csv", "compiled.json")
    return dict(scenario=result["scenario"], jobId=job.get("id"), sessionId=job.get("session_id"),
                spawned=spawn, observed=completion.get("api_observed"), vehicleId=completion.get("vehicleId"),
                directory=run.relative_to(directory).as_posix(), files={n:digest(run/n) for n in files if (run/n).is_file()},
                recordingStatus=recording, numericalAcceptance=score, limits=limits, scenarioVerdict=result["status"],
                reason=result.get("reason"), metrics=result.get("metrics", {}), checks=checks, assessment=result.get("assessment"))


def validate_attempts(result, rows, schedule):
    ids = [row["jobId"] for row in rows if row["recordingStatus"] == "completed"]
    if ([row["scenario"] for row in rows] != schedule[:len(rows)]
            or len({row["directory"] for row in rows}) != len(rows) or len(set(ids)) != len(ids)
            or any(row["scenarioVerdict"] != "passed" for row in rows[:-1])):
        raise ValueError("invalid_evidence: suite schedule or independent attempt receipts did not match")
    if result["status"] == "passed" and (len(rows) != len(schedule) or result.get("verifier_unchanged") is not True
            or any(row["recordingStatus"] != "completed" or row["scenarioVerdict"] != "passed" for row in rows)):
        raise ValueError("invalid_evidence: passing the suite requires the full set of verified recordings")


def check(path, archive_sha, manifest_sha, game, store, *, save_report=False):
    from calibration_worker import HARNESS
    from frame_harness.build import write_json
    from frame_harness.models import HarnessProject
    from frame_harness.vehicle import run_acceptance, SCENARIOS
    from frame_harness.vehicle_protocols import SCENARIO_LIMITS
    if not archive_sha or not manifest_sha:
        raise ValueError("missing_pin: supply the archive and manifest hashes from the completed build")
    build, archive, raw, _ = pinned_package(path, archive_sha, manifest_sha)
    manifest = json.loads(raw)
    if "vehicle" not in manifest.get("capabilities", []):
        raise ValueError("component_package: use package.checkAttachments with the matching saved project")
    store = Path(store).resolve()
    job = uuid.uuid4().hex
    run = store / job
    run.mkdir(parents=True)
    disposal = []
    try:
        with frozen_manifest(run, archive, build, raw) as staged, spawn_profile(store, disposal) as profile:
            project = HarnessProject(game=Path(game), userpath=profile, runs=run, startup_timeout=300.0)
            result = run_acceptance(staged, project=project, evidence_root=run, save_report=save_report)
    except BaseException:
        if not any(run.iterdir()):
            run.rmdir()
        raise
    rows = [attempt(item, run, manifest) for item in result["runs"]]
    validate_attempts(result, rows, list(SCENARIOS) * 3)
    cancelled = result["recording_status"] == "cancelled" or any(row["recordingStatus"] == "cancelled" for row in rows)
    status = "cancelled" if cancelled else result["status"]
    score = "unscored"
    if result.get("verifier_unchanged"):
        scored = [row["numericalAcceptance"] for row in rows if row["scenario"] in SCENARIO_LIMITS]
        if "failed" in scored:
            score = "failed"
        elif len(scored) == 3 * len(SCENARIO_LIMITS) and all(value == "passed" for value in scored):
            score = "passed"
    detail = run / "acceptance.json"
    if not detail.exists():
        write_json(detail, result)
    receipt = dict(version=1, operation="package.checkScenarios", protocol="vehicle.acceptance/v1",
                   jobId=job, runtime="BeamNG.drive", mode="rendered", model=manifest["model"],
                   requestedRevision=(manifest.get("api_variant") or {}).get("revision"),
                   zipSha256=archive_sha, manifestSha256=manifest_sha, repeats=3, scenarios=list(SCENARIOS),
                   requiredRuns=result["required_runs"], attemptedRuns=len(rows), suiteVerdict=status,
                   recordingStatus="cancelled" if cancelled else result["recording_status"],
                   numericalAcceptance=score, numericalScope="Named vehicle protocol limits",
                   physicalQualification="not_qualified", attempts=rows, protocolReceiptSha256=digest(detail),
                   profileDisposalErrors=disposal)
    output = run / "scenario-suite.json"
    write_json(output, receipt)
    if not cancelled:
        publish_check_index(store, output, archive_sha, manifest_sha, status, prefix="latest-scenarios-")
    return receipt, output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    for pin in ("archive-sha256", "manifest-sha256"):
        parser.add_argument("--"+pin, required=True)
    for key in ("game", "store"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--cancel-file", type=Path)
    parser.add_argument("--save-report", action="store_true")
    args = parser.parse_args()
    if args.cancel_file:
        os.environ["BEAMNG_CAD_CANCEL"] = str(args.cancel_file.resolve())
    try:
        receipt, file = check(args.manifest, args.archive_sha256, args.manifest_sha256, args.game, args.store,
                              save_report=args.save_report)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"RuntimeError: {error}\n")
    print(json.dumps(dict(receipt=str(file), suite=receipt["suiteVerdict"], recording=receipt["recordingStatus"],
                          score=receipt["numericalAcceptance"], physicalQualification=receipt["physicalQualification"])), flush=True)
    if receipt["suiteVerdict"] != "passed" or receipt["profileDisposalErrors"]:
        reason = "; ".join(receipt["profileDisposalErrors"]) or next(
            (row["reason"] for row in reversed(receipt["attempts"]) if row["reason"]), receipt["suiteVerdict"])
        parser.exit(1, f"RuntimeError: {reason}. Evidence: {file}\n")
