"""Apply a ratio to a build-local input and bind the emitted device to a package revision."""
import json
import math
from pathlib import Path
import hashlib

from capture_manifest import fail


def describe_ratio_override(project, device_id, ratio, *, definition=None):
    """Validate the existing reduction override without editing the saved inputs."""
    if not math.isfinite(ratio) or ratio <= 0:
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


def override_ratio(project, job, device_id, ratio, snapshot):
    if not math.isfinite(ratio) or ratio <= 0:
        fail("invalid_ratio", device_id, "Supply a positive finite gear ratio")
    authored = (project.get("JointWorkspace") or {}).get("Mode") == "authored"
    definition = None if authored else json.loads(Path(project["TemplateDefinitionPath"]).read_bytes())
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
    if definition is not None:
        path = job / "variant-definition.json"
        path.write_text(json.dumps(definition, allow_nan=False), encoding="utf-8")
        project["TemplateDefinitionPath"] = str(path)
    return dict(snapshot=snapshot, **description)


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
