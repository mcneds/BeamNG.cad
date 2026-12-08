"""Verify and record one exact API revision using an isolated BeamNG.drive profile."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from build_static_frame import completed_build
from calibration_worker import HARNESS  # Register the shipped recording harness.
from frame_harness.vehicle_protocols import matches_variant


def inspect_revision(revision_dir, expected_revision):
    revision_dir = Path(revision_dir).resolve()
    build, archive = completed_build(revision_dir / "static_frame_build.json")
    manifest = revision_dir / "manifest.json"
    manifest_bytes = manifest.read_bytes()
    from hashlib import sha256
    if sha256(manifest_bytes).hexdigest() != build["component_manifest_sha256"]:
        raise ValueError("Component manifest changed during package selection")
    package_manifest = json.loads(manifest_bytes)
    requested = package_manifest.get("api_variant")
    if not requested or requested["revision"] != expected_revision:
        raise ValueError("Selected package does not match the requested API revision")
    if package_manifest.get("physics_snapshot_version", 1) == 1:
        # Older package editors could retain a parent marker. Only the original
        # offline build published a capture receipt tying it to this exact ZIP.
        receipt = revision_dir / "capture-build.json"
        if not receipt.is_file():
            raise ValueError("This legacy package lacks its original capture-build.json. Rebuild before recording.")
        pin = json.loads(receipt.read_bytes())
        if pin["revision"] != expected_revision or pin["zipSha256"] != build["zip_sha256"]:
            raise ValueError("Legacy capture build receipt does not identify this package")
    return build, archive, manifest_bytes, requested


@contextmanager
def frozen_manifest(output, archive, build, manifest_bytes):
    # Stage only the exact inventory in the verified ZIP. An adjacent working
    # vehicle directory can contain unlisted files from local troubleshooting.
    with tempfile.TemporaryDirectory(dir=output) as temp, zipfile.ZipFile(archive) as package:
        stage = Path(temp)
        for name in build["component_files"]:
            target = (stage / name).resolve()
            if not target.is_relative_to(stage) or target == stage:
                raise ValueError("Invalid vehicle asset path: " + name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(name) as source, target.open("xb") as destination:
                shutil.copyfileobj(source, destination)
        staged_manifest = stage / "manifest.json"
        staged_manifest.write_bytes(manifest_bytes)
        yield staged_manifest


def recorded_runtime(folder):
    session = json.loads((folder / "session.json").read_bytes())
    return dict(executable=Path(session["argv"][0].replace("\\", "/")).name,
                mode="no_ui" if "-noui" in session["argv"] else "rendered", sessionId=session["session_id"])


def numerical_acceptance(checks, limits, completed):
    """A recording and strict Boolean named checks establish a numerical verdict."""
    if not isinstance(checks, dict):
        raise ValueError("Named scenario checks must be an object")
    named = {key: checks.get(key) for key in limits}
    if any(value is not None and type(value) is not bool for value in named.values()):
        raise ValueError("Named scenario checks must be boolean")
    if completed is not True or not named or None in named.values():
        status = "unscored"
    else:
        status = "passed" if all(named.values()) else "failed"
    return dict(scope="named protocol score limits", status=status, checks=named)


def record(revision_dir, expected_revision, scenario, game, profile, output, *, cancel=None, startup_timeout=None,
           no_ui=False, attempt_id=None):
    from frame_harness.models import HarnessProject
    from frame_harness.vehicle import run_vehicle

    build, archive, manifest_bytes, requested = inspect_revision(revision_dir, expected_revision)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = HarnessProject(game=Path(game), userpath=Path(profile), runs=output, source=revision_dir)
    if startup_timeout is not None:
        project = replace(project, startup_timeout=startup_timeout)
    with frozen_manifest(output, archive, build, manifest_bytes) as staged_manifest:
        result = run_vehicle(staged_manifest, scenario, project=project, evidence_root=output, cancel=cancel,
                             no_ui=no_ui, attempt_id=attempt_id)
    folder = Path(result["directory"])
    observed = result.get("api_observed") or {}
    matched = matches_variant(observed, requested, (result.get("api_spawn") or {}).get("vehicleId"))
    telemetry = folder / "vehicle.csv"
    completed = matched and result.get("recording_status") == "completed" and telemetry.is_file()
    receipt = dict(version=1, scenario=scenario, snapshot=requested["snapshot"], requestedRevision=expected_revision,
                   zipSha256=build["zip_sha256"], spawned=result.get("api_spawn", {}), observed=observed, recordingCompleted=completed,
                   scenarioStatus=result["status"], qualificationStatus=result.get("qualification_status", "not_qualified"))
    receipt["recordingStatus"] = result.get("recording_status")
    receipt["checks"] = result.get("checks", {})
    receipt["metrics"] = result.get("metrics", {})
    from frame_harness.vehicle_protocols import SCENARIO_LIMITS
    receipt["numericalAcceptance"] = numerical_acceptance(receipt["checks"], SCENARIO_LIMITS.get(scenario, {}), completed)
    if (receipt["scenarioStatus"] == "passed" and SCENARIO_LIMITS.get(scenario)
            and receipt["numericalAcceptance"]["status"] != "passed"):
        raise ValueError("Passing recording lacks passing named protocol checks")
    if no_ui:
        receipt["visualEvidence"] = "Screenshot capture was not requested in no-UI mode"
    launch = folder / "session.json"
    if launch.is_file():
        receipt["runtime"] = recorded_runtime(folder)
    if result.get("reason"):
        receipt["reason"] = result["reason"]
    if completed:
        from capture_manifest import digest
        if digest(telemetry) != result.get("telemetry_sha256"):
            raise ValueError("Recording differs from the trace scored by the harness")
        receipt.update(telemetry=telemetry.relative_to(output).as_posix(), telemetrySha256=result["telemetry_sha256"],
                       timeBase="Elapsed simulation seconds from vehicle updateGFX(dt) since recording start; requested sample interval 0.02 s",
                       coordinates="Forward and left are fixed at spawn. Up is BeamNG world +Z. Positive wheel travel is upward relative to the chassis mount.",
                       units={"t":"s","speed":"m/s","forward_speed":"m/s","forward_distance":"m","lateral_distance":"m",
                              "distance":"m","up_z":"1","relative_node_speed":"m/s","broken":"count","rpm":"rev/min",
                              "cvt_ratio":"1","throttle":"1","brake":"1",
                              **{"av_"+corner:"rad/s" for corner in ("FL","FR","RL","RR")},
                              **{"travel_"+corner:"m" for corner in ("FL","FR","RL","RR")}})
    staged = output / "run-receipt.tmp"
    staged.write_text(json.dumps(receipt, indent=2, allow_nan=False), encoding="utf-8")
    staged.replace(output / "run-receipt.json")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision_dir", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = record(args.revision_dir, args.revision, args.scenario, args.game, args.profile, args.output)
    print(json.dumps(receipt))
    raise SystemExit(0 if receipt["recordingCompleted"] else 1)
