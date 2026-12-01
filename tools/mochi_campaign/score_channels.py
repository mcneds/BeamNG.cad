"""List the scored vehicle response channels for each frozen maneuver family."""
CORNERS = ('FL', 'FR', 'RL', 'RR')


def channels(family):
    if family == 'steering':
        return ['speed_m_s', 'lateral_m', 'yaw_rate_deg_s', 'roll_deg']
    if family in ('propulsion', 'braking'):
        return ['speed_m_s', 'pitch_deg']
    keys = ['speed_m_s', 'roll_deg', 'pitch_deg']
    if family == 'holdout':
        keys += ['lateral_m', 'yaw_rate_deg_s']
    return keys + [f'{c}_{s}' for s in ('wheel_travel_mm', 'normal_load_N') for c in CORNERS]
