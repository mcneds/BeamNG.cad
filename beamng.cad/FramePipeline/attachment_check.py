"""Verify the packaged attachment fixtures against an exact build and saved project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import uuid

from verification_receipts import pinned_package, publish_check_index, spawn_profile
from runtime_record import frozen_manifest
from build_static_frame import digest


def pinned_inputs(path, project_path, zip_sha, manifest_sha, project_sha):
    import components
    from calibration_worker import HARNESS
    from component_worker import geometry_inputs
    if any(not isinstance(pin, str) or len(pin) != 64 or any(ch not in "0123456789abcdef" for ch in pin)
           for pin in (zip_sha, manifest_sha, project_sha)):
        raise ValueError("invalid_pin: supply the lowercase SHA-256 for the archive, manifest and saved project")
    record, archive, raw, _ = pinned_package(path, zip_sha, manifest_sha)
    manifest = json.loads(raw)
    if "mounts" not in manifest.get("capabilities", []) or not isinstance(manifest.get("mounts"), list):
        raise ValueError("missing_attachments: choose a package declaring the mounting protocol")
    project_bytes = Path(project_path).read_bytes()
    if hashlib.sha256(project_bytes).hexdigest() != project_sha:
        raise ValueError("wrong_project: select the saved project matching the requested hash")
    project = json.loads(project_bytes.decode("utf-8-sig"))
    if components.fingerprint(project) != manifest.get("project_fingerprint"):
        raise ValueError("stale_project: build the current project or select the project saved with this package")
    if not manifest.get("physics_sha256") and geometry_inputs(project) != manifest.get("geometry_inputs_sha256"):
        raise ValueError("stale_geometry: package the current CAD geometry before checking its attachments")
    return record, archive, raw


def metric_unit(key):
    if key in ("maximum_relative_speed", "settled_relative_speed"):
        return "m/s"
    if key.endswith("_m") or key.startswith("final_displacement_"):
        return "m"
    if key == "first_recorded_failure_force_n":
        return "N"
    if key == "failure_events":
        return "count"
    if key == "detachable_components":
        return "component IDs"
    return "unspecified"


def score_attempt(item):
    checks = item.get("checks", {})
    if (item.get("recording_status") != "completed" or not isinstance(checks, dict) or not checks
            or any(type(value) is not bool for value in checks.values())):
        return "unscored"
    # A different compiled fixture cannot earn credit for the requested one.
    if any(not passed for key, passed in checks.items() if key.startswith(("compiled_", "controller_"))
           or key.endswith(("_recording_identity", "_generated_wheel_graph"))):
        return "unscored"
    measured = [passed for key, passed in checks.items() if not key.startswith("capture_")]
    if not measured:
        return "unscored"
    return "passed" if all(measured) else "failed"


def check(path, project_path, zip_sha, manifest_sha, project_sha, game, store, repeats=3,
          scenario=None, save_report=False):
    from calibration_worker import HARNESS
    from frame_harness.component_tests import attachment_scenarios, measurement_limits, verify
    if not 1 <= repeats <= 10:
        raise ValueError("Attachment repeats must be between 1 and 10")
    record, archive, raw = pinned_inputs(path, project_path, zip_sha, manifest_sha, project_sha)
    manifest = json.loads(raw)
    scenarios = attachment_scenarios(manifest)
    if scenario and scenario not in scenarios:
        raise ValueError("Attachment scenario unavailable for this package: " + scenario)
    root = Path(store).resolve()
    job = uuid.uuid4().hex
    run = root / job
    run.mkdir(parents=True)
    cleanup = []
    try:
        with frozen_manifest(run, archive, record, raw) as staged:
            with spawn_profile(root, cleanup) as profile:
                result = verify(staged, game, profile, repeats, save_report, evidence_root=run, scenario=scenario)
    except BaseException:
        # Keep interrupted recordings, but discard an empty attempt before intake.
        if not any(run.iterdir()):
            run.rmdir()
        raise
    rows = []
    for item in result["results"]:
        folder = Path(item["directory"])
        completion = json.loads((folder/"completion.json").read_bytes())
        spawn_path = folder/"spawn.json"
        spawn = json.loads(spawn_path.read_bytes()) if spawn_path.is_file() else {}
        evidence = {}
        for file in ("component.csv", "first_mount.png", "release.png", "final.png", "mount_events.json",
                     "session.json", "spawn.json", "compiled.json", "completion.json", "result.json", "compact-evidence.json"):
            if (folder/file).is_file():
                evidence[file] = digest(folder/file)
        rows.append(dict(scenario=item["scenario"], directory=folder.relative_to(run).as_posix(), files=evidence,
                         sessionId=completion.get("session_id"), jobId=completion.get("job_id"),
                         vehicleId=completion.get("vehicleId"), spawned=spawn, observed=completion.get("api_observed"),
                         recordingStatus=item.get("recording_status", "incomplete"), scenarioVerdict=item["status"],
                         numericalAcceptance=score_attempt(item),
                         limits=measurement_limits(item["scenario"]),
                         metricUnits={key: metric_unit(key) for key in item.get("metrics", {})},
                         checks=item.get("checks", {}), metrics=item.get("metrics", {}), reason=item.get("reason")))
    expected_runs = repeats * (1 if scenario else len(scenarios))
    score = "unscored"
    if result["verifier_unchanged"]:
        if any(row["numericalAcceptance"] == "failed" for row in rows):
            score = "failed"
        elif len(rows) == expected_runs and all(row["numericalAcceptance"] == "passed" for row in rows):
            score = "passed"
    receipt = dict(version=1, operation="package.checkAttachments", jobId=job, runtime="BeamNG.drive",
                   zipSha256=zip_sha, manifestSha256=manifest_sha, projectSha256=project_sha,
                   requestedRevision=(manifest.get("api_variant") or {}).get("revision"),
                   protocol="package.attachments/v1", scenarios=[scenario] if scenario else scenarios, repeats=repeats,
                   verifier=result["verifier_sha256"], recordingStatus=result["recording_status"],
                   projectFingerprint=manifest["project_fingerprint"], model=manifest["model"], mountCount=len(manifest["mounts"]),
                   numericalAcceptance=score,
                   scenarioVerdict=result["status"], qualificationScope=result["scope"],
                   protocolQualification=result["qualification_status"], physicalQualification="not_qualified",
                   profileDisposalErrors=cleanup, runs=rows, protocolReceiptSha256=digest(run/"component-verification.json"))
    output = run/"attachment-check.json"
    pending = output.with_suffix(".tmp")
    try:
        pending.write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        pending.replace(output)
    finally:
        pending.unlink(missing_ok=True)
    if scenario is None and repeats >= 3:
        publish_check_index(root, output, zip_sha, manifest_sha, receipt["protocolQualification"], prefix="latest-attachments-")
    return receipt, output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    for name in ("project", "game", "store"):
        parser.add_argument("--"+name, type=Path, required=True)
    for pin in ("archive-sha256", "manifest-sha256", "project-sha256"):
        parser.add_argument("--"+pin, required=True)
    parser.add_argument("--cancel-file", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--scenario")
    parser.add_argument("--save-report", action="store_true")
    args = parser.parse_args()
    if args.cancel_file:
        os.environ["BEAMNG_CAD_CANCEL"] = str(args.cancel_file.resolve())
    try:
        result, output = check(args.manifest, args.project, args.archive_sha256, args.manifest_sha256,
                               args.project_sha256, args.game, args.store, args.repeats, args.scenario, args.save_report)
    except (OSError, ValueError, KeyError) as error:
        kind = "ValueError" if isinstance(error, ValueError) else "RuntimeError"
        parser.exit(1, f"{kind}: {error}\n")
    print(json.dumps(dict(receipt=str(output), recording=result["recordingStatus"],
                          score=result["numericalAcceptance"], physicalQualification=result["physicalQualification"])), flush=True)
    if result["scenarioVerdict"] != "passed" or result["profileDisposalErrors"]:
        reason = "; ".join(result["profileDisposalErrors"]) or next(
            (row["reason"] for row in result["runs"] if row["reason"]), "Inspect the attachment protocol checks")
        parser.exit(1, f"RuntimeError: {reason}. Evidence: {output}\n")
