"""Replay the approved synthetic job through the actual add-in deployment directory."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from check_neutral import benchmark, ROOT
from compare_vehicle import run as compare
from produce_roadster import FIXTURE_REVIEW
from neutral_generation import verify
from neutral_materials import write


def run(build, addin, output, cgal):
    pipe = addin / "FramePipeline"
    if not (addin / "beamng.cad.dll").is_file():
        raise ValueError("Choose the compiled add-in directory")
    modules = ["calibration_worker.py", "prepare_frame.py", "build_static_frame.py",
               "component_worker.py", "full_vehicle_worker.py"]
    copies = {ROOT / "beamng.cad/FramePipeline" / f: pipe / f for f in modules}
    for name in ("calibration.py", "materials.py"):
        relative = Path("Test Harness/frame_harness") / name
        copies[ROOT / "dependencies/cad-calibration" / relative] = pipe / "calibration" / relative
    seals = {}
    for source, installed in copies.items():
        expected = benchmark.digest(source)
        if benchmark.digest(installed) != expected:
            raise ValueError(f"Rebuild the add-in before testing {source.name}")
        seals[source.name] = expected

    stage = build / "staged"
    result = benchmark.read(build / "result/result.json")
    review = verify(build / "measured.json", result["snapshot"], stage, result["preparation"], FIXTURE_REVIEW)
    if result["review"] != FIXTURE_REVIEW or review["approved"]:
        raise ValueError("Expected the pinned Roadster example")
    output.mkdir()
    write(output / "modules.json", seals)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)

    def worker(script, *args):
        subprocess.run([sys.executable, "-B", pipe / script, *args], check=True, env=env, cwd=output)

    job = output / "generation"
    worker("calibration_worker.py", "prepare", "--source", stage / "prepared", "--output", job)
    if benchmark.digest(job / "review.json") != FIXTURE_REVIEW:
        raise ValueError("Review bundled frame graph and fixtures before proceeding")
    review.update(approved=True, approval_source="Replay of reviewed analytic fixture " + FIXTURE_REVIEW)
    (job / "review.json").write_text(json.dumps(review, allow_nan=False), encoding="utf-8")
    worker("calibration_worker.py", "calibrate", "--job", job, "--save-report")
    package = output / "frame-package"
    worker("calibration_worker.py", "package", "--job", job, "--case", "neutral-reviewed", "--output", package)
    frame = output / "frame"
    worker("build_static_frame.py", "--customize", package / "static_frame_build.json",
           "--profile", stage / "profile.json", "--project", stage / "project.json", "--output", frame)
    project = benchmark.read(stage / "project.json")
    receipt = str(frame / "static_frame_build.json")
    project.update(FrameBuildReceipt=receipt, LastBuildReceipt=receipt)
    path = output / "calibrated.json"
    write(path, project)
    worker("component_worker.py", "vehicle", "--project", path, "--source-project", path,
           "--output", output / "vehicle", "--cgal", cgal)
    verify(build / "measured.json", result["snapshot"], stage, result["preparation"], FIXTURE_REVIEW)
    report = output / "comparison.json"
    if compare(output / "vehicle", build / "result/vehicle", report):
        raise ValueError("Bundled package differs from standalone")
    data = benchmark.read(report)
    if data["candidate_sha256"] != data["control_sha256"]:
        raise ValueError("Bundled physical snapshot differs before normalization")
    print("PASS", len(seals), "bundled sources,", data["candidate"]["entry_count"], "matching files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("build", "addin", "output", "cgal"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.build.resolve(), args.addin.resolve(), args.output.resolve(), args.cgal.resolve())
