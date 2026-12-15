"""Prepare an immutable neutral assembly and build a reviewed calibration in a fresh directory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from neutral import display, load_project, read_source
import calibration_worker
from build_static_frame import customize
from full_vehicle_worker import build
from neutral_materials import digest, prepare_materials, write
from neutral_template import assemble
from point_assignments import resolve
from prepare_frame import COORDINATE_CONVENTION, prepare


def file_hash(path):
    return hashlib.sha256(read_source(path)).hexdigest()


def inputs(project):
    """Ignore export ordering and unused CSV rows while sealing the reviewed physical inputs."""
    if project.get("repair") or project.get("propertyRepair"):
        raise ValueError("Review stale measurements and assignments before generation")
    display(project)
    if not project.get("setup") or not project.get("selections"):
        raise ValueError("Assign the required points and component roles before generation")
    _, positions = resolve(project, project["setup"], project["selections"])
    if not project.get("properties"):
        raise ValueError("Attach reviewed body properties and materials before generation")
    props = project["properties"]
    bodies = sorted(props["bodies"], key=lambda row: (row["occurrence"], row["body"]))
    meshes = sorted((group["id"], body["id"], body["sha256"])
                    for group in project["occurrences"] for body in group["bodies"])
    return digest(dict(project=project["projectId"], mesh=meshes, transform=project["transform"],
                       setup=project["setup"], choices=sorted(project["selections"], key=lambda r: r["id"]),
                       resolved=positions, bodies=bodies, sheet_policy=props["sheet_policy"]))


def file_seals(directory):
    return {item.relative_to(directory).as_posix(): file_hash(item)
            for item in directory.rglob("*") if item.is_file() and item != directory / "preparation.json"}


def stage(source, pin, settings, output, blender, cgal):
    neutral = load_project(source, pin)
    key = inputs(neutral)
    options = json.loads(read_source(settings))
    if options["project_snapshot"] != pin:
        raise ValueError("Review settings against the current project")
    hull = options["hull"]
    if hull.get("CoordinateConvention") != COORDINATE_CONVENTION or hull.get("Orientation") != "X-ZY":
        raise ValueError("Select the production assembly-to-vehicle coordinate convention")
    if options["profile"].get("PreviewImage"):
        raise ValueError("Configure an external preview only after generating the vehicle")
    output.mkdir()
    project, intake = assemble(neutral, options, output)
    project["SourceDocument"] = source.name
    prepare_materials(neutral, project, options["configuration"], hull)
    frame, = [c for c in project["Components"] if c["Template"] == "calibrated_frame" and c["Representation"] == "physical"]
    write(output / "project.json", project)
    write(output / "profile.json", options["profile"])
    write(output / "engineering.json", options)
    style = output / "settings"
    style.mkdir()
    write(style / "main.materials.json", {})
    write(style / "vehicle_info_settings.json", options["vehicle_info"])
    prepared = output / "prepared"
    prepare(Path(frame["GeometryDirectory"]) / "geometry.json", style, prepared, blender, cgal, validate_sections=True)
    write(prepared / "frame-mounts.json", intake.mount_plan())
    calibration_worker.prepare(prepared, output / "generation")
    if file_hash(source) != pin:
        raise ValueError("Project changed during preparation")
    review = output / "generation/review.json"
    receipt = output / "preparation.json"
    write(receipt, dict(version=1, snapshot=pin, inputs=key, files=file_seals(output)))
    return dict(preparation=file_hash(receipt), review=file_hash(review), graph=json.loads(read_source(review))["graph_sha256"])


def verify(source, pin, directory, preparation, approval):
    receipt = load_project(directory / "preparation.json", preparation)
    if receipt.get("version") != 1:
        raise ValueError("Unsupported calibration preparation")
    if inputs(load_project(source, pin)) != receipt["inputs"]:
        raise ValueError("Physical inputs changed. Prepare a new calibration")
    if file_seals(directory) != receipt["files"]:
        raise ValueError("Staged inputs changed. Prepare a new calibration")
    # The production project uses absolute paths. Do not verify a copy and then
    # silently build with files from its original, potentially changed directory.
    project = json.loads(read_source(directory / "project.json"))
    if (Path(project["TemplateDefinitionPath"]) != directory / "definition.json"
            or any(Path(c["GeometryDirectory"]).resolve().parent != directory / "geometry"
                   for c in project["Components"])):
        raise ValueError("Prepared project moved. Prepare a new calibration")
    review = directory / "generation/review.json"
    if file_hash(review) != approval:
        raise ValueError("Review the current frame graph, fixtures and cut")
    return json.loads(read_source(review))


def generate(source, pin, directory, preparation, approval, output, cgal):
    if output.is_relative_to(directory):
        raise ValueError("Keep generated files outside the prepared inputs")
    review = verify(source, pin, directory, preparation, approval)
    output.mkdir()
    job = output / "generation"
    shutil.copytree(directory / "generation", job)
    review.update(approved=True, approval_source="Explicit review of neutral fixtures and graph " + approval)
    (job / "review.json").write_text(json.dumps(review, allow_nan=False), encoding="utf-8")
    calibration_worker.calibrate(job, live=False, save_report=False)
    study = json.loads(read_source(job / "study/calibration-study.json"))
    case = "neutral-reviewed"
    candidate = study["candidates"][case]
    if not candidate["offline_accepted"]:
        raise ValueError("Frame calibration failed the offline checks")
    mounts = candidate.get("local_mount_reference", {})
    calibration = dict(case=case, offline_accepted=candidate["offline_accepted"],
                       optimizer_success=candidate["fit"].get("optimizer_success"),
                       highest_linear_mode_hz=candidate["highest_linear_mode_hz"],
                       frequency_limit_hz=study["config"]["frequency_limit_hz"],
                       local_reference_cases=len(mounts),
                       qualified_local_cases=sum(row["cad_reference_qualified"] for row in mounts.values()))
    package = output / "frame-package"
    calibration_worker.package(job, case, package)
    frame = output / "frame"
    customize(package / "static_frame_build.json", directory / "profile.json", frame, directory / "project.json")
    project = json.loads(read_source(directory / "project.json"))
    receipt = str(frame / "static_frame_build.json")
    project.update(FrameBuildReceipt=receipt, LastBuildReceipt=receipt)
    write(output / "calibrated.json", project)
    build(output / "calibrated.json", output / "vehicle", cgal=cgal)
    verify(source, pin, directory, preparation, approval)
    result = dict(snapshot=pin, preparation=preparation, review=approval, calibration=calibration,
                  vehicle_receipt_sha256=file_hash(output / "vehicle/static_frame_build.json"),
                  recording="not_run", qualification="diagnostic")
    write(output / "result.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    first = commands.add_parser("prepare")
    second = commands.add_parser("generate")
    for command in (first, second):
        command.add_argument("project", type=Path)
        command.add_argument("output", type=Path)
        command.add_argument("--snapshot", required=True)
        command.add_argument("--cgal", required=True)
    first.add_argument("--settings", type=Path, required=True)
    first.add_argument("--blender", required=True)
    second.add_argument("--prepared", type=Path, required=True)
    second.add_argument("--preparation", required=True)
    second.add_argument("--approve-review", required=True, help="SHA-256 of the graph and fixtures you reviewed")
    args = parser.parse_args()
    try:
        if args.operation == "prepare":
            result = stage(args.project, args.snapshot, args.settings, args.output.resolve(), args.blender, args.cgal)
        else:
            result = generate(args.project, args.snapshot, args.prepared.resolve(), args.preparation,
                              args.approve_review, args.output.resolve(), args.cgal)
    except KeyError as error:
        parser.exit(1, f"Missing project or engineering field {error}\n")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))
