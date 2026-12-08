"""Prepare declarative vehicle experiments and imported controls without native apps.

Scenario and sweep plans belong to harness_jobs and sweep_jobs. This module validates
portable authoring inputs and publishes reviewable artifacts; it never submits jobs.
Imported controls have no registered native replay executor and provide no score.
"""
from decimal import Decimal, localcontext
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

import capture_manifest as capture


EXPERIMENT_FORMAT = "beamng.cad.experiment"
REPLAY_FORMAT = "beamng.cad.replay-request"
MAX_SWEEP_POINTS = 256
MAX_REPEATS = 100
MAX_RECORDINGS = 4096
MAX_REPLAY_SAMPLES = 1_000_000
CONTROL_RANGES = {"steer": (-1, 1), "throttle": (0, 1), "brake": (0, 1), "clutch": (0, 1)}


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError("Supply JSON values with finite numbers") from error


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field: " + key)
        result[key] = value
    return result


def _spec(value, base_dir):
    if isinstance(value, (str, Path)):
        path = Path(value).resolve()
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs)
        root = Path(base_dir).resolve() if base_dir is not None else path.parent
    else:
        data = value
        root = Path(base_dir or ".").resolve()
    # Copy the caller's object before validation so no output aliases mutable inputs.
    return json.loads(_canonical(data)), root


def _object(value, required, optional=(), *, label):
    if not isinstance(value, dict):
        raise ValueError(label + " must be an object")
    missing, extra = set(required) - value.keys(), value.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"{label}: missing fields {sorted(missing)}; unsupported fields {sorted(extra)}")
    return value


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(label + " must be a nonempty string")
    return value


def _hash(value, label, size=64):
    if not isinstance(value, str) or re.fullmatch(r"[a-f0-9]{" + str(size) + r"}", value) is None:
        raise ValueError(label + f" must be a lowercase {size}-digit hexadecimal identity")
    return value


def _number(value, label):
    try:
        finite = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(label + " must be a finite JSON number")
    return value


def _path(value, root, label):
    path = Path(_text(value, label))
    return (path if path.is_absolute() else root / path).resolve()


def _header(data, format_, required, optional=()):
    _object(data, {"format", "version", *required}, optional, label="request")
    if data["format"] != format_ or type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("Use " + format_ + " version 1")


def _association(value):
    _object(value, {"projectId", "configuration", "snapshot", "revision"}, label="association")
    _hash(value["projectId"], "association.projectId", 32)
    _text(value["configuration"], "association.configuration")
    for key in ("snapshot", "revision"):
        _hash(value[key], "association." + key)
    return value


def _captured_json(manifest, entry):
    raw = capture.artifact(manifest.parent, entry["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("Captured artifact changed during preparation: " + entry["path"])
    return json.loads(_canonical(json.loads(raw, object_pairs_hook=_pairs)))


def _capture(value, root):
    _object(value, {"manifest", "snapshot", "projectId", "configuration"}, label="capture")
    _hash(value["snapshot"], "capture.snapshot")
    _hash(value["projectId"], "capture.projectId", 32)
    _text(value["configuration"], "capture.configuration")
    manifest = _path(value["manifest"], root, "capture.manifest")
    raw, _, entries = capture.load_manifest(manifest, value["snapshot"])
    metadata = json.loads(raw)
    for key in ("projectId", "configuration"):
        if metadata[key] != value[key]:
            raise ValueError("Selected capture differs from requested " + key)
    capture.verify(manifest, value["snapshot"])
    projects = [entry for entry in entries if entry["kind"] == "vehicle-project"]
    if len(projects) != 1:
        raise ValueError("Select a capture containing exactly one vehicle-project artifact")
    project = _captured_json(manifest, projects[0])
    capture.project_record(_canonical(project), value["projectId"], projects[0]["path"])
    workspace = project.get("JointWorkspace") or {}
    if workspace.get("Mode") == "authored" and workspace.get("ScanConfiguration") not in (None, value["configuration"]):
        raise ValueError("Captured joint workspace differs from requested configuration")
    for entry in entries:
        if entry["kind"] == "geometry":
            geometry = _captured_json(manifest, entry)
            if not isinstance(geometry, dict) or geometry.get("Configuration") != value["configuration"]:
                raise ValueError("Captured geometry differs from requested configuration: " + entry["path"])
    return manifest, entries, project


def _scenario(value):
    _object(value, {"name", "protocol", "runtime", "repeats"}, {"noUI", "requestedScore"}, label="scenario")
    name = value["name"]
    if name not in ("acceleration", "settle") or value["protocol"] != f"vehicle.{name}/v1":
        raise ValueError("Select acceleration or settle with its registered vehicle.<name>/v1 protocol")
    if value["runtime"] != "BeamNG.drive":
        raise ValueError("Registered vehicle scenarios require BeamNG.drive for later execution")
    if type(value["repeats"]) is not int or not 1 <= value["repeats"] <= MAX_REPEATS:
        raise ValueError(f"scenario.repeats must be an integer from 1 to {MAX_REPEATS}")
    if type(value.get("noUI", False)) is not bool:
        raise ValueError("scenario.noUI must be a boolean")
    from calibration_worker import HARNESS  # Initialize the shipped protocol import path.
    from frame_harness.vehicle_protocols import SCENARIO_LIMITS
    score = value.get("requestedScore", "scenario")
    if not isinstance(score, str) or score != "scenario" and score not in SCENARIO_LIMITS[name]:
        raise ValueError("Select scenario or a named check from the registered protocol")
    return dict(value, noUI=value.get("noUI", False), requestedScore=score)


def _sweep_values(value, repeats):
    _object(value, {"parameter", "deviceId", "unit"}, {"values", "range"}, label="sweep")
    if value["parameter"] != "finalDriveRatio" or value["unit"] != "1":
        raise ValueError("The supported sweep parameter is finalDriveRatio with unit '1'")
    _text(value["deviceId"], "sweep.deviceId")
    if ("values" in value) == ("range" in value):
        raise ValueError("Supply exactly one of sweep.values or sweep.range")
    if "values" in value:
        values = value["values"]
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_SWEEP_POINTS:
            raise ValueError(f"Supply between 1 and {MAX_SWEEP_POINTS} sweep values")
        for item in values:
            _number(item, "sweep value")
    else:
        span = _object(value["range"], {"start", "stop", "step"}, label="sweep.range")
        for key in span:
            _number(span[key], "sweep.range." + key)
        # A finite binary64 input spans at most 633 decimal orders of magnitude.
        # Exact decimal division avoids accumulating float steps or rounding a
        # nonintegral endpoint onto a very long sequence before checking its bound.
        with localcontext() as context:
            context.prec = 1000
            start, stop, step = (Decimal(str(span[key])) for key in ("start", "stop", "step"))
            if not step or (stop - start) * step < 0:
                raise ValueError("sweep.range.step must be nonzero and point toward stop")
            intervals, remainder = divmod(stop - start, step)
            if remainder:
                raise ValueError("sweep.range.stop must lie exactly on the inclusive step sequence")
            if intervals < 0 or intervals >= MAX_SWEEP_POINTS:
                raise ValueError(f"A sweep may contain at most {MAX_SWEEP_POINTS} values")
            values = [float(start + step * index) for index in range(int(intervals) + 1)]
    if any(_number(item, "sweep value") <= 0 for item in values):
        raise ValueError("Sweep ratios must be positive finite values")
    if len(set(values)) != len(values):
        raise ValueError("Sweep values must be unique; use scenario.repeats for repeated recordings")
    if len(values) * repeats > MAX_RECORDINGS:
        raise ValueError(f"A sweep may request at most {MAX_RECORDINGS} total recordings")
    return values


def _override(manifest, entries, project, device, values):
    from capture_variant import describe_ratio_override
    definition = None
    if (project.get("JointWorkspace") or {}).get("Mode") != "authored":
        definitions = [entry for entry in entries if entry["kind"] == "reviewed-definition"]
        if len(definitions) != 1:
            raise ValueError("A template sweep requires one captured reviewed-definition artifact")
        definition = _captured_json(manifest, definitions[0])
    try:
        descriptions = [describe_ratio_override(project, device, ratio, definition=definition) for ratio in values]
    except (KeyError, TypeError, OverflowError) as error:
        raise ValueError("Captured reduction has invalid device parameters") from error
    for description in descriptions:
        if _number(description["baselineRatio"], "captured baseline ratio") <= 0:
            raise ValueError("Captured baseline ratio must be positive")
        effective = _number(description["effectiveRatio"], "effective ratio")
        if abs(effective) != description["requestedRatio"]:
            raise ValueError("Captured reduction direction must be -1 or 1")
    return descriptions


def _publish(receipt, output, filename, *, artifacts=None):
    if output is None:
        return receipt
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh preparation output directory")
    if not output.parent.is_dir():
        raise ValueError("Preparation output parent directory must already exist")
    data = (json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    # All input and schema checks precede the first write. Publish one complete bundle.
    with tempfile.TemporaryDirectory(prefix=".offline-preparation-", dir=output.parent) as temp:
        stage = Path(temp) / "prepared"
        stage.mkdir()
        (stage / filename).write_bytes(data)
        (stage / "receipt.sha256").write_text(hashlib.sha256(data).hexdigest() + "\n", encoding="ascii")
        for name, value in (artifacts or {}).items():
            (stage / name).write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise ValueError("Choose a fresh preparation output directory")
        os.rename(stage, output)
    return receipt


def prepare_experiment(spec, *, base_dir=None, output=None):
    """Validate a v1 declaration and reuse its owner's plan, without submitting it.

    Relative source paths resolve beside a JSON spec, or against base_dir for an
    object. Output, when supplied, must be a fresh directory with an existing parent.
    The saved experiment.json contains the same receipt returned to the caller;
    plan.json is the owner's pinned plan to supply through its --plan argument.
    """
    data, root = _spec(spec, base_dir)
    _header(data, EXPERIMENT_FORMAT, {"name", "capture", "scenario"}, {"vehicle", "sweep"})
    _text(data["name"], "name")
    if ("vehicle" in data) == ("sweep" in data):
        raise ValueError("Select exactly one experiment vehicle or parameter sweep")
    scenario = _scenario(data["scenario"])
    manifest, entries, project = _capture(data["capture"], root)
    association = {key: data["capture"][key] for key in ("projectId", "configuration", "snapshot")}
    if "sweep" in data:
        if scenario["requestedScore"] != "scenario":
            raise ValueError("The existing sweep owner supports requestedScore 'scenario' only")
        values = _sweep_values(data["sweep"], scenario["repeats"])
        descriptions = _override(manifest, entries, project, data["sweep"]["deviceId"], values)
        from sweep_jobs import plan_sweep
        request = plan_sweep(manifest, association["snapshot"], data["sweep"]["deviceId"], values,
                             scenario["name"], scenario["repeats"], no_ui=scenario["noUI"])
        kind, operation = "parameter-sweep", "sweep.run"
        points = [dict(index=index, **description) for index, description in enumerate(descriptions, start=1)]
    else:
        vehicle = _object(data["vehicle"], {"package", "revision"}, {"savedPlan"}, label="vehicle")
        _hash(vehicle["revision"], "vehicle.revision")
        package = _path(vehicle["package"], root, "vehicle.package")
        from harness_jobs import VerifiedVehiclePlan
        if "savedPlan" in vehicle:
            verified = VerifiedVehiclePlan.from_saved(package, vehicle["savedPlan"])
        else:
            verified = VerifiedVehiclePlan(package, vehicle["revision"], scenario["name"], scenario["repeats"],
                                           protocol=scenario["protocol"], runtime=scenario["runtime"],
                                           no_ui=scenario["noUI"], requested_score=scenario["requestedScore"])
        plan = verified.as_dict()
        expected = dict(revision=vehicle["revision"], snapshot=association["snapshot"], scenario=scenario["name"],
                        protocol=scenario["protocol"], runtime=scenario["runtime"], repeats=scenario["repeats"])
        for key, value in expected.items():
            if plan.get(key) != value:
                raise ValueError("Verified vehicle plan differs from requested " + key)
        if ((plan.get("runtimeMode") == "no_ui") != scenario["noUI"]
                or plan.get("requestedScore", "scenario") != scenario["requestedScore"]):
            raise ValueError("Verified vehicle plan differs from requested runtime mode or score")
        request = dict(package=verified.package, plan=plan)
        association["revision"] = vehicle["revision"]
        kind, operation, points = "vehicle-test", "test.run", []
    receipt = dict(format="beamng.cad.prepared-experiment", version=1, operation="experiment.prepare", status="prepared",
                   name=data["name"], kind=kind, association=association, scenario=scenario, request=request,
                   points=points, nextOperation=operation, submitted=False, qualificationStatus="not_qualified",
                   submission=dict(operation=operation, planArgument="--plan", planFile="plan.json",
                                   requires=["game", "profile", "store", "requestId"]))
    # Portable content identity excludes machine-local source paths and output location.
    identity = {key: receipt[key] for key in ("name", "kind", "association", "scenario", "points")}
    identity["plan"] = request["plan"]
    receipt["experimentId"] = hashlib.sha256(_canonical(identity).encode()).hexdigest()
    return _publish(receipt, output, "experiment.json", artifacts={"plan.json": request["plan"]})


def prepare_replay(spec, *, base_dir=None, output=None):
    """Prepare exact imported samples; no native executor currently accepts them."""
    data, root = _spec(spec, base_dir)
    _header(data, REPLAY_FORMAT, {"recording", "association", "controls", "units"}, {"window"})
    recording = _object(data["recording"], {"path", "receiptSha256"}, label="recording")
    _hash(recording["receiptSha256"], "recording.receiptSha256")
    expected = _association(data["association"])
    controls = data["controls"]
    if (not isinstance(controls, list) or not controls or len(controls) > len(CONTROL_RANGES)
            or any(not isinstance(channel, str) or channel not in CONTROL_RANGES for channel in controls)
            or len(set(controls)) != len(controls)):
        raise ValueError("Select a nonempty unique subset of steer, throttle, brake and clutch controls")
    units = _object(data["units"], {"t", *controls}, label="units")
    if units["t"] != "s" or any(units[channel] != "1" for channel in controls):
        raise ValueError("Replay time requires seconds 's' and controls require normalized unit '1'")
    window = data.get("window")
    if window is not None:
        _object(window, {"start", "end", "unit"}, label="window")
        if (window["unit"] != "s" or _number(window["end"], "window.end")
                <= _number(window["start"], "window.start")):
            raise ValueError("Replay window must have increasing endpoints with unit 's'")
    path = _path(recording["path"], root, "recording.path")
    from telemetry_import import CANONICAL_COORDINATES, load_recording
    source, arrays = load_recording(path, expected_receipt_sha256=recording["receiptSha256"])
    association = _association(source.get("association"))
    for key in expected:
        if association[key] != expected[key]:
            raise ValueError("Recording association differs from requested " + key)
    if source.get("coordinates") != CANONICAL_COORDINATES or source.get("associationKind") != "declared_target":
        raise ValueError("Replay requires imported controls with canonical coordinates and a declared target association")
    if source.get("recordingValid") is not True:
        raise ValueError("Replay requires a recording with valid imported samples")
    for channel in ("t", *controls):
        if channel not in arrays or source.get("units", {}).get(channel) != units[channel]:
            raise ValueError("Recording is missing the requested channel or canonical unit: " + channel)
    import numpy as np
    times = arrays["t"]
    if not 2 <= len(times) <= MAX_REPLAY_SAMPLES:
        raise ValueError(f"Replay requires between 2 and {MAX_REPLAY_SAMPLES} source samples")
    start, stop = 0, len(times) - 1
    if window is not None:
        matches = [np.flatnonzero(times == window[key]) for key in ("start", "end")]
        if any(len(found) != 1 for found in matches):
            raise ValueError("Replay window endpoints must match existing samples; interpolation is unsupported")
        start, stop = (int(found[0]) for found in matches)
    selected = {channel: arrays[channel][start:stop + 1] for channel in ("t", *controls)}
    relative = selected["t"] - selected["t"][0]
    if not np.all(np.isfinite(relative)) or not np.all(np.diff(relative) > 0):
        raise ValueError("Replay elapsed time must be finite and strictly increasing")
    for channel in controls:
        low, high = CONTROL_RANGES[channel]
        values = selected[channel]
        if not np.all(np.isfinite(values)) or np.any(values < low) or np.any(values > high):
            raise ValueError(f"Replay control {channel} must stay within [{low}, {high}]")
    samples = np.column_stack([relative, *(selected[channel] for channel in controls)]).tolist()
    receipt = dict(format="beamng.cad.prepared-replay", version=1, operation="recording.prepareReplay", status="prepared",
                   recording=dict(path=str(path), receiptSha256=recording["receiptSha256"], dataSha256=source["sha256"]),
                   association=association, associationKind=source.get("associationKind"), provenance=source.get("provenance"),
                   coordinates=dict(CANONICAL_COORDINATES),
                   columns=["t", *controls], units=units, samples=samples, sampleCount=len(samples),
                   sourceTimeRange=dict(start=float(times[start]), end=float(times[stop]), unit="s"),
                   timeBase="Elapsed seconds from the first selected source sample", interpolation="none",
                   nativeReplay=dict(status="unsupported", reason="No registered native executor consumes imported control schedules"),
                   submitted=False, qualificationStatus="not_qualified")
    identity = {key: value for key, value in receipt.items() if key != "recording"}
    identity["recording"] = {key: value for key, value in receipt["recording"].items() if key != "path"}
    receipt["replayId"] = hashlib.sha256(_canonical(identity).encode()).hexdigest()
    return _publish(receipt, output, "replay.json")
