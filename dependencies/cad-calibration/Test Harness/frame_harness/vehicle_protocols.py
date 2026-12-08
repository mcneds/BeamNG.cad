"""Named vehicle scenario criteria shared by the scorer and the job planner."""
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
