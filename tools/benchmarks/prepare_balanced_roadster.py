"""Prepare a separate Roadster study using balanced CAD or symmetric wheel settings.

This is a synthetic input change, never a replacement for the historical
benchmark, a post-build patch or an intervention in the Drive recorder.
"""
import argparse
import copy
import json
import math
import os
from pathlib import Path
import shutil

import vehicle_benchmark as benchmark


def balanced_recipe(source, mounts):
    """Center the analytic assembly using the engine's first moment only."""
    benchmark.verify_recipe(source)
    recipe = copy.deepcopy(source)
    engine, = (item for item in recipe["components"] if item["id"] == "engine")
    box, = engine["primitives"]
    if box["kind"] != "box":
        raise ValueError("Expected the single rectangular analytic engine housing")
    original = benchmark.analytic_expectations(source)["assembly"]
    mass = benchmark.component_moments(engine)[0]
    box["center"][0] -= original["mass_kg"] * original["center_m"][0] / mass
    # The wider envelope keeps the three original mounting points inside.
    width = .32
    box["size"][2] *= box["size"][0] / width
    box["size"][0] = width
    if len(mounts) != 3 or any(len(point) != 3 or any(
            abs(p - c) >= size / 2 for p, c, size in zip(point, box["center"], box["size"]))
            for point in mounts):
        raise ValueError("Revised engine no longer contains the original mounts")
    if not math.isclose(math.prod(box["size"]), box["analytic_volume_m3"], rel_tol=1e-12):
        raise ValueError("Engine volume changed")
    recipe["source"] = "Analytic Roadster V1 isolated engine envelope design study center-light"
    del recipe["recipe_sha256"]
    recipe["recipe_sha256"] = benchmark.value_digest(recipe)
    result = benchmark.analytic_expectations(recipe)["assembly"]
    if abs(result["center_m"][0]) > 1e-12 or not math.isclose(
            original["mass_kg"], result["mass_kg"], rel_tol=1e-12):
        raise ValueError("The revised CAD assembly must be centered at unchanged mass")
    return recipe


def prepare(output, *, wheel_setup=False):
    benchmark.use_pipeline(benchmark.ROOT)
    from vehicle_capture import publish_vehicle
    from vehicle_templates import frame_mount_plan

    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    source = benchmark.unpack_capture(benchmark.FIXTURE / "capture.zip", output / "original")
    benchmark.audit_capture(source, benchmark.ROOT)
    project = benchmark.bound_project(source)
    original = benchmark.read(source.parent / "definition.json")
    recipe = benchmark.read(source.parent / "recipe.json")
    if not wheel_setup:
        recipe = balanced_recipe(recipe, original["fixed_mounts"]["engine"])
    benchmark.write(output / "study.json", recipe)
    folder = output / "exports"
    if wheel_setup:
        # Use the archived meshes directly. Re-tessellating the same analytic
        # recipe can produce different STL bytes on another platform.
        revised = copy.deepcopy(project)
        revised["TemplateDefinitionPath"] = str(folder / "definition.json")
        definition = copy.deepcopy(original)
        # Preserve CAD, mass floors and the production alignment solver. The
        # positive target is toe-in on both sides, with no steering command.
        definition["parameters"].update(tire_pressure_psi=24., front_alignment_toe_in_deg=.25)
    else:
        revised = benchmark.export_fixture(output / "study.json", folder, benchmark.ROOT)
        definition = benchmark.read(folder / "definition.json")
        definition["fixed_mounts"]["engine"] = original["fixed_mounts"]["engine"]
        definition["parameters"].update(minimum_loaded_node_kg=1.5, minimum_wheel_support_node_kg=2.)
    if frame_mount_plan(original, project["Components"]) != frame_mount_plan(definition, revised["Components"]):
        raise ValueError("Reusing the calibration requires identical frame mounts")
    benchmark.write(folder / "definition.json", definition)
    revised["FrameBuildReceipt"] = revised["LastBuildReceipt"] = str(source.parent / "frame/receipt.json")
    benchmark.write(folder / "project.json", revised)

    # The pinned frame receipt resolves its original two sidecars relative to
    # the working directory. Only materialize the known fixture locations.
    relative = Path("source-tree/ownership-calibration/generation/source")
    external = benchmark.read(source)["vehicleBindings"]["external"]
    (output / relative).mkdir(parents=True)
    for name in ("cad_source.dae", "material-snapshot.json"):
        path = relative / name
        sidecar = (source.parent / external[path.as_posix()]).resolve()
        if not sidecar.is_relative_to(source.parent / "sidecars"):
            raise ValueError("Calibration input escaped the sidecar inventory")
        shutil.copyfile(sidecar, output / path)
    previous = Path.cwd()
    try:
        os.chdir(output)
        return publish_vehicle(folder / "project.json", benchmark.CONFIGURATION, output / "capture")
    finally:
        os.chdir(previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wheel-setup", action="store_true",
                        help="Keep the v1 CAD and numerical mass settings. Apply only tire pressure and front toe.")
    args = parser.parse_args()
    print(json.dumps(prepare(args.output, wheel_setup=args.wheel_setup)))
