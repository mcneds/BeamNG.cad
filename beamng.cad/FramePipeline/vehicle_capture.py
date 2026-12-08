"""Publish resolved vehicle inputs and build through the normal vehicle worker."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

import capture_manifest as capture
from capture_bindings import bound_files


def geometry_fields(project):
    workspace = project.get("JointWorkspace") or {}
    for component in project["Components"]:
        if component.get("GeometryDirectory") or component["Id"] not in (project.get("OptionalAttachmentGeometryIssues") or {}):
            yield component, "GeometryDirectory"
        if component.get("AppearanceDirectory"):
            yield component, "AppearanceDirectory"
        for piece in (component.get("AppearanceCoilover") or {}).get("Pieces", []):
            yield piece, "GeometryDirectory"
    for member in workspace.get("Members", []):
        yield member, "GeometryDirectory"


def geometry_index(path, configuration, source=None):
    index = json.loads(path.read_bytes())
    if not configuration or index.get("Configuration") != configuration:
        capture.fail("wrong_configuration", str(source or path),
                     f"Export this geometry in assembly configuration {configuration!r}; "
                     f"the geometry index records {index.get('Configuration')!r}")
    return index


def publish_vehicle(project_path, configuration, output, project_directory=None):
    from build_static_frame import completed_build
    from full_vehicle_worker import definition_for_project

    project_path, output = Path(project_path).resolve(), Path(output).absolute()
    if output.exists():
        capture.fail("output_exists", output.name, "Choose a fresh capture directory")
    sources = {}
    files = []
    bindings = dict(geometry={}, external={})
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "vehicle"
        stage.mkdir()

        def copy(source, relative, kind):
            capture.check_path(relative)
            source = Path(source)
            if not source.is_file():
                capture.fail("missing_source", str(source), "Refresh the saved capture for " + kind)
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            fingerprint = capture.digest(target)
            if source in sources and fingerprint != sources[source]:
                capture.fail("changed_source", str(source))
            sources[source] = fingerprint
            files.append(dict(id="file-" + str(len(files)), path=relative, kind=kind, sha256=fingerprint))
            return target

        def external(source, kind):
            key = str(Path(source))
            if key not in bindings["external"]:
                name = "sidecars/" + str(len(bindings["external"]))
                copy(source, name, kind)
                bindings["external"][key] = name

        def copy_fit(path, destination):
            target = copy(path, destination, "spring-fit")
            fit = json.loads(target.read_bytes())
            for stage_name in ("main", "tender"):
                finish = (fit.get(stage_name) or {}).get("appearance") or {}
                if finish.get("TextureFile"):
                    external(finish["TextureFile"], "texture")

        project_file = copy(project_path, "project.json", "vehicle-project")
        project = json.loads(project_file.read_bytes())
        if project.get("Version") not in (2, 3, 4):
            capture.fail("unsupported_project", "project.json", "Open the project with a compatible add-in")
        workspace = project.get("JointWorkspace") or {}
        scan = workspace.get("ScanConfiguration") if workspace.get("Mode") == "authored" else None
        if scan and scan != configuration:
            capture.fail("wrong_configuration", configuration, "Capture the selected assembly configuration")
        for owner, field in geometry_fields(project):
            directory = owner.get(field)
            if not directory:
                capture.fail("missing_geometry", owner.get("Id", field), "Export this geometry in SolidWorks")
            if directory in bindings["geometry"]:
                continue
            group = "geometry/" + str(len(bindings["geometry"]))
            root = Path(directory)
            index = copy(root / "geometry.json", group + "/geometry.json", "geometry")
            bindings["geometry"][directory] = group
            seen = set()
            for mesh in geometry_index(index, configuration, root / "geometry.json")["Meshes"]:
                name = mesh["File"]
                if Path(name).name != name:
                    capture.fail("invalid_path", name)
                if name not in seen:
                    copy(root / name, group + "/" + name, "mesh")
                    seen.add(name)
                for appearance in mesh.get("AppearanceGroups", []):
                    texture = appearance["Appearance"].get("TextureFile")
                    if texture:
                        external(texture, "texture")
            material = root / "material-snapshot.json"
            if material.is_file():
                copy(material, group + "/material-snapshot.json", "materials")
            sheet_settings = root / "provisional-properties.json"
            if sheet_settings.is_file():
                copy(sheet_settings, group + "/provisional-properties.json", "component-properties")

            if (root / "spring-fit.json").is_file():
                copy_fit(root / "spring-fit.json", group + "/spring-fit.json")

        for index, component in enumerate(project["Components"]):
            directory = (component.get("AppearanceCoilover") or {}).get("FitGeometryDirectory")
            if directory:
                fits = bindings.setdefault("springFits", {})
                if directory not in fits:
                    relative = f"spring-fits/{index}/spring-fit.json"
                    copy_fit(Path(directory) / "spring-fit.json", relative)
                    fits[directory] = relative
        if project.get("VehicleCalibration"):
            from vehicle_calibration import load
            location = Path(project_directory) / project_path.name if project_directory else project_path
            _, _, profile = load(project, location)
            copied_profile = copy(profile, "calibration/" + profile.name, "vehicle-calibration")
            if capture.digest(copied_profile) != project["VehicleCalibration"]["Sha256"]:
                capture.fail("changed_source", profile.name)
        if workspace.get("Mode") != "authored":
            copy(project["TemplateDefinitionPath"], "definition.json", "reviewed-definition")
        definition = definition_for_project(project)
        plan = definition.get("parameters", {}).get("rigidity_mass_plan_path")
        if plan:
            external(plan, "mass-plan")
        receipt = Path(project["FrameBuildReceipt"])
        frame, archive = completed_build(receipt)
        if not frame.get("calibration") or frame.get("identity") != project["Identity"]:
            capture.fail("incompatible_frame", receipt.name, "Package this project's calibrated frame")
        copied = copy(receipt, "frame/receipt.json", "frame-receipt")
        if json.loads(copied.read_bytes()) != frame:
            capture.fail("changed_source", receipt.name)
        copy(archive, "frame/" + frame["zip_file"], "frame-package")
        if frame.get("identity_export"):
            copy(receipt.parent / "identity/source.jbeam", "frame/identity/source.jbeam", "frame-identity")
        for name in frame["calibration_files_sha256"]:
            copy(receipt.parent / name, "frame/" + name, "calibration-evidence")
        original = Path(frame["calibration"]["generation"]) / "source"
        for name in ("cad_source.dae", "material-snapshot.json"):
            external(original / name, "calibration-source")
        if "welded-panels.json" in frame["calibration"].get("input_sha256", {}):
            external(original / "welded-panels.json", "calibration-source")
        completed_build(copied)
        for source, expected in sources.items():
            if capture.digest(source) != expected:
                capture.fail("changed_source", str(source))
        manifest = dict(format=capture.FORMAT, version=1, projectId=project["Identity"]["id"],
                        configuration=configuration, files=files, vehicleBindings=bindings)
        path = stage / capture.NAME
        path.write_text(json.dumps(manifest, indent=2, allow_nan=False), encoding="utf-8")
        result = capture.verify(path)
        os.rename(stage, output)
        return result


def _stage_inputs(manifest, snapshot, job):
    """Freeze and bind a capture once for the production input checks or build."""
    from capture_validation import verify_vehicle

    bundle = job / "inputs"
    info = capture.publish(manifest, bundle, snapshot)
    verify_vehicle(bundle / capture.NAME, snapshot)
    raw, _, entries = capture.load_manifest(bundle / capture.NAME, snapshot)
    data = json.loads(raw)
    bindings = data["vehicleBindings"]
    indexed = {entry["path"]: bundle / entry["path"] for entry in entries}
    project = capture.project_record(indexed["project.json"].read_bytes(), data["projectId"], "project.json")
    for owner, field in geometry_fields(project):
        group = bindings["geometry"][owner[field]]
        owner[field] = str(indexed[group + "/geometry.json"].parent)
    project["FrameBuildReceipt"] = str(indexed["frame/receipt.json"])
    if "definition.json" in indexed:
        project["TemplateDefinitionPath"] = str(indexed["definition.json"])
    external = {key: indexed[value] for key, value in bindings["external"].items()}
    for component in project["Components"]:
        coilover = component.get("AppearanceCoilover") or {}
        directory = coilover.get("FitGeometryDirectory")
        if directory:
            coilover["FitGeometryDirectory"] = str(indexed[bindings["springFits"][directory]].parent)
    return info, data, indexed, project, external


def _worker_project(job, project, indexed):
    path = job / "worker-project.json"
    if project.get("VehicleCalibration"):
        name = project["VehicleCalibration"]["File"]
        profile = indexed["calibration/" + name]
        # The production owner resolves a selected profile beside the project.
        path = profile.parent / ("inputs.json" if name.casefold() != "inputs.json" else "snapshot.json")
    path.write_text(json.dumps(project, allow_nan=False), encoding="utf-8")
    return path


def validate_vehicle(manifest, snapshot):
    """Run the production build's intake checks without generating a package."""
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    from full_vehicle_worker import build
    from component_worker import FrameCompatibilityError

    with tempfile.TemporaryDirectory() as temp:
        job = Path(temp)
        info, data, indexed, project, external = _stage_inputs(manifest, snapshot, job)
        worker_project = _worker_project(job, project, indexed)
        try:
            with bound_files(external):
                result = build(worker_project, job / "validation", validate_only=True)
        except FrameCompatibilityError as error:
            capture.fail("stale_frame", str(error), "Regenerate the calibrated frame with the current mounting plan and publish a fresh capture")
    return dict(result, snapshot=info["snapshot"], configuration=data["configuration"], artifacts=info["artifacts"])


def build_vehicle(manifest, snapshot, output, cgal=None, *, device=None, ratio=None, cancel_file=None, parent_revision=None,
                  cancellation=None):
    # Match the normal component worker startup before NumPy initializes BLAS.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    from full_vehicle_worker import build
    output = Path(output).absolute()
    if output.exists():
        capture.fail("output_exists", output.name, "Choose a fresh revision directory")
    def check_cancel():
        if (cancel_file and Path(cancel_file).exists()) or (cancellation and cancellation()):
            capture.fail("cancelled", output.name, "Retry in a fresh job when ready")
    check_cancel()
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        job = Path(temp)
        info, data, indexed, project, external = _stage_inputs(manifest, snapshot, job)
        variant = None
        if device is not None or ratio is not None:
            if not device or ratio is None:
                capture.fail("incomplete_override", "gearRatio", "Supply the reduction ID and its ratio together")
            from capture_variant import override_ratio
            variant = override_ratio(project, job, device, ratio, snapshot)
            if parent_revision is not None:
                variant["parentRevision"] = parent_revision
        worker_project = _worker_project(job, project, indexed)
        target = job / "revision"
        from component_worker import FrameCompatibilityError
        try:
            with bound_files(external):
                record = build(worker_project, target, cgal=cgal, api_variant=variant, check_cancel=check_cancel)
        except FrameCompatibilityError as error:
            capture.fail("stale_frame", str(error), "Regenerate the calibrated frame with the current mounting plan and publish a fresh capture")
        check_cancel()
        # Preserve the authored snapshot and historical parent locator for legacy readers.
        # New readers resolve both through the pinned capture and its immutable receipts.
        original = indexed["project.json"].read_bytes()
        (target / "project.snapshot.json").write_bytes(original)
        record["parent_receipt"] = json.loads(original)["FrameBuildReceipt"]
        (target / "static_frame_build.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        # Keep the immutable capture identity when job-local bindings expire.
        result = dict(version=1, snapshot=info["snapshot"], zipSha256=record["zip_sha256"],
                      physicsSha256=record["physics_sha256"])
        from importlib.metadata import version
        import platform
        result["producer"] = dict(python=platform.python_version(),
                                  dependencies={name: version(name) for name in ("numpy", "scipy", "Pillow")},
                                  pythonHashSeed=os.environ.get("PYTHONHASHSEED"),
                                  openblasThreads=os.environ.get("OPENBLAS_NUM_THREADS"))
        if data.get("development"):
            result["development"] = data["development"]
        if variant:
            result.update(json.loads((target / "manifest.json").read_bytes())["api_variant"])
        (target / "capture-build.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        check_cancel()
        os.rename(target, output)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    ops = parser.add_subparsers(dest="operation", required=True)
    ops.add_parser("describe", help="List automation operations and host requirements")
    inspect = ops.add_parser("inspect", help="Inspect capture coverage or a resolved engineering selection")
    inspect.add_argument("manifest", type=Path)
    inspect.add_argument("--snapshot", required=True)
    selection = inspect.add_mutually_exclusive_group()
    selection.add_argument("--attribute", choices=["templates", "attachments", "component-types", "seat-camera", "joints", "driveline"])
    selection.add_argument("--component")
    inspect.add_argument("--body")
    inspect.add_argument("--output", type=Path, help="Export an inspected component or body to a fresh directory")
    validate = ops.add_parser("validate", help="Run the production build input checks offline")
    validate.add_argument("manifest", type=Path)
    validate.add_argument("--snapshot", required=True)
    relocate = ops.add_parser("relocate", help="Copy exactly the pinned inventory without changing its identity")
    relocate.add_argument("manifest", type=Path)
    relocate.add_argument("--snapshot", required=True)
    relocate.add_argument("--output", type=Path, required=True)
    derive = ops.add_parser("derive", help="Publish an immutable capture with explicit versioned configuration edits")
    derive.add_argument("manifest", type=Path)
    derive.add_argument("--snapshot", required=True)
    derive.add_argument("--edits", type=Path, required=True)
    derive.add_argument("--edits-sha256", help="Expected SHA-256 of the exact edit request bytes")
    derive.add_argument("--output", type=Path, required=True)
    pack = ops.add_parser("capture")
    pack.add_argument("project", type=Path)
    pack.add_argument("--project-directory", type=Path, help="Directory of the authored project when capturing a staged native snapshot")
    pack.add_argument("--configuration", required=True)
    pack.add_argument("--output", type=Path, required=True)
    build = ops.add_parser("build")
    build.add_argument("manifest", type=Path)
    build.add_argument("--snapshot", required=True)
    build.add_argument("--cgal", help="CGAL Python executable for bulk alpha wrapping")
    build.add_argument("--device", help="Stable authored reduction ID or reviewed template reduction name")
    build.add_argument("--ratio", type=float)
    build.add_argument("--cancel-file", type=Path)
    build.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.operation == "describe":
            result = json.loads(Path(__file__).with_name("api_operations.json").read_bytes())
        elif args.operation == "inspect":
            if args.attribute or args.component:
                from capture_query import query
                result = query(args.manifest, args.snapshot, args.attribute, args.component, args.body, args.output)
            else:
                if args.body or args.output:
                    raise ValueError("Select a component before exporting or inspecting a body")
                from capture_validation import validate_structure
                result = validate_structure(args.manifest, args.snapshot)
        elif args.operation == "validate":
            result = validate_vehicle(args.manifest, args.snapshot)
        elif args.operation == "relocate":
            result = capture.publish(args.manifest, args.output, args.snapshot)
        elif args.operation == "derive":
            from capture_variant import derive_capture
            result = derive_capture(args.manifest, args.snapshot, args.edits, args.output, args.edits_sha256)
        elif args.operation == "capture":
            result = publish_vehicle(args.project, args.configuration, args.output, args.project_directory)
        else:
            result = build_vehicle(args.manifest, args.snapshot, args.output, args.cgal, device=args.device,
                                   ratio=args.ratio, cancel_file=args.cancel_file)
    except capture.CaptureError as error:
        print(json.dumps(error.diagnostic))
        return 1
    except (OSError, KeyError, ValueError) as error:
        print(json.dumps(dict(code="invalid_vehicle_input", diagnostic=str(error))))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
