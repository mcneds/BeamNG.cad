"""Replay a native suite from its evidence directory without changing the saved recordings."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"))
from build_static_frame import completed_build, digest
from calibration_worker import HARNESS
from frame_harness import vehicle
from scenario_suite import attempt


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inspect(path, manifest_path):
    receipt = json.loads(path.read_bytes())
    manifest = json.loads(manifest_path.read_bytes())
    build, _ = completed_build(manifest_path.parent / "static_frame_build.json")
    require(receipt["manifestSha256"] == digest(manifest_path) and receipt["zipSha256"] == build["zip_sha256"],
            "Receipt belongs to another package")
    detail_path = path.parent / "acceptance.json"
    require(receipt["protocolReceiptSha256"] == digest(detail_path), "Changed protocol receipt")
    detail = json.loads(detail_path.read_bytes())
    require(detail["verifier_unchanged"], "Verifier changed during the suite")
    # Replay with the implementation recorded by this run.
    source = Path(vehicle.__file__).parent
    for name, sha in detail["verifier_sha256"].items():
        require(digest(source / name) == sha, "Different verifier source: " + name)
    require(not receipt["profileDisposalErrors"] and len(detail["runs"]) == len(receipt["attempts"]), "Incomplete archive")
    for row, original in zip(receipt["attempts"], detail["runs"]):
        folder = (path.parent / row["directory"]).resolve()
        require(folder.parent == path.parent.resolve(), "Unowned attempt directory")
        for name, sha in row["files"].items():
            require(Path(name).name == name and digest(folder / name) == sha, "Changed evidence file " + name)
        launch = json.loads((folder/"session.json").read_bytes())
        profile = Path(launch["argv"][launch["argv"].index("-userpath") + 1])
        require(not profile.exists(), "Owned profile survived the run")
        require(launch["session_id"] == row["sessionId"], "Launch session differs")
        checked = attempt(dict(original, directory=str(folder)), path.parent, manifest)
        require(checked == row, "Published attempt disagrees with native evidence")
        with tempfile.TemporaryDirectory() as scratch:
            replay = Path(scratch)
            for item in folder.iterdir():
                if item.suffix in (".json",".csv") or item.name == "final.png":
                    shutil.copyfile(item, replay/item.name)
            completion = json.loads((replay/"completion.json").read_bytes())
            result = vehicle.analyze(replay, manifest, row["scenario"], completion)
            for key, expected in (("metrics",row["metrics"]), ("checks",row["checks"]), ("assessment",row["assessment"]),
                                  ("status",row["scenarioVerdict"]), ("recording_status",row["recordingStatus"])):
                require(result.get(key) == expected, "Replay disagreed at " + key)
    require({p.name for p in path.parent.iterdir() if p.is_dir()} == {r["directory"] for r in receipt["attempts"]},
            "Unexpected temporary package staging in evidence store")
    return dict(receipt, rawSha256=digest(path), profileDisposed=True, replayMatched=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(inspect(args.receipt.resolve(), args.manifest), indent=2, allow_nan=False),
                           encoding="utf-8")
