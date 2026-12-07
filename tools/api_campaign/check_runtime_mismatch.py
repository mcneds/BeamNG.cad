import argparse
import json
from pathlib import Path
import sys

PIPELINE = Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"
sys.path.insert(0, str(PIPELINE))
from build_static_frame import completed_build
from calibration_worker import HARNESS
from frame_harness.models import HarnessProject
from frame_harness.vehicle import run_vehicle


def check(staged, requested, game, profile, output, scenario):
    """Ask the spawned instance of A to attest to B and retain both identities."""
    identities = []
    for package in (staged, requested):
        completed_build(package / "static_frame_build.json")
        manifest = json.loads((package / "manifest.json").read_bytes())
        identities.append((manifest["model"], manifest["api_variant"]))
    (model, actual), (expected_model, expected) = identities
    if model != expected_model or actual["revision"] == expected["revision"]:
        raise ValueError("Select two distinct verified revisions of one vehicle model")
    output.mkdir(parents=True, exist_ok=False)
    project = HarnessProject(game=game, userpath=profile, runs=output, source=staged)
    result = run_vehicle(staged / "manifest.json", scenario, project=project, evidence_root=output,
                         expected_api_variant=expected)
    observed = result.get("api_observed") or {}
    spawned = result.get("api_spawn") or {}
    completion = json.loads((Path(result["directory"]) / "completion.json").read_bytes())
    rejected = (result.get("recording_status") == "rejected"
                and completion.get("status") == "failed"
                and completion.get("reason") == "Loaded vehicle revision or effective ratio differs from request"
                and spawned.get("job_id") and spawned["job_id"] == completion.get("job_id")
                and spawned.get("session_id") and spawned["session_id"] == completion.get("session_id")
                and spawned.get("model") == model
                and type(observed.get("vehicleId")) is int and observed["vehicleId"] == spawned.get("vehicleId")
                and all(observed.get(k) == actual[k] for k in ("revision", "deviceId", "runtimeDevice", "effectiveRatio")))
    evidence = dict(scenario=scenario, stagedRevision=actual["revision"], requestedRevision=expected["revision"],
                    spawned=spawned, observed=observed, rejected=rejected, resultDirectory=result["directory"])
    (output / "mismatch.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence))
    return rejected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=check.__doc__)
    for name in ("staged", "requested", "game", "profile", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--scenario", default="acceleration")
    raise SystemExit(0 if check(**vars(parser.parse_args())) else 1)
