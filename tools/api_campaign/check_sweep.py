"""Audit three API builds and their recordings against one pinned capture."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"))
from build_static_frame import completed_build
from capture_manifest import digest, verify


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_run(package_dir, run_dir, snapshot, frame_hash):
    job = read(package_dir / "capture-build.json")
    package, archive = completed_build(package_dir / "static_frame_build.json")
    manifest = read(package_dir / "manifest.json")
    selected = manifest["api_variant"]
    for key in ("snapshot", "revision", "deviceId", "runtimeDevice", "requestedRatio", "effectiveRatio"):
        require(job[key] == selected[key], "Build and package disagree on " + key)
    require(job["snapshot"] == snapshot and job["zipSha256"] == package["zip_sha256"], "Build pin differs")
    require(manifest["provenance_files"]["provenance/frame-receipt.json"] == frame_hash, "Calibrated frame differs")
    model = manifest["model"]
    with zipfile.ZipFile(archive) as source:
        part = json.loads(source.read(f"vehicles/{model}/{model}.jbeam"))[model]
    native = job["runtimeDevice"]
    shafts = [row for row in part["powertrain"][1:] if row[:2] == ["shaft", native]]
    require(len(shafts) == 1, "Missing or ambiguous compiled reduction")
    row = shafts[0]
    options = row[4] if len(row) > 4 and isinstance(row[4], dict) else {}
    compiled = part.get(native, {}).get("gearRatio", options.get("gearRatio", 1))
    require(compiled == job["effectiveRatio"], "Compiled ratio differs")
    evidence = read(run_dir / "run-receipt.json")
    require(evidence["recordingCompleted"] and evidence["requestedRevision"] == job["revision"] and
            evidence["snapshot"] == snapshot and evidence["zipSha256"] == job["zipSha256"], "Recording pin differs")
    observed, spawned = evidence["observed"], evidence["spawned"]
    require(all(observed[k] == selected[k] for k in ("revision", "deviceId", "runtimeDevice", "effectiveRatio"))
            and observed["vehicleId"] == spawned["vehicleId"] and spawned["model"] == model, "Spawn identity differs")
    telemetry = (run_dir / evidence["telemetry"]).resolve()
    require(telemetry.is_relative_to(run_dir.resolve()) and digest(telemetry) == evidence["telemetrySha256"], "Telemetry changed")
    completion = read(telemetry.parent / "completion.json")
    require(completion["status"] == "completed" and completion["api_observed"] == observed and
            all(spawned[k] == completion[k] for k in ("job_id", "session_id")), "Recorder completion differs")
    with telemetry.open(newline="") as stream:
        table = csv.DictReader(stream)
        require(set(table.fieldnames) == evidence["units"].keys() and evidence["timeBase"] and evidence["coordinates"],
                "Missing channel units, coordinates or clock")
        times = [float(item["t"]) for item in table]
    require(len(times) == completion["samples"] and len(times) >= 10 and all(map(math.isfinite, times)) and
            all(t2 > t1 for t1, t2 in zip(times, times[1:])), "Invalid sample count or time base")
    return dict(model=model, revision=job["revision"], deviceId=job["deviceId"], requestedRatio=job["requestedRatio"],
                runtimeDevice=native, compiledRatio=compiled, observedRatio=observed["effectiveRatio"], scenario=evidence["scenario"],
                job=spawned["job_id"], session=spawned["session_id"], vehicleId=spawned["vehicleId"], samples=len(times),
                lastSampleSeconds=times[-1], zipSha256=job["zipSha256"], telemetrySha256=evidence["telemetrySha256"],
                packageRun=package_dir.parent.name, recordingRun=run_dir.parent.name, scenarioStatus=evidence["scenarioStatus"],
                qualificationStatus=evidence["qualificationStatus"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--pair", nargs=2, action="append", type=Path, required=True, metavar=("PACKAGE", "RECORDING"))
    args = parser.parse_args()
    require(len(args.pair) == 3, "Supply the three package/recording pairs")
    verify(args.capture, args.snapshot)
    frame_hash = digest(args.capture.parent / "frame/receipt.json")
    rows = [check_run(package, run, args.snapshot, frame_hash) for package, run in args.pair]
    for key in ("model", "scenario", "deviceId"):
        require(len({row[key] for row in rows}) == 1, "Inconsistent " + key)
    for key in ("revision", "requestedRatio", "observedRatio", "job"):
        require(len({row[key] for row in rows}) == 3, "Repeated " + key)
    print(json.dumps(dict(snapshot=args.snapshot, frameReceiptSha256=frame_hash, recordings=rows), indent=2))


if __name__ == "__main__":
    main()
