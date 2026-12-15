"""Apply a ratio to a build-local input and bind the emitted device to a package revision."""
import json
import math
from pathlib import Path
import hashlib
import copy
import os
import tempfile

from capture_manifest import fail


def override_ratio(project, job, device_id, ratio, snapshot):
    authored = (project.get("JointWorkspace") or {}).get("Mode") == "authored"
    definition = None if authored else json.loads(Path(project["TemplateDefinitionPath"]).read_bytes())
    result = _apply_ratio(project, definition, device_id, ratio, snapshot)
    if definition is not None:
        path = job / "variant-definition.json"
        path.write_text(json.dumps(definition, allow_nan=False), encoding="utf-8")
        project["TemplateDefinitionPath"] = str(path)
    return result


def describe_ratio_override(project, device_id, ratio, *, definition=None):
    """Validate the existing reduction override without editing the saved inputs."""
    if type(ratio) not in (int, float) or not math.isfinite(ratio) or ratio <= 0:
        fail("invalid_ratio", device_id, "Supply a positive finite gear ratio")
    drive = project.get("Driveline") or (definition or {}).get("driveline")
    if drive:
        devices = [d for d in drive["devices"] if d["id"] == device_id and d["type"] == "reduction"]
        if len(devices) != 1:
            fail("unsupported_override", device_id, "Choose an authored reduction device ID")
        from driveline import settings
        device = devices[0]
        params = settings(device.get("parameters"))
        original = params.get("gearRatio", 1)
        native = "drive_" + device_id
        direction = params.get("direction", 1)
    elif definition is not None and device_id == "rearReduction":
        # This is the emitted stable device name in the reviewed CVT template contract.
        params = definition.get("parameters", {})
        original = params.get("rear_reduction", 8)
        native, direction = "rearReduction", 1
    else:
        fail("unsupported_override", device_id, "Choose a supported final-drive reduction for this capture")
    return dict(deviceId=device_id, runtimeDevice=native, baselineRatio=original,
                requestedRatio=ratio, effectiveRatio=ratio * direction)


def _apply_ratio(project, definition, device_id, ratio, snapshot):
    description = describe_ratio_override(project, device_id, ratio, definition=definition)
    drive = project.get("Driveline") or (definition or {}).get("driveline")
    if drive:
        from driveline import settings
        device = next(d for d in drive["devices"] if d["id"] == device_id and d["type"] == "reduction")
        params = settings(device.get("parameters"))
        params["gearRatio"] = ratio
        device["parameters"] = params
    else:
        definition.setdefault("parameters", {})["rear_reduction"] = ratio
    return dict(snapshot=snapshot, **description)


EDIT_FORMAT = "beamng.cad.capture-edits"
DERIVATION_FORMAT = "beamng.cad.capture-derivation"


def _encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _read_edits(raw, manifest, snapshot):
    try:
        request = json.loads(raw)
    except (ValueError, UnicodeError):
        fail("invalid_edits", "edits", "Supply a UTF-8 capture-edits request")
    fields = {"format", "version", "parentSnapshot", "projectId", "configuration", "changes"}
    if not isinstance(request, dict) or set(request) != fields or request.get("format") != EDIT_FORMAT:
        fail("invalid_edits", "edits", "Use the versioned capture-edits fields without additional keys")
    if type(request["version"]) is not int or request["version"] != 1:
        fail("unsupported_edits_version", "edits", "Use capture-edits version 1")
    if request["parentSnapshot"] != snapshot:
        fail("snapshot_mismatch", "edits.parentSnapshot", "Select the edit request's pinned parent capture")
    for key in ("projectId", "configuration"):
        if request[key] != manifest[key]:
            fail("edit_context_mismatch", key, "Review edits against this project and assembly configuration")
    changes = request["changes"]
    if not isinstance(changes, list) or not changes:
        fail("invalid_edits", "changes", "Supply at least one explicit supported parameter edit")
    seen = set()
    for change in changes:
        if not isinstance(change, dict):
            fail("invalid_edits", "changes", "Each edit must identify a supported parameter")
        parameter = change.get("parameter")
        fields = {"parameter"}
        if parameter == "finalDriveRatio":
            fields |= {"deviceId", "value"}
            target = change.get("deviceId")
            numeric = change.get("value")
        elif parameter == "component.mass":
            fields |= {"componentId", "policy"}
            target = change.get("componentId")
            if change.get("policy") not in ("cad", "custom"):
                fail("invalid_edits", parameter, "Choose cad or custom mass policy")
            numeric = change.get("massKg") if change["policy"] == "custom" else None
            if change["policy"] == "custom":
                fields.add("massKg")
        elif parameter == "component.surface":
            fields |= {"componentId", "mode"}
            target = change.get("componentId")
            if change.get("mode") not in ("thickness", "ignore"):
                fail("invalid_edits", parameter, "Choose thickness or ignore surface mass mode")
            numeric = change.get("thicknessM") if change["mode"] == "thickness" else None
            if change["mode"] == "thickness":
                fields.add("thicknessM")
        elif parameter == "seatCamera":
            # One vehicle-wide setting, even when two different owners are proposed.
            target, numeric = "vehicle", None
            fields.add("componentId")
            owner = change.get("componentId")
            if owner is not None:
                fields.add("heightM")
                height = change.get("heightM")
                if not isinstance(owner, str) or not owner.strip():
                    fail("invalid_edits", parameter, "Select an existing seat component or turn the camera off")
                if type(height) not in (int, float) or not 0 <= height <= 3:
                    fail("invalid_edits", parameter, "Supply a finite seat height from 0 to 3 metres")
        elif parameter == "calibration.clear":
            target, numeric = "vehicle", None
        else:
            fail("unsupported_edit", str(parameter), "Choose a supported capture parameter; geometry and ownership changes require their capture owner")
        if set(change) != fields or not isinstance(target, str) or not target.strip():
            fail("invalid_edits", str(parameter), "Use the exact fields and stable target ID for this parameter")
        needs_number = parameter == "finalDriveRatio" or "massKg" in fields or "thicknessM" in fields
        if needs_number and (type(numeric) not in (int, float) or not math.isfinite(numeric) or numeric <= 0):
            fail("invalid_edits", str(parameter), "Supply a positive finite value in the declared units")
        key = (parameter, target)
        if key in seen:
            fail("duplicate_edit", str(parameter), "Specify each target parameter once")
        seen.add(key)
    return request


def _apply_configuration(project, definition, request):
    """Change only explicit engineering settings; all geometry stays owned by the capture."""
    project, definition = copy.deepcopy(project), copy.deepcopy(definition)
    changes = request["changes"]
    if (project.get("VehicleCalibration") and any(c["parameter"] not in ("calibration.clear", "seatCamera") for c in changes)
            and not any(c["parameter"] == "calibration.clear" for c in changes)):
        fail("calibration_requires_review", "VehicleCalibration",
             "Supply a reviewed calibration for the new inputs, or explicitly include calibration.clear in this request")
    for change in changes:
        parameter = change["parameter"]
        if parameter == "finalDriveRatio":
            _apply_ratio(project, definition, change["deviceId"], change["value"], request["parentSnapshot"])
        elif parameter == "calibration.clear":
            project["VehicleCalibration"] = None
        elif parameter == "seatCamera":
            owner = change["componentId"]
            if owner is None:
                project.pop("SeatCamera", None)
                continue
            if sum(c["Id"] == owner for c in project["Components"]) != 1:
                fail("missing_component", owner, "Choose one stable component ID from this capture")
            project["SeatCamera"] = {"ComponentId": owner, "HeightM": change["heightM"]}
        else:
            selected = [c for c in project["Components"] if c["Id"] == change["componentId"]]
            if len(selected) != 1:
                fail("missing_component", change["componentId"], "Choose one stable component ID from this capture")
            component, = selected
            if component.get("Template") == "calibrated_frame" or component.get("MvpRole") == "frame":
                fail("frame_recalibration_required", component["Id"],
                     "Change the frame through its calibrated preparation owner and publish a replacement capture")
            if component.get("Representation") == "visual_only":
                fail("physical_owner_required", component["Id"], "Choose the physical component that owns this mass")
            if parameter == "component.mass":
                component["MassPolicy"] = change["policy"]
                component["CustomMassKg"] = change.get("massKg", 0.)
            elif parameter == "component.surface":
                component["SurfaceMassMode"] = change["mode"]
                if change["mode"] == "thickness":
                    component["Thickness"] = change["thicknessM"]
    # These are receipts of the source project, not results for the changed inputs.
    for key in ("LastBuildReceipt", "PhysicsBuildReceipt"):
        if key in project:
            project[key] = None
    return project, definition


def validate_lineage(manifest, root, entries, *, _aliases=None, _seen=None):
    """Verify a configuration derivative against its pinned parent and replayable edits."""
    import capture_manifest as capture

    development = manifest.get("development")
    if development is None:
        return
    aliases = {} if _aliases is None else _aliases
    seen = set() if _seen is None else _seen
    fields = {"format", "version", "parentSnapshot", "parentManifest", "parentFiles", "edits", "editsSha256"}
    if (not isinstance(development, dict) or set(development) != fields
            or development.get("format") != DERIVATION_FORMAT
            or type(development.get("version")) is not int or development["version"] != 1):
        fail("invalid_derivation", "development", "Use a supported capture derivative")
    for key in ("parentSnapshot", "editsSha256"):
        value = development[key]
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            fail("invalid_derivation", "development." + key)
    for key in ("parentManifest", "edits"):
        capture.check_path(development[key])
    if development["parentSnapshot"] in seen or len(seen) >= 128:
        fail("invalid_derivation", "development.parentSnapshot", "Use an acyclic history of at most 128 configuration derivatives")
    seen = seen | {development["parentSnapshot"]}
    indexed = {entry["path"]: entry for entry in entries}

    def read(name):
        if name not in indexed:
            fail("missing_binding", str(name), "Restore the inventoried derivative provenance")
        raw = capture.artifact(root, aliases.get(name, name)).read_bytes()
        if hashlib.sha256(raw).hexdigest() != indexed[name]["sha256"]:
            fail("changed_artifact", name)
        return raw

    raw_parent = read(development["parentManifest"])
    parent_sha = hashlib.sha256(raw_parent).hexdigest()
    if parent_sha != development["parentSnapshot"]:
        fail("snapshot_mismatch", "development.parentSnapshot", "Restore the pinned parent manifest")
    try:
        parent = json.loads(raw_parent)
    except (ValueError, UnicodeError):
        fail("invalid_derivation", "parentManifest")
    parent_entries = {e["path"]: e for e in capture.inventory(parent)}
    if (parent["projectId"] != manifest["projectId"] or parent["configuration"] != manifest["configuration"]
            or parent.get("vehicleBindings") != manifest.get("vehicleBindings")):
        fail("derivation_owner_mismatch", "development", "Retain the parent project, configuration and artifact bindings")
    raw_edits = read(development["edits"])
    if hashlib.sha256(raw_edits).hexdigest() != development["editsSha256"]:
        fail("changed_artifact", "development.edits")
    request = _read_edits(raw_edits, parent, parent_sha)
    originals = development["parentFiles"]
    expected_names = {"project.json"} | ({"definition.json"} if "definition.json" in parent_entries else set())
    if not isinstance(originals, dict) or set(originals) != expected_names:
        fail("invalid_derivation", "development.parentFiles")
    original_data = {}
    for name, saved in originals.items():
        capture.check_path(saved)
        raw = read(saved)
        if hashlib.sha256(raw).hexdigest() != parent_entries[name]["sha256"]:
            fail("changed_artifact", saved, "Restore the original parent input bytes")
        original_data[name] = json.loads(raw)
    expected_project, expected_definition = _apply_configuration(original_data["project.json"], original_data.get("definition.json"), request)
    if json.loads(read("project.json")) != expected_project:
        fail("unrecorded_edit", "project.json", "Regenerate the derivative from its recorded edit request")
    if "definition.json" in expected_names and json.loads(read("definition.json")) != expected_definition:
        fail("unrecorded_edit", "definition.json", "Regenerate the derivative from its recorded edit request")
    for name, entry in parent_entries.items():
        if name not in indexed or (name not in expected_names and indexed[name] != entry):
            fail("unrecorded_edit", name, "Retain all immutable parent artifacts")
    added = set(indexed) - set(parent_entries)
    allowed = {development["parentManifest"], development["edits"], *originals.values()}
    if added != allowed:
        fail("unrecorded_edit", "files", "Include only the recorded derivative provenance alongside the parent inventory")
    # In the current capture, the parent's active project/definition have been
    # replaced by this edit. Replay its history against the inventoried originals
    # saved by this generation, rather than accidentally reading the child again.
    validate_lineage(parent, root, list(parent_entries.values()), _aliases=originals, _seen=seen)


def derive_capture(manifest, snapshot, edits, output, expected_edits=None):
    """Publish a checked, replayable configuration child without mutating its parent."""
    import capture_manifest as capture
    from capture_validation import verify_vehicle
    from vehicle_capture import validate_vehicle

    output = Path(output).absolute()
    if output.exists():
        fail("output_exists", output.name, "Choose a fresh capture directory")
    raw_edits = Path(edits).read_bytes()
    edits_sha = hashlib.sha256(raw_edits).hexdigest()
    if expected_edits is not None and edits_sha != expected_edits:
        fail("edits_mismatch", "edits", "Select the pinned edit request")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "capture"
        capture.publish(manifest, stage, snapshot)
        verify_vehicle(stage / capture.NAME, snapshot)
        raw, _, entries = capture.load_manifest(stage / capture.NAME, snapshot)
        data = json.loads(raw)
        request = _read_edits(raw_edits, data, snapshot)
        project_bytes = (stage / "project.json").read_bytes()
        project = json.loads(project_bytes)
        definition_path = stage / "definition.json"
        definition_bytes = definition_path.read_bytes() if definition_path.exists() else None
        definition = json.loads(definition_bytes) if definition_bytes is not None else None
        project, definition = _apply_configuration(project, definition, request)
        # A surface setting on a solid-only owner must not be silently ignored.
        for change in request["changes"]:
            if change["parameter"] == "component.surface":
                component = next(c for c in project["Components"] if c["Id"] == change["componentId"])
                group = data["vehicleBindings"]["geometry"][component["GeometryDirectory"]]
                index = json.loads((stage / group / "geometry.json").read_bytes())
                if not any(m.get("BodyKind") == "surface" for m in index["Meshes"]):
                    fail("surface_owner_required", component["Id"], "Choose a component with captured surface bodies")
        history = "history/" + snapshot
        added = []

        def remember(relative, content, kind):
            target = stage / relative
            if target.exists():
                fail("duplicate_artifact", relative, "Choose a capture without conflicting provenance paths")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            identity = "derivation-" + hashlib.sha256(relative.encode()).hexdigest()
            added.append(dict(id=identity, path=relative, kind=kind, sha256=hashlib.sha256(content).hexdigest()))
            return relative

        parent_manifest = remember(history + "/capture.json", raw, "parent-capture")
        request_path = remember(history + "/edits.json", raw_edits, "capture-edits")
        originals = {"project.json": remember(history + "/project.json", project_bytes, "parent-project")}
        if definition_bytes is not None:
            originals["definition.json"] = remember(history + "/definition.json", definition_bytes, "parent-definition")
            # Mount iteration affects generated node and beam order. Project-only edits must
            # preserve the original reviewed definition, including its insertion order.
            if definition != json.loads(definition_bytes):
                definition_path.write_bytes(_encoded(definition))
        (stage / "project.json").write_bytes(_encoded(project))
        for entry in entries:
            if entry["path"] in ("project.json", "definition.json"):
                entry["sha256"] = capture.digest(stage / entry["path"])
        data["files"] = entries + added
        data["development"] = dict(format=DERIVATION_FORMAT, version=1, parentSnapshot=snapshot,
                                   parentManifest=parent_manifest, parentFiles=originals,
                                   edits=request_path, editsSha256=edits_sha)
        (stage / capture.NAME).write_bytes(_encoded(data))
        pin = capture.digest(stage / capture.NAME)
        validate_lineage(data, stage, data["files"])
        readiness = validate_vehicle(stage / capture.NAME, pin)
        os.rename(stage, output)
    return dict(format=DERIVATION_FORMAT, version=1, snapshot=pin, parentSnapshot=snapshot,
                editsSha256=edits_sha, projectId=data["projectId"], configuration=data["configuration"],
                changes=request["changes"], validation=readiness)


def mark_revision(contents, manifest):
    from vehicle_revisions import canonical

    request = dict(manifest["api_variant"])
    previous = request.pop("revision", None)
    model = manifest["model"]
    prefix = manifest["vehicle_directory"] + "/"
    name = prefix + manifest.get("main_jbeam", model + ".jbeam")
    parts = json.loads(contents[name])
    part = parts[manifest.get("main_part", model)]
    rows = [r for r in part["powertrain"][1:] if r[1] == request["runtimeDevice"]]
    if len(rows) != 1 or rows[0][0] != "shaft":
        fail("missing_compiled_device", request["deviceId"], "Review the emitted driveline")
    row = rows[0]
    opts = row[4] if len(row) > 4 and isinstance(row[4], dict) else {}
    actual = part.get(row[1], {}).get("gearRatio", opts.get("gearRatio", 1))
    if actual != request["effectiveRatio"]:
        fail("compiled_ratio_mismatch", request["deviceId"], "Review the emitted driveline")
    controllers = part.setdefault("controller", [["fileName"]])
    markers = [row for row in controllers[1:] if row[0] == "cadApiRevision"]
    script = prefix + "lua/controller/cadApiRevision.lua"
    if previous is None:
        if markers:
            fail("duplicate_revision_controller", request["deviceId"])
        contents[script] = (Path(__file__).with_name("runtime") / "cadApiRevision.lua").read_bytes()
        marker = {key: request[key] for key in ("deviceId", "runtimeDevice")}
        controllers.append(["cadApiRevision", marker])
    else:
        if len(markers) != 1 or script not in contents:
            fail("missing_revision_controller", request["deviceId"])
        marker = markers[0][1]
        if marker.get("revision") != previous or any(marker.get(k) != request[k] for k in ("deviceId", "runtimeDevice")):
            fail("revision_controller_mismatch", request["deviceId"])
        del marker["revision"]

    # Hash the final assets with just the self-referential marker field omitted.
    contents[name] = canonical(parts)
    inventory = {key: hashlib.sha256(data).hexdigest() for key, data in contents.items()}
    descriptor = json.dumps([request, inventory], sort_keys=True, separators=(",", ":"), allow_nan=False)
    marker["revision"] = request["revision"] = hashlib.sha256(descriptor.encode()).hexdigest()
    contents[name] = canonical(parts)
    manifest["api_variant"] = request
