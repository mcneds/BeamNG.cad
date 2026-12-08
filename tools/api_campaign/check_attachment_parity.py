"""Replay two pinned attachment receipts and compare the engineering decisions."""
import argparse
import json
from pathlib import Path
import sys

PIPELINE = Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"
sys.path.insert(0, str(PIPELINE))
from calibration_worker import HARNESS
from build_static_frame import completed_build, digest
from frame_harness.component_tests import SOURCE_HASHES, analyze


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inspect(path, manifest, manifest_sha):
    receipt = json.loads(path.read_bytes())
    require(receipt["manifestSha256"] == manifest_sha, "Receipt belongs to another manifest")
    require(digest(path.parent / "component-verification.json") == receipt["protocolReceiptSha256"],
            "Component protocol receipt changed")
    require(not receipt["profileDisposalErrors"], "Profile disposal failed")
    require({p.name for p in path.parent.iterdir() if p.is_dir()} == {"tests"}, "Owned package staging remains")
    require(receipt["verifier"] == SOURCE_HASHES, "Use the recorded verifier for replay")
    attempts = []
    for row in receipt["runs"]:
        folder = (path.parent / row["directory"]).resolve()
        require(folder.is_relative_to((path.parent / "tests").resolve()), "Recording outside evidence directory")
        for name, sha in row["files"].items():
            require(Path(name).name == name and digest(folder / name) == sha, "Changed evidence file " + name)
        completion = json.loads((folder / "completion.json").read_bytes())
        spawn = json.loads((folder / "spawn.json").read_bytes())
        launch = json.loads((folder / "session.json").read_bytes())
        profile = Path(launch["argv"][launch["argv"].index("-userpath") + 1])
        require(not profile.exists(), "Owned Drive profile remains")
        require(spawn == row["spawned"] and spawn["model"] == manifest["model"]
                and spawn["vehicleId"] == completion["vehicleId"] == row["vehicleId"]
                and spawn["job_id"] == completion["job_id"] == row["jobId"]
                and spawn["session_id"] == completion["session_id"] == launch["session_id"] == row["sessionId"],
                "Telemetry belongs to a different instance")
        replay = analyze(folder, manifest, row["scenario"], completion)
        require(replay["metrics"] == row["metrics"] and replay["checks"] == row["checks"]
                and replay["status"] == row["scenarioVerdict"], "Offline scorer disagreed on " + row["scenario"])
        attempts.append({k: row[k] for k in ("scenario", "jobId", "sessionId", "vehicleId", "spawned", "recordingStatus",
                                              "numericalAcceptance", "metrics", "metricUnits", "limits", "checks", "files")})
    data = {k: receipt[k] for k in ("version", "operation", "jobId", "runtime", "protocol", "projectSha256", "manifestSha256",
                                     "zipSha256", "model", "mountCount", "repeats", "recordingStatus", "numericalAcceptance",
                                     "physicalQualification", "protocolQualification", "verifier")}
    return dict(data, rawReceiptSha256=digest(path), attempts=attempts, replayMatched=True, profileDisposed=True)


def compare(manifest_path, cli_path, ui_path):
    sha = digest(manifest_path)
    manifest = json.loads(manifest_path.read_bytes())
    cli, ui = (inspect(path, manifest, sha) for path in (cli_path, ui_path))
    build, _ = completed_build(manifest_path.parent / "static_frame_build.json")
    require(cli["zipSha256"] == build["zip_sha256"], "Archive differs from selected package")
    for key in ("projectSha256", "manifestSha256", "zipSha256", "model", "mountCount", "repeats", "verifier"):
        require(cli[key] == ui[key], "Different fixture or scorer at " + key)
    require(len(cli["attempts"]) == len(ui["attempts"]) > 0, "Different repeat count")
    differences = {}
    for left, right in zip(cli["attempts"], ui["attempts"]):
        for key in ("scenario", "checks", "metricUnits", "limits", "recordingStatus", "numericalAcceptance"):
            require(left[key] == right[key], left["scenario"] + " differs at " + key)
        require(left["sessionId"] != right["sessionId"] and left["jobId"] != right["jobId"], "Repeated recording")
        deltas = differences.setdefault(left["scenario"], {})
        require(left["metrics"].keys() == right["metrics"].keys(), "Different measurements")
        for key, value in left["metrics"].items():
            other = right["metrics"][key]
            if type(value) in (float, int) and type(other) in (float, int):
                deltas[key] = max(deltas.get(key, 0), abs(value - other))
            else:
                require(value == other, "Different measured identities or missing values at " + key)
    return {"cli": cli, "solidworks": ui, "maximumAbsoluteDifferences": differences,
            "repeatabilityLimits": "The attachment protocol defines per-run acceptance limits. It declares no pairwise metric tolerance."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("manifest", "cli", "solidworks"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.manifest, args.cli, args.solidworks), indent=2, allow_nan=False))
