"""Named vehicle scenario criteria shared by the scorer and the job planner."""
import math


def matches_variant(observed, expected, vehicle_id):
    """Compare a runtime observation with the requested device on this instance."""
    if not isinstance(observed, dict) or not isinstance(expected, dict):
        return False
    ratio = expected.get("effectiveRatio")
    fields = ("revision", "deviceId", "runtimeDevice") if "runtimeDevice" in expected else ("revision", "deviceId")
    return (type(vehicle_id) is int and vehicle_id > 0 and
            type(observed.get("vehicleId")) is int and observed["vehicleId"] == vehicle_id and
            type(ratio) in (float, int) and math.isfinite(ratio) and
            type(observed.get("effectiveRatio")) in (float, int) and observed["effectiveRatio"] == ratio and
            all(isinstance(expected.get(key), str) and expected[key] and observed.get(key) == expected[key]
                for key in fields))


ACCELERATION = {
    "20kmh_within_20s": {"channel": "forward_speed", "unit": "km/h", "minimum": 20,
                          "startSeconds": 4, "endSeconds": 24},
    "straight_lateral_drift": {"metric": "peak_uncommanded_lateral_m", "unit": "m", "maximum": 0.5},
    "straight_heading": {"metric": "peak_uncommanded_yaw_deg", "unit": "deg", "maximum": 5.0},
}

SETTLE = {
    "settled": {"metric": "settled_relative_speed_m_s", "unit": "m/s", "below": 0.15,
                "tailSeconds": 5, "percentile": 95},
    "stays_upright": {"channel": "up_z", "unit": "1", "above": 0.65},
    "low_drift": {"channel": "speed", "unit": "m/s", "below": 0.25},
}

SCENARIO_LIMITS = {"acceleration": ACCELERATION, "settle": SETTLE}
