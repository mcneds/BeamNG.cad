"""Compare elastic fixture responses before and after making one chassis bay rigid.

Inputs are a completed vehicle manifest and a JSON object with a 'fixtures' map.
Each fixture supplies fixed_nodes, load_vectors and optionally cad_compliance_m_n.
Names may be local to the model. Loads must have the same normalization as the
CAD comparison. The chassis tangent uses the calibrated pipeline's axial and
torsion-bar terms. It excludes suspension, contact, damping and plastic damage.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import cho_factor, cho_solve, null_space

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'beamng.cad/FramePipeline'),
                str(ROOT / 'dependencies/cad-calibration/Test Harness')]
from frame_support_reduction import stiffness, table
from vehicle_calibration import local_name


def rigid_mapping(positions, cut):
    """Map a shared translation and rotation to every node ahead of the cut."""
    points = np.asarray(positions)
    selected = points[:, 1] < cut
    count = int(selected.sum())
    if count < 3 or count == len(points):
        raise ValueError('The selected bay needs three noncollinear nodes and an adjoining frame')
    offsets = points[selected] - points[selected].mean(axis=0)
    if np.linalg.matrix_rank(offsets) < 2:
        raise ValueError('The selected bay nodes are collinear')
    aft_dofs = 3 * (len(points) - count)
    mapping = np.zeros((3 * len(points), aft_dofs + 6))
    aft = front = 0
    for index, inside in enumerate(selected):
        rows = slice(3 * index, 3 * index + 3)
        if inside:
            mapping[rows, aft_dofs:aft_dofs + 3] = np.eye(3)
            mapping[rows, -3:] = np.cross(np.eye(3), offsets[front]).T
            front += 1
        else:
            mapping[rows, aft:aft + 3] = np.eye(3)
            aft += 3
    return mapping


def solve_fixtures(matrix, mapping, node_indices, fixtures):
    reduced = mapping.T @ (matrix @ mapping)
    groups = defaultdict(list)
    for label, case in fixtures.items():
        fixes = tuple(sorted(node_indices[n] for n in case['fixed_nodes']))
        groups[fixes].append((label, case))
    result = {}
    for fixed, cases in groups.items():
        pins = [3 * i + axis for i in fixed for axis in range(3)]
        basis = null_space(mapping[pins])
        system = basis.T @ reduced @ basis
        try:
            factor = cho_factor((system + system.T) / 2, lower=True)
        except np.linalg.LinAlgError as error:
            raise ValueError(f'Unrestrained chassis motion in fixture {cases[0][0]}') from error
        transform = mapping @ basis
        for label, case in cases:
            load = np.zeros(mapping.shape[0])
            for node, vector in case['load_vectors'].items():
                i = node_indices[node]
                load[3 * i:3 * i + 3] = np.asarray(vector, dtype=float).reshape(3)
            if not np.isfinite(load).all() or not np.any(load):
                raise ValueError('Expected a finite nonzero fixture load for ' + label)
            rhs = transform.T @ load
            result[label] = float(rhs @ cho_solve(factor, rhs))
    return result


def compare(manifest_path, fixture_path, cut):
    manifest = json.loads(manifest_path.read_bytes())
    model = manifest['model']
    candidates = [name for name in manifest['files'] if name.endswith('/' + model + '.jbeam')]
    if len(candidates) != 1:
        raise ValueError('Expected one primary vehicle JBeam in the manifest')
    name = candidates[0]
    raw = (manifest_path.parent / name).read_bytes()
    if sha256(raw).hexdigest() != manifest['files'][name]:
        raise ValueError('Vehicle JBeam differs from its manifest')
    part = json.loads(raw)[model]
    ids = set(manifest['chassis_nodes'])
    positions = {n: np.array(manifest['nodes'][n]['position']) for n in ids}
    beams = {}
    for row in table(part, 'beams'):
        if set(row[:2]) <= ids:
            pair = tuple(sorted(row[:2]))
            if pair in beams:
                raise ValueError('The chassis tangent model requires unique beam pairs')
            beams[pair] = row[-1]
    bars = [r for r in table(part, 'torsionbars') if set(r[:4]) <= ids]
    matrix, indices = stiffness(beams, bars, positions)
    ordered = sorted(indices, key=indices.get)
    lookup = indices | {local_name(n, model): i for n, i in indices.items()}
    fixtures = json.loads(fixture_path.read_bytes())['fixtures']
    if not fixtures:
        raise ValueError('At least one fixture is required')
    baseline = solve_fixtures(matrix, np.eye(matrix.shape[0]), lookup, fixtures)
    mapping = rigid_mapping([positions[n] for n in ordered], cut)
    rigid = solve_fixtures(matrix, mapping, lookup, fixtures)
    rows = {}
    for label, before in baseline.items():
        after = rigid[label]
        if before <= 0 or after > before * (1 + 1e-7):
            raise ValueError('Locking the bay increased compliance for ' + label)
        rows[label] = dict(baseline_work=before, rigid_bay_work=after,
                           fraction_retained=after / before)
        if 'cad_compliance_m_n' in fixtures[label]:
            target = fixtures[label]['cad_compliance_m_n']
            if not np.isfinite(target) or target <= 0:
                raise ValueError('Invalid CAD compliance for ' + label)
            rows[label].update(baseline_over_cad=before / target, rigid_bay_over_cad=after / target)
    return dict(model=model, jbeam_sha256=manifest['files'][name], cut_y_m=cut, cases=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('fixtures', type=Path)
    parser.add_argument('--cut-y-m', required=True, type=float)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    report = compare(args.manifest, args.fixtures, args.cut_y_m)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
