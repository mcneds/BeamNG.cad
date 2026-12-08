"""Compare pinned external or saved runtime recordings without awarding qualification.

The campaign's existing bias/RMS/peak reducer owns the arithmetic. This adapter
adds channel, clock, unit and identity checks, and publishes aligned response
data for external clients. It never submits jobs or calls a scenario scorer.
"""
import csv
import hashlib
import io
from importlib.metadata import version as package_version
import json
import math
from pathlib import Path
import re
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / "beamng.cad/FramePipeline"
if str(PIPELINE) not in sys.path:
    sys.path.insert(0, str(PIPELINE))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.mochi_campaign.compare import compare as channel_errors


def _object(value, required, optional=(), name="object"):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError(f"Invalid {name}; required fields: {', '.join(required)}")
    return value


def _number(value, name, *, minimum=None):
    try:
        finite = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or (minimum is not None and value < minimum):
        raise ValueError(f"{name} must be finite" + (f" and at least {minimum}" if minimum is not None else ""))
    return float(value)


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Pin the expected receipt with a lowercase SHA-256")
    return value


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _path(value, base):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Supply the recording path")
    path = Path(value)
    return path if path.is_absolute() else base / path


def _runtime_recording(path, expected_hash, association, plan):
    """Admit existing runtime receipts through their owner; preserve failed scores."""
    from harness_jobs import checked_receipt
    from telemetry_import import CANONICAL_COORDINATES

    if path.is_dir():
        path = path / "run-receipt.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("Saved runtime receipt differs from the pinned SHA-256")
    saved = json.loads(raw)
    if not isinstance(plan, dict) or any(key not in plan for key in (
            "revision", "snapshot", "zipSha256", "scenario", "deviceId", "runtimeDevice", "effectiveRatio")):
        raise ValueError("Supply the saved test.plan for runtime telemetry")
    if plan["revision"] != association["revision"] or plan["snapshot"] != association["snapshot"]:
        raise ValueError("Runtime plan differs from the expected revision or snapshot association")
    if saved.get("recordingCompleted") is not True or saved.get("recordingStatus") != "completed":
        raise ValueError("Runtime recording is incomplete")
    if _number(plan["effectiveRatio"], "effectiveRatio") == 0:
        raise ValueError("Runtime effective ratio must be nonzero")
    receipt = checked_receipt(path, plan)
    if receipt != saved or path.read_bytes() != raw:
        raise ValueError("Runtime receipt changed during inspection")
    if (receipt.get("runtime", {}).get("sessionId") is not None and
            receipt["runtime"]["sessionId"] != receipt["spawned"]["session_id"]):
        raise ValueError("Runtime receipt identifies different recording sessions")
    data_path = (path.parent / receipt["telemetry"]).resolve()
    data = data_path.read_bytes()
    if hashlib.sha256(data).hexdigest() != receipt["telemetrySha256"]:
        raise ValueError("Runtime telemetry differs from the pinned receipt")
    # These are the units and fixed-at-spawn scalar directions emitted by the
    # existing recorder. There is no assumed body/world rotation or IMU fit.
    conventions = "Forward and left are fixed at spawn. Up is BeamNG world +Z. Positive wheel travel is upward relative to the chassis mount."
    if receipt.get("coordinates") != conventions:
        raise ValueError("Saved runtime coordinate convention is unsupported")
    mapping = {
        "t": ("t", "s", 1), "velocity_magnitude_m_s": ("speed", "m/s", 1),
        "spawn_forward_speed_m_s": ("forward_speed", "m/s", 1),
        "forward_m": ("forward_distance", "m", 1), "lateral_m": ("lateral_distance", "m", 1),
        "throttle": ("throttle", "1", 1), "brake": ("brake", "1", 1),
        **{f"{c}_world_z_travel_mm": (f"travel_{c}", "m", 1000) for c in ("FL", "FR", "RL", "RR")},
    }
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("Runtime telemetry has duplicate or missing columns")
    selected = {key: info for key, info in mapping.items() if info[0] in reader.fieldnames}
    if "t" not in selected or len(selected) < 2:
        raise ValueError("Runtime telemetry has no supported response channels")
    for source, unit, _ in selected.values():
        if receipt.get("units", {}).get(source) != unit:
            raise ValueError("Runtime channel unit differs from its recorder contract: " + source)
    rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError("Malformed runtime CSV row")
    try:
        arrays = {key: np.array([float(row[source]) * scale for row in rows])
                  for key, (source, _, scale) in selected.items()}
    except (ValueError, TypeError) as error:
        raise ValueError("Runtime telemetry contains nonnumeric values") from error
    _arrays(arrays)
    from telemetry_import import CHANNEL_UNITS
    normalized = dict(
        channels=list(arrays), units={key: CHANNEL_UNITS[key] for key in arrays},
        coordinates=CANONICAL_COORDINATES, association=association,
        timeBase=receipt.get("timeBase"),
        associationKind="runtime_revision_matched_configuration_declared",
        provenance={"kind": "simulation", "description": "Saved revision-linked runtime recording"},
        recordingValid=True, quality={"flags": []}, sha256=receipt["telemetrySha256"],
        originalResult={key: receipt.get(key) for key in (
            "recordingStatus", "scenarioStatus", "qualificationStatus", "numericalAcceptance", "checks")},
    )
    return normalized, arrays


def _arrays(arrays):
    if "t" not in arrays or len(arrays["t"]) < 2:
        raise ValueError("At least two timestamped samples are required")
    n = len(arrays["t"])
    for name, value in arrays.items():
        if value.ndim != 1 or len(value) != n or not np.isfinite(value).all():
            raise ValueError("Invalid, nonfinite or unequal-length channel: " + name)
    if arrays["t"][0] < 0 or np.any(np.diff(arrays["t"]) <= 0):
        raise ValueError("Timestamps must be nonnegative and strictly increasing")


def _input(value, base):
    from telemetry_import import load_recording, validate_association, CANONICAL_COORDINATES
    _object(value, ("recording", "receiptSha256", "association"), ("kind", "plan"), "recording reference")
    association = validate_association(value["association"])
    expected_hash = _hash(value["receiptSha256"])
    path = _path(value["recording"], base)
    kind = value.get("kind", "reduction")
    if kind == "runtime":
        receipt, arrays = _runtime_recording(path, expected_hash, association, value.get("plan"))
    elif kind == "reduction" and "plan" not in value:
        receipt, arrays = load_recording(path, expected_receipt_sha256=expected_hash)
    else:
        raise ValueError("Select a reduction or a runtime recording with its saved plan")
    if receipt.get("association") != association:
        raise ValueError("Recording association differs from the expected configuration or revision")
    if receipt.get("coordinates") != CANONICAL_COORDINATES:
        raise ValueError("Recording coordinates differ from the canonical initial vehicle frame")
    quality = receipt.get("quality")
    if receipt.get("recordingValid") is not True or not isinstance(quality, dict) or quality.get("flags") != []:
        raise ValueError("Recording has incomplete data or unresolved quality flags")
    _arrays(arrays)
    provenance = receipt.get("provenance")
    if not isinstance(provenance, dict) or provenance.get("kind") not in ("physical", "synthetic", "reference", "simulation"):
        raise ValueError("Recording has no explicit evidence provenance")
    identity = dict(receiptSha256=expected_hash, channelsSha256=receipt["sha256"],
                    association=association, associationKind=receipt["associationKind"], provenance=provenance,
                    coordinates=receipt["coordinates"], timeBase=receipt.get("timeBase"))
    if "originalResult" in receipt:
        identity["originalResult"] = receipt["originalResult"]
    return receipt, arrays, identity


def _check_gaps(t, points, maximum):
    right = np.searchsorted(t, points, side="left")
    exact = (right < len(t)) & (t[np.minimum(right, len(t) - 1)] == points)
    between = ~exact
    if np.any((right[between] == 0) | (right[between] == len(t))):
        raise ValueError("Alignment would extrapolate beyond recorded samples")
    if np.any(t[right[between]] - t[right[between] - 1] > maximum):
        raise ValueError("Alignment would interpolate across a gap larger than maxInterpolationGap_s")


def _plot(path, t, candidate, reference, units):
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_svg import FigureCanvasSVG
    figure = Figure(figsize=(9, max(2.6, 2.4 * len(units))), layout="constrained")
    FigureCanvasSVG(figure)
    for index, (channel, unit) in enumerate(units.items(), 1):
        axis = figure.add_subplot(len(units), 1, index)
        axis.plot(t, candidate[channel], label="Candidate", linewidth=1.5)
        axis.plot(t, reference[channel], label="Reference (aligned)", linestyle="--", linewidth=1.5)
        axis.set(xlabel="Aligned time (s)", ylabel=f"{channel} ({unit})")
        axis.grid(alpha=0.25)
        axis.legend(loc="best")
    with rc_context({"svg.hashsalt": "beamng-cad-recording-comparison-v1"}):
        figure.savefig(path, format="svg", metadata={"Date": None})


def compare_recordings(spec, *, base_dir=None, output=None):
    """Validate a comparison, then optionally publish JSON, overlay CSV and SVG.

    The reference clock is shifted by referenceOffset_s. Linear interpolation is
    onto candidate sample times, without extrapolation, filtering or fitted lag.
    """
    from telemetry_import import CHANNEL_UNITS
    _object(spec, ("version", "candidate", "reference", "channels", "alignment"), name="comparison")
    if type(spec["version"]) is not int or spec["version"] != 1:
        raise ValueError("Unsupported comparison version")
    # Copy JSON data so a caller cannot mutate its plan while publication runs.
    spec = json.loads(_canonical(spec))
    base = Path(base_dir or ".").resolve()
    candidate_receipt, candidate, candidate_id = _input(spec["candidate"], base)
    reference_receipt, reference, reference_id = _input(spec["reference"], base)
    if any(candidate_id["association"][key] != reference_id["association"][key] for key in ("projectId", "configuration")):
        raise ValueError("Recordings belong to different project configurations")
    channels = spec["channels"]
    if not isinstance(channels, dict) or not channels or len(channels) > 32:
        raise ValueError("Select 1 to 32 named response channels")
    thresholds, units = {}, {}
    for channel, rule in channels.items():
        if channel == "t" or channel not in CHANNEL_UNITS or channel not in candidate or channel not in reference:
            raise ValueError("Missing or unsupported comparison channel: " + channel)
        _object(rule, ("unit", "rmsTolerance", "peakTolerance"), name=channel + " comparison rule")
        if any(value != CHANNEL_UNITS[channel] for value in (
                rule["unit"], candidate_receipt["units"].get(channel), reference_receipt["units"].get(channel))):
            raise ValueError("Incompatible comparison units for " + channel)
        thresholds[channel] = {key: _number(rule[key], key, minimum=0) for key in ("rmsTolerance", "peakTolerance")}
        units[channel] = rule["unit"]
    alignment = _object(spec["alignment"], ("referenceOffset_s", "maxInterpolationGap_s"), ("window_s",), "alignment")
    offset = _number(alignment["referenceOffset_s"], "referenceOffset_s")
    gap = _number(alignment["maxInterpolationGap_s"], "maxInterpolationGap_s")
    if gap <= 0:
        raise ValueError("maxInterpolationGap_s must be positive")
    shifted = reference["t"] + offset
    if not np.isfinite(shifted).all() or np.any(np.diff(shifted) <= 0):
        raise ValueError("Alignment cannot represent distinct finite reference timestamps")
    start, end = max(candidate["t"][0], shifted[0]), min(candidate["t"][-1], shifted[-1])
    if "window_s" in alignment:
        window = alignment["window_s"]
        if not isinstance(window, list) or len(window) != 2:
            raise ValueError("window_s must be [start, end] in aligned seconds")
        requested_start, requested_end = [_number(v, "window_s", minimum=0) for v in window]
        if requested_end <= requested_start or requested_start < start or requested_end > end:
            raise ValueError("Requested window is not fully covered by both recordings")
        start, end = requested_start, requested_end
    mask = (candidate["t"] >= start) & (candidate["t"] <= end)
    time = candidate["t"][mask]
    if len(time) < 2 or time[-1] <= time[0]:
        raise ValueError("Alignment has fewer than two overlapping candidate samples")
    _check_gaps(shifted, time, gap)
    left = {channel: candidate[channel][mask] for channel in channels}
    right = {channel: np.interp(time, shifted, reference[channel]) for channel in channels}
    # The existing reducer strips corner prefixes for shared tolerances. Supply
    # per-channel entries one at a time so independently authored limits survive.
    errors = {}
    for channel in channels:
        tolerance_key = channel[3:] if channel[:2] in ("FL", "FR", "RL", "RR") else channel
        metric = channel_errors(dict(t=time, **{channel: left[channel]}), dict(t=time, **{channel: right[channel]}),
                                [channel], {tolerance_key: thresholds[channel]["peakTolerance"]})[channel]
        metric.pop("tolerance")
        if not all(math.isfinite(v) for v in metric.values()):
            raise ValueError("Channel magnitudes overflow comparison arithmetic: " + channel)
        errors[channel] = dict(metric, unit=units[channel], **thresholds[channel],
                               withinTolerance=bool(metric["rms"] <= thresholds[channel]["rmsTolerance"] and
                                                    metric["peak"] <= thresholds[channel]["peakTolerance"]))
    plan = dict(version=1, candidate=candidate_id, reference=reference_id, channels=channels, alignment=alignment)
    implementation = {"recording_compare.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "mochi_compare.py": hashlib.sha256((ROOT / "tools/mochi_campaign/compare.py").read_bytes()).hexdigest(),
                      "numpy": np.__version__}
    report = dict(version=1, operation="recording.compare", plan=plan,
                  planSha256=hashlib.sha256(_canonical(plan)).hexdigest(), implementation=implementation,
                  alignment=dict(referenceOffset_s=offset, equation="reference_aligned_t = reference_t + referenceOffset_s",
                                 start_s=float(time[0]), end_s=float(time[-1]), samples=len(time),
                                 candidateSamples=len(candidate["t"]),
                                 candidateCoverage=float(len(time) / len(candidate["t"])),
                                 interpolation="linear on candidate timestamps; no extrapolation", maxInterpolationGap_s=gap),
                  errors=errors, numericalAgreement=all(row["withinTolerance"] for row in errors.values()),
                  physicalValidation="not_assessed", qualificationStatus="not_qualified")
    if output is None:
        return report
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh comparison directory")
    if not output.parent.is_dir():
        raise ValueError("Comparison output parent directory must already exist")
    report["implementation"]["matplotlib"] = package_version("matplotlib")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / "comparison"
        staged.mkdir()
        overlay = staged / "overlay.csv"
        with overlay.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["t"] + [f"{kind}_{key}" for key in channels for kind in ("candidate", "reference", "error")])
            for index, t in enumerate(time):
                writer.writerow([float(t)] + [float(value) for key in channels for value in (
                    left[key][index], right[key][index], left[key][index] - right[key][index])])
        _plot(staged / "overlay.svg", time, left, right, units)
        report["artifacts"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (overlay, staged / "overlay.svg")}
        data = _canonical(report)
        (staged / "comparison.json").write_bytes(data + b"\n")
        (staged / "receipt.sha256").write_text(hashlib.sha256(data + b"\n").hexdigest() + "\n", encoding="ascii")
        if output.exists() or output.is_symlink():
            raise ValueError("Comparison output appeared during publication; choose a fresh directory")
        staged.rename(output)
    return report
