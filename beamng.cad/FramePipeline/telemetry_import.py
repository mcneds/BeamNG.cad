"""Import declared external CSV or MCAP JSON telemetry into reduced recording channels.

MCAP requires the optional ``mcap`` package. Fields are CSV headers or dotted JSON
paths. Coordinates must already use the initial vehicle frame; only the declared
axis signs and compatible units are converted. Multiple MCAP topics require an
explicit anchor topic and a maximum interpolation gap. No input is sorted.
"""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
from importlib.metadata import version as package_version
import json
import math
from pathlib import Path
import re
import tempfile
import zipfile

import numpy as np


# The recorder retains BeamNG's normalized command sign: steer > 0 turns right.
# Geometric yaw and road-wheel angles, in contrast, are positive to the left.
CANONICAL_COORDINATES = dict(frame="initial-vehicle", forward="forward", lateral="left", vertical="up",
                             yaw="left", roll="left-up", pitch="nose-up", steer="right")
CHANNEL_UNITS = dict(t="s", speed_m_s="m/s", velocity_magnitude_m_s="m/s", spawn_forward_speed_m_s="m/s",
                     forward_m="m", lateral_m="m", heave_m="m", yaw_rad="rad",
                     yaw_rate_deg_s="deg/s", roll_deg="deg", pitch_deg="deg", rack_m="m", rack_left_m="m",
                     rack_right_m="m", steer="1", throttle="1", brake="1", clutch="1", applied_steer="1",
                     applied_throttle="1", applied_brake="1", applied_clutch="1", rpm="rev/min")
for _corner in ("FL", "FR", "RL", "RR"):
    CHANNEL_UNITS.update({_corner + "_" + name: unit for name, unit in dict(
        wheel_travel_mm="mm", world_z_travel_mm="mm", normal_load_N="N", omega_rad_s="rad/s", steer_rad="rad",
        slip_angle_rad="rad", slip_ratio="1").items()})

# Each scale converts to its dimension's SI base. Published channels retain the
# established reducer names and units, including degrees and millimetres.
_UNITS = {"s": ("time", 1.), "ms": ("time", .001), "us": ("time", 1e-6), "ns": ("time", 1e-9),
          "m/s": ("speed", 1.), "km/h": ("speed", 1 / 3.6), "mph": ("speed", .44704),
          "ft/s": ("speed", .3048), "m": ("length", 1.), "mm": ("length", .001),
          "cm": ("length", .01), "in": ("length", .0254), "ft": ("length", .3048),
          "rad": ("angle", 1.), "deg": ("angle", math.pi / 180),
          "rad/s": ("angular_speed", 1.), "deg/s": ("angular_speed", math.pi / 180),
          "rev/min": ("angular_speed", math.pi / 30), "rpm": ("angular_speed", math.pi / 30),
          "N": ("force", 1.), "kN": ("force", 1000.), "lbf": ("force", 4.4482216152605),
          "1": ("ratio", 1.), "%": ("ratio", .01)}
_TIME_SCALE = {"s": Decimal(1), "ms": Decimal(".001"), "us": Decimal(".000001"), "ns": Decimal(".000000001")}
_HEX = re.compile(r"[a-f0-9]{64}")


def _encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key: " + key)
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Non-finite JSON number: " + value)


def _json(raw, *, precise=False):
    try:
        return json.loads(raw, object_pairs_hook=_pairs, parse_constant=_reject_constant,
                          **({"parse_float": Decimal} if precise else {}))
    except (UnicodeError, ValueError) as error:
        raise ValueError("Invalid JSON: " + str(error)) from error


def _fields(value, required, optional=(), *, name):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError(name + " has missing or unsupported fields")


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(name + " must be a nonempty string")
    return value


def validate_association(value):
    """Validate the caller's exact target identity; this does not verify a package."""
    _fields(value, ("projectId", "configuration", "snapshot", "revision"), name="association")
    if not isinstance(value["projectId"], str) or not re.fullmatch(r"[a-f0-9]{32}", value["projectId"]):
        raise ValueError("association.projectId must be 32 lowercase hexadecimal characters")
    _text(value["configuration"], "association.configuration")
    for key in ("snapshot", "revision"):
        if not isinstance(value[key], str) or not _HEX.fullmatch(value[key]):
            raise ValueError("association." + key + " must be a lowercase SHA-256")
    return dict(value)


def _conversion(source, target):
    if source not in _UNITS or _UNITS[source][0] != _UNITS[target][0]:
        raise ValueError("Incompatible units: " + str(source) + " cannot convert to " + target)
    return _UNITS[source][1] / _UNITS[target][1]


def _decimal(value, name):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(name + " must be a finite number")
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(name + " must be a finite number") from error
    if not result.is_finite():
        raise ValueError(name + " must be a finite number")
    return result


def _number(value, name):
    result = float(_decimal(value, name))
    if not math.isfinite(result):
        raise ValueError(name + " must be a finite number")
    return result


def _mapping(value):
    if isinstance(value, (str, Path)):
        value = _json(Path(value).read_bytes())
    # Freeze caller-owned dictionaries and reject non-JSON values before reading data.
    value = _json(_encoded(value))
    _fields(value, ("version", "format", "association", "provenance", "coordinates", "time", "channels"),
            ("topic", "maxInterpolationGap_s"), name="mapping")
    if type(value["version"]) is not int or value["version"] != 1 or value["format"] not in ("csv", "mcap-json"):
        raise ValueError("Use mapping version 1 and format csv or mcap-json")
    value["association"] = validate_association(value["association"])
    provenance = value["provenance"]
    _fields(provenance, ("kind", "description"), ("locator", "limitations"), name="provenance")
    if provenance["kind"] not in ("physical", "synthetic", "reference"):
        raise ValueError("provenance.kind must be physical, synthetic or reference")
    _text(provenance["description"], "provenance.description")
    if provenance["kind"] == "physical" or "locator" in provenance:
        _text(provenance.get("locator"), "provenance.locator")
    if "limitations" in provenance:
        if not isinstance(provenance["limitations"], list):
            raise ValueError("provenance.limitations must be a list of nonempty strings")
        for limitation in provenance["limitations"]:
            _text(limitation, "provenance limitation")
    coordinates = value["coordinates"]
    _fields(coordinates, CANONICAL_COORDINATES, name="coordinates")
    alternatives = dict(lateral="right", vertical="down", yaw="right", roll="right-up", pitch="nose-down", steer="left")
    for key, canonical in CANONICAL_COORDINATES.items():
        if coordinates[key] not in (canonical, alternatives.get(key, canonical)):
            raise ValueError("Unsupported coordinates." + key + "; project into the initial vehicle frame before import")
    clock = value["time"]
    _fields(clock, ("field", "unit"), name="time")
    _text(clock["field"], "time.field")
    if clock["unit"] not in _TIME_SCALE:
        raise ValueError("time.unit must be s, ms, us or ns")
    channels = value["channels"]
    if not isinstance(channels, dict) or not channels:
        raise ValueError("Map at least one named response or control channel")
    for key, field in channels.items():
        if key == "t" or key not in CHANNEL_UNITS:
            raise ValueError("Unsupported canonical channel: " + key)
        _fields(field, ("field", "unit"), ("topic",), name="channel " + key)
        _text(field["field"], key + ".field")
        _text(field["unit"], key + ".unit")
        _conversion(field["unit"], CHANNEL_UNITS[key])
    if value["format"] == "csv":
        if "topic" in value or "maxInterpolationGap_s" in value or any("topic" in field for field in channels.values()):
            raise ValueError("CSV mapping cannot select MCAP topics or interpolation")
    else:
        _text(value.get("topic"), "topic (the anchor clock)")
        topics = {value["topic"]}
        for field in channels.values():
            topics.add(_text(field.get("topic", value["topic"]), "channel topic"))
        if clock["field"] in ("log_time", "publish_time") and clock["unit"] != "ns":
            raise ValueError("MCAP log_time and publish_time use integer nanoseconds; set time.unit to ns")
        if len(topics) > 1 or "maxInterpolationGap_s" in value:
            gap = _number(value.get("maxInterpolationGap_s"), "maxInterpolationGap_s")
            if gap <= 0:
                raise ValueError("maxInterpolationGap_s must be positive")
            value["maxInterpolationGap_s"] = gap
    return value


def _path(row, field):
    value = row
    for component in field.split("."):
        if not isinstance(value, dict) or component not in value:
            raise ValueError("Missing JSON field: " + field)
        value = value[component]
    return value


def _csv_rows(raw, mapping):
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = reader.fieldnames
        required = {mapping["time"]["field"], *(item["field"] for item in mapping["channels"].values())}
        if not headers or len(headers) != len(set(headers)) or not required.issubset(headers):
            raise ValueError("Missing or duplicate CSV channel headers")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("CSV row does not match its header")
            yield "", row[mapping["time"]["field"]], {key: row[item["field"]] for key, item in mapping["channels"].items()}
    except (UnicodeError, csv.Error) as error:
        raise ValueError("Invalid CSV telemetry: " + str(error)) from error


def _mcap_rows(raw, mapping):
    try:
        from mcap.reader import NonSeekingReader
    except ImportError as error:
        raise ValueError("MCAP import requires the optional mcap package; install it with: python -m pip install 'mcap>=1.7,<2'") from error
    fields = {mapping["topic"]: {}}
    for key, item in mapping["channels"].items():
        fields.setdefault(item.get("topic", mapping["topic"]), {})[key] = item["field"]
    try:
        reader = NonSeekingReader(io.BytesIO(raw), validate_crcs=True)
        # Sorting by log_time would silently repair a corrupt source clock.
        for _, channel, message in reader.iter_messages(topics=fields, log_time_order=False):
            if channel.message_encoding != "json":
                raise ValueError("MCAP topic " + channel.topic + " must use message_encoding=json; export a JSON-encoded MCAP")
            row = _json(message.data, precise=True)
            if not isinstance(row, dict):
                raise ValueError("MCAP JSON messages must be objects")
            field = mapping["time"]["field"]
            timestamp = getattr(message, field) if field in ("log_time", "publish_time") else _path(row, field)
            yield channel.topic, timestamp, {key: _path(row, path) for key, path in fields[channel.topic].items()}
    except ValueError:
        raise
    except Exception as error:
        # MCAP and its optional compression backends expose different exception
        # classes for truncated records, bad CRCs and malformed compressed data.
        raise ValueError("Invalid MCAP telemetry: " + str(error)) from error


def _sign(key, coordinates):
    axis = {"lateral_m": "lateral", "rack_m": "lateral", "rack_left_m": "lateral", "rack_right_m": "lateral",
            "heave_m": "vertical", "yaw_rad": "yaw", "yaw_rate_deg_s": "yaw", "roll_deg": "roll",
            "pitch_deg": "pitch", "steer": "steer", "applied_steer": "steer"}.get(key)
    if key.endswith(("_wheel_travel_mm", "_world_z_travel_mm")):
        axis = "vertical"
    elif key.endswith(("_steer_rad", "_slip_angle_rad")):
        axis = "yaw"
    return -1 if axis and coordinates[axis] != CANONICAL_COORDINATES[axis] else 1


def _validate_arrays(arrays):
    if "t" not in arrays or len(arrays) < 2:
        raise ValueError("Recording needs time and at least one response or control channel")
    length = len(arrays["t"]) if arrays["t"].ndim == 1 else 0
    if length < 2:
        raise ValueError("Recording needs at least two samples")
    for key, values in arrays.items():
        if key not in CHANNEL_UNITS or values.ndim != 1 or len(values) != length or values.dtype.kind not in "fiu" or not np.isfinite(values).all():
            raise ValueError("Invalid finite one-dimensional canonical channel: " + key)
    if np.any(arrays["t"][1:] <= arrays["t"][:-1]):
        raise ValueError("Recording timestamps must be strictly increasing")


def _channels(raw, mapping):
    anchor = mapping.get("topic", "")
    topic_times, values = {}, {key: [] for key in mapping["channels"]}
    rows = _csv_rows(raw, mapping) if mapping["format"] == "csv" else _mcap_rows(raw, mapping)
    for topic, timestamp, row in rows:
        timestamp = _decimal(timestamp, "timestamp")
        previous = topic_times.setdefault(topic, [])
        if previous and timestamp <= previous[-1]:
            raise ValueError("Timestamps must be strictly increasing in file order on topic " + repr(topic))
        previous.append(timestamp)
        for key, value in row.items():
            item = mapping["channels"][key]
            converted = _number(value, key) * _conversion(item["unit"], CHANNEL_UNITS[key]) * _sign(key, mapping["coordinates"])
            if not math.isfinite(converted):
                raise ValueError("Non-finite converted channel: " + key)
            values[key].append(converted)
    if anchor not in topic_times or len(topic_times[anchor]) < 2:
        raise ValueError("Anchor clock needs at least two samples; check the selected topic and time field")
    origin = topic_times[anchor][0]
    scale = _TIME_SCALE[mapping["time"]["unit"]]
    # Subtract exact timestamps before float conversion, retaining nanoseconds at
    # Unix-epoch magnitudes. Other topics share the same origin.
    clocks = {topic: np.array([float((time - origin) * scale) for time in times]) for topic, times in topic_times.items()}
    for times in clocks.values():
        if not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
            raise ValueError("Timestamp range loses finite, strictly increasing precision in elapsed seconds")
    arrays = {"t": clocks[anchor]}
    for key, samples in values.items():
        topic = mapping["channels"][key].get("topic", anchor)
        if topic not in clocks or len(samples) != len(clocks[topic]):
            raise ValueError("Missing channel or selected MCAP topic: " + key)
        samples = np.asarray(samples, dtype=float)
        if topic == anchor:
            arrays[key] = samples
            continue
        times = clocks[topic]
        target = arrays["t"]
        if len(times) < 2 or target[0] < times[0] or target[-1] > times[-1]:
            raise ValueError("MCAP topic " + topic + " does not cover the anchor clock; extrapolation is unsupported")
        right = np.searchsorted(times, target, side="left")
        exact = times[right] == target
        between = right[~exact]
        if np.any(times[between] - times[between - 1] > mapping["maxInterpolationGap_s"]):
            raise ValueError("MCAP topic " + topic + " exceeds maxInterpolationGap_s")
        arrays[key] = np.interp(target, times, samples)
    _validate_arrays(arrays)
    return arrays, dict(unit="s", origin=str(origin), sourceUnit=mapping["time"]["unit"],
                        sourceField=mapping["time"]["field"], zero="first anchor sample", anchorTopic=anchor or None)


def import_recording(source, mapping, output):
    """Publish a fresh reduction directory only after complete input validation."""
    source, output = Path(source), Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh telemetry output directory")
    mapping = _mapping(mapping)
    raw = source.read_bytes()
    arrays, time_base = _channels(raw, mapping)
    source_info = dict(name=source.name, format=mapping["format"], sha256=_sha(raw), bytes=len(raw))
    plan = dict(version=1, protocol="recording.externalImport/v1", sourceSha256=source_info["sha256"],
                mappingSha256=_sha(_encoded(mapping)), implementationSha256=_sha(Path(__file__).read_bytes()), numpy=np.__version__)
    if mapping["format"] == "mcap-json":
        plan["mcap"] = package_version("mcap")
    receipt = dict(plan=plan, channels=list(arrays), units={key: CHANNEL_UNITS[key] for key in arrays},
                   recordingValid=True, quality=dict(flags=[],samples=len(arrays["t"])), data="channels.npz",
                   source=source_info, mapping=mapping, provenance=mapping["provenance"],
                   association=mapping["association"], associationKind="declared_target",
                   coordinates=dict(CANONICAL_COORDINATES), timeBase=time_base,
                   qualificationStatus="not_qualified", numericalAcceptance="unscored")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".telemetry-", dir=output.parent) as temp:
        staged = Path(temp) / "published"
        staged.mkdir()
        data = io.BytesIO()
        np.savez_compressed(data, **arrays)
        payload = data.getvalue()
        (staged / "channels.npz").write_bytes(payload)
        receipt["sha256"] = _sha(payload)
        receipt_bytes = _encoded(receipt)
        (staged / "reduction.json").write_bytes(receipt_bytes)
        (staged / "receipt.sha256").write_text(_sha(receipt_bytes) + "\n", encoding="ascii")
        if output.exists() or output.is_symlink():
            raise ValueError("Telemetry output directory appeared during import; choose a fresh directory")
        staged.rename(output)
    return receipt


def load_recording(path, expected_receipt_sha256=None):
    """Read and hash the same receipt/payload bytes before returning canonical data.

Existing reducer receipts without a sidecar require an explicit receipt hash.
This verifies file identity and structure, never a physical qualification.
"""
    path = Path(path)
    if path.is_dir():
        path /= "reduction.json"
    elif path.name == "channels.npz":
        path = path.with_name("reduction.json")
    if path.name != "reduction.json":
        raise ValueError("Select a reduction directory, reduction.json or channels.npz")
    raw = path.read_bytes()
    fingerprint = _sha(raw)
    sidecar = path.with_name("receipt.sha256")
    pinned = sidecar.read_text(encoding="ascii").strip() if sidecar.exists() else None
    if expected_receipt_sha256 is not None:
        if not isinstance(expected_receipt_sha256, str) or not _HEX.fullmatch(expected_receipt_sha256):
            raise ValueError("Expected receipt hash must be a lowercase SHA-256")
        if fingerprint != expected_receipt_sha256:
            raise ValueError("Recording receipt differs from expected SHA-256")
    if pinned is not None and pinned != fingerprint:
        raise ValueError("Recording receipt differs from receipt.sha256")
    if pinned is None and expected_receipt_sha256 is None:
        raise ValueError("Provide the expected receipt SHA-256 for a recording without receipt.sha256")
    receipt = _json(raw)
    if not isinstance(receipt, dict) or not isinstance(receipt.get("plan"), dict) or receipt.get("data") != "channels.npz":
        raise ValueError("Invalid canonical recording receipt")
    payload = path.with_name("channels.npz").read_bytes()
    if receipt.get("sha256") != _sha(payload):
        raise ValueError("Recording channels differ from receipt SHA-256")
    try:
        with np.load(io.BytesIO(payload), allow_pickle=False) as archive:
            if len(archive.files) != len(set(archive.files)):
                raise ValueError("Duplicate recording channels")
            arrays = {key: archive[key] for key in archive.files}
    except (OSError, EOFError, TypeError, zipfile.BadZipFile) as error:
        raise ValueError("Invalid recording channel archive") from error
    _validate_arrays(arrays)
    if receipt.get("channels") != list(arrays) or receipt.get("units") != {key: CHANNEL_UNITS[key] for key in arrays}:
        raise ValueError("Recording channel inventory or canonical units differ from receipt")
    quality = receipt.get("quality")
    if (type(receipt.get("recordingValid")) is not bool or not isinstance(quality, dict)
            or not isinstance(quality.get("flags"), list) or not all(isinstance(flag, str) for flag in quality["flags"])
            or receipt["recordingValid"] != (not quality["flags"])):
        raise ValueError("Invalid recording quality declaration")
    if receipt.get("plan", {}).get("protocol") == "recording.externalImport/v1":
        mapping = _mapping(receipt.get("mapping"))
        source = receipt.get("source")
        clock = receipt.get("timeBase")
        if not isinstance(source, dict) or not isinstance(clock, dict):
            raise ValueError("Missing imported recording source or clock metadata")
        if (receipt["plan"].get("mappingSha256") != _sha(_encoded(mapping))
                or receipt.get("association") != mapping["association"] or receipt.get("associationKind") != "declared_target"
                or receipt.get("coordinates") != CANONICAL_COORDINATES or receipt.get("provenance") != mapping["provenance"]
                or receipt.get("qualificationStatus") != "not_qualified"
                or receipt.get("numericalAcceptance") != "unscored"
                or receipt["plan"].get("sourceSha256") != source.get("sha256")
                or source.get("format") != mapping["format"]
                or clock.get("unit") != "s" or clock.get("sourceField") != mapping["time"]["field"]
                or clock.get("sourceUnit") != mapping["time"]["unit"]
                or clock.get("anchorTopic") != mapping.get("topic")
                or list(arrays) != ["t", *mapping["channels"]]
                or arrays["t"][0] != 0):
            raise ValueError("Imported recording metadata differs from its pinned mapping")
        _decimal(clock.get("origin"), "Recorded timestamp origin")
    return receipt, arrays


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["recording.importTelemetry"])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        receipt = import_recording(args.source, args.mapping, args.output)
        print(json.dumps(dict(receipt=str(args.output / "reduction.json"),
                              receiptSha256=_sha((args.output / "reduction.json").read_bytes()),
                              channels=receipt["channels"], qualificationStatus=receipt["qualificationStatus"]), allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps(dict(error=str(error)), allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
