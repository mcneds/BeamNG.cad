"""Build a synthetic neutral vehicle with only the public recipe and the short assignment example."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys

from check_neutral import benchmark, FIXTURE, ROOT
from check_properties import measured_sidecar
from check_intake import engineering
from neutral import load_project
from neutral_properties import attach
from prepare_frame import COORDINATE_CONVENTION


# Reviewed Windows fixture only. Includes all nodes, links, support/load selections and cut.
FIXTURE_REVIEW = "59c4dcb922f1a0d5c0b123aaadb63c88141c1f512426db3e719ab3a6770d2953"


def settings(recipe, snapshot):
    options = engineering(recipe)
    profile = dict(Name="Analytic Roadster V1", Brand="Synthetic", Author="BeamNG.cad benchmark contributors",
                   Description=benchmark.PROVENANCE, Configuration=benchmark.CONFIGURATION, PreviewImage="")
    info = dict(modelId="mochi", mainPartName="mochi", generatedPartName="mochi", generatedJBeam="mochi.jbeam",
                defaultConfig="base", name=profile["Name"], brand=profile["Brand"], author=profile["Author"],
                country="Other", description=benchmark.PROVENANCE, bodyStyle="Frame", type="Car",
                years=dict(min=2026, max=2026), defaultPaintName1="Steel",
                paints={"Steel": dict(baseColor=[.35, .55, .65, 1.])})
    hull = dict(Width=3, Height=2, Length=3, Offset=.01, Weld=.08, ProxyDivisor=7., ProxyOffsetRatio=100.,
                Symmetry=True, SymmetryBisectFlip=False, SymmetryMergeDistance=.0001,
                Orientation="X-ZY", CoordinateConvention=COORDINATE_CONVENTION)
    options.update(namespace=benchmark.IDENTITY["namespace"], project_snapshot=snapshot,
                   profile=profile, vehicle_info=info, hull=hull)
    return options


def example(assigned, output):
    recipe = benchmark.read(FIXTURE / "recipe.json")
    benchmark.verify_recipe(recipe)
    pin = benchmark.digest(assigned)
    project = load_project(assigned, pin)
    modes = Counter(row["mode"] for row in project["selections"])
    if len(project["locations"].splitlines()) != 47 or modes != dict(point=46, mirror=20, reuse=4):
        raise ValueError("Use the 46-row Roadster assignment result")
    measurements = measured_sidecar(recipe, project, pin)
    for body in measurements["bodies"]:
        body["material"] = benchmark.MATERIAL
    output.mkdir()
    measured = output / "measured.json"
    benchmark.write(output / "measurements.json", measurements)
    snapshot = attach(assigned, pin, output / "measurements.json", measured)["snapshot"]
    benchmark.write(output / "engineering.json", settings(recipe, snapshot))
    return pin, measured, snapshot


def run(assigned, output, blender, cgal):
    pin, measured, snapshot = example(assigned, output)
    cli = [sys.executable, "-B", ROOT / "beamng.cad/Standalone/neutral_generation.py"]
    args = ["--snapshot", snapshot, "--cgal", cgal]
    prepared = output / "staged"
    subprocess.run(cli + ["prepare", measured, prepared, "--settings", output / "engineering.json",
                          "--blender", blender, *args], check=True)
    if benchmark.digest(prepared / "generation/review.json") != FIXTURE_REVIEW:
        raise ValueError("Frame graph or fixtures changed. Stop for a new review")
    subprocess.run(cli + ["generate", measured, output / "result", "--prepared", prepared,
                          "--preparation", benchmark.digest(prepared / "preparation.json"),
                          "--approve-review", FIXTURE_REVIEW, *args], check=True)
    if benchmark.digest(assigned) != pin:
        raise ValueError("Assigned project changed during generation")
    receipt = benchmark.read(output / "result/result.json")
    fit = receipt["calibration"]
    if (not fit["offline_accepted"] or fit["highest_linear_mode_hz"] > fit["frequency_limit_hz"]
            or receipt["recording"] != "not_run" or receipt["qualification"] != "diagnostic"):
        raise ValueError("Check offline calibration and runtime status")
    summary = benchmark.packaged_summary(output / "result/vehicle")
    benchmark.write(output / "package.json", summary)
    print("Generated", summary["physics_sha256"], summary["explicit_beams"], "beams")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assigned", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--blender", required=True)
    parser.add_argument("--cgal", required=True)
    args = parser.parse_args()
    run(args.assigned.resolve(), args.output.resolve(), args.blender, args.cgal)
