"""Cross-check a powered turn against the CAD double wishbones at measured hub travel."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'dependencies/cad-calibration/Test Harness'))
from frame_harness.vehicle_motion import angles, angle_error, compare


INBOARD = ('lower_inner_front', 'lower_inner_rear', 'upper_inner_front', 'upper_inner_rear', 'tie_inner')
OUTBOARD = ('lower_ball', 'lower_ball', 'upper_ball', 'upper_ball', 'tie_outer')


def solve(points, anchors, travel, previous, *, tie_extension_m=0.):
    """Recover a rigid upright from five original link lengths and a hub height."""
    hub = points['hub']
    offsets = np.array([points[name] - hub for name in OUTBOARD])
    original_inboard = np.array([points[name] for name in INBOARD])
    lengths = np.linalg.norm(offsets + hub - original_inboard, axis=1)
    lengths[-1] += tie_extension_m
    if not np.isfinite(lengths[-1]) or lengths[-1] <= 0:
        raise ValueError('Tie length must be positive and finite')

    def residual(state):
        moved = Rotation.from_rotvec(state[:3]).apply(offsets) + hub + state[3:]
        return np.r_[np.linalg.norm(moved - anchors, axis=1) - lengths, state[5] - travel]

    initial = previous if np.linalg.norm(previous) >= 1e-6 else np.zeros(6)
    fit = least_squares(residual, initial, xtol=1e-12, ftol=1e-12, gtol=1e-12)
    if not fit.success or np.max(np.abs(fit.fun)) > 1e-7 or np.linalg.matrix_rank(fit.jac, tol=1e-7) < 6:
        raise ValueError('Five link distances and hub height do not resolve a unique local upright pose')
    axis = points['hub_axis'] - hub
    fitted_axis = Rotation.from_rotvec(fit.x[:3]).apply(axis * np.sign(axis[0]))
    return fit.x, angles(fitted_axis)


def diagnose(run):
    def read(name):
        return json.loads((run / name).read_bytes())

    manifest, job, end, motion = map(read, ('build_manifest.json', 'job.json', 'completion.json', 'motion_diagnostics.json'))
    if (end['status'] != 'completed' or job['id'] != end['job_id'] or job['id'] != motion['job_id']
            or job['scenario'] not in ('left_turn', 'right_turn') or not job.get('powered_turn')):
        raise ValueError('A completed and identity-matched powered-turn recording is required')
    if (not motion['samples'] or motion['samples'][0]['t'] > .6
            or abs(end['simulated_seconds'] - job['duration']) > .06
            or job['duration'] - motion['samples'][-1]['t'] > .6):
        raise ValueError('Incomplete powered-turn recording')
    definition = manifest['template_definition']
    if definition['templates']['front_suspension'] != 'double_wishbone' or definition['steering']['kind'] != 'translating_rack':
        raise ValueError('Requires front double wishbones with a translating rack')
    comparison = compare(manifest, motion, job['scenario'])
    rack_axis = np.asarray(definition['steering']['axis'])
    rows = []
    for corner in ('FL', 'FR'):
        points = {k: np.asarray(v, dtype=float) for k, v in definition['hardpoints'][corner].items()}
        previous = {}
        for sample in comparison['samples']:
            if sample['t'] < 4:
                continue
            wheel = sample['corners'][corner]
            if not wheel['reachable']:
                raise ValueError(f"{corner} is outside the CAD linkage path at {sample['t']} s")
            design = np.array([points[k] for k in INBOARD])
            design[-1] += rack_axis * wheel['actuator_extension_m']
            measured = np.array([wheel['actual'][k] for k in INBOARD])
            actual_angles = [wheel['actual_camber_deg'], wheel['actual_toe_deg']]
            row = dict(corner=corner, time_s=sample['t'], actual_deg=actual_angles)
            for mode in ('design', 'rack', 'pickups', 'both'):
                anchors = design.copy()
                if mode in ('rack', 'both'):
                    anchors[-1] = measured[-1]
                if mode in ('pickups', 'both'):
                    anchors[:4] = measured[:4]
                previous[mode], predicted = solve(points, anchors, wheel['travel_m'], previous.get(mode, np.zeros(6)))
                if mode == 'design':
                    existing = [wheel['ideal_camber_deg'], wheel['ideal_toe_deg']]
                    if np.max(np.abs(angle_error(predicted, existing))) > .001:
                        raise ValueError(f"{corner} reference solvers disagree at {sample['t']} s")
                row[mode] = dict(predicted_deg=predicted.tolist(), error_deg=angle_error(actual_angles, predicted).tolist())
            rows.append(row)
    inputs = ('build_manifest.json', 'job.json', 'completion.json', 'motion_diagnostics.json')
    return dict(job_id=job['id'], scope='Kinematic substitution at measured travel. Angles are [camber, toe].',
                sha256={name: hashlib.sha256((run / name).read_bytes()).hexdigest() for name in inputs}, samples=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = diagnose(args.run)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
