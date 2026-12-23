"""Compare loaded suspension pickup positions in two native chassis-shape recordings."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import zipfile

import numpy as np


def read_recording(archive, directory):
    parameters = json.loads((directory / 'parameters.json').read_bytes())
    completion = json.loads((directory / 'completion.json').read_bytes())
    if completion.get('status') != 'completed' or completion.get('job_id') != parameters['id']:
        raise ValueError(f'Incomplete or mismatched native recording in {directory}')
    if hashlib.sha256(archive.read_bytes()).hexdigest() != parameters['zip_sha256']:
        raise ValueError(f'The staged archive for {directory} differs from {archive}')
    model = parameters['model']
    with zipfile.ZipFile(archive) as vehicle:
        part = json.loads(vehicle.read(f'vehicles/{model}/{model}.jbeam'))[model]
    prefix = model + '__'
    rest = {row[0][len(prefix):]: np.array(row[1:4]) for row in part['nodes'][1:]
            if isinstance(row, list) and row[0].startswith(prefix)}
    snapshot = json.loads((directory / 'shape.json').read_bytes())['after']
    live = {key[len(prefix):]: np.array(point) for key, point in snapshot.items() if key.startswith(prefix)}
    return parameters, rest, live


def aligned_displacements(rest, live, datum):
    reference = np.array([rest[key] for key in datum])
    measured = np.array([live[key] for key in datum])
    measured_center = measured.mean(axis=0)
    reference_center = reference.mean(axis=0)
    covariance = (measured - measured_center).T @ (reference - reference_center)
    u, singular, vt = np.linalg.svd(covariance)
    if singular[1] <= singular[0] * 1.e-8 or singular[0] == 0:
        raise ValueError('The chassis reference stations must span at least a plane')
    correction = np.diag([1., 1., np.sign(np.linalg.det(u @ vt))])
    rotation = u @ correction @ vt
    return {name: (point - measured_center) @ rotation - (rest[name] - reference_center)
            for name, point in live.items() if name.startswith('mount_')}


def compare(previous, candidate, datum, tolerance):
    pa, rest_a, live_a = previous
    pb, rest_b, live_b = candidate
    for field in ('config', 'mode', 'duration', 'spawn_z'):
        if pa[field] != pb[field]:
            raise ValueError(f'The recordings have different {field}')
    a = aligned_displacements(rest_a, live_a, datum)
    b = aligned_displacements(rest_b, live_b, datum)
    if set(a) != set(b):
        raise ValueError('The recordings contain different sets of suspension pickups')
    results = []
    for corner in ('FL', 'FR', 'RL', 'RR'):
        nodes = sorted(n for n in a if n.startswith(f'mount_{corner}_'))
        if len(nodes) < 2:
            raise ValueError(f'Fewer than two pickups recorded at {corner}')
        for first, second in itertools.combinations(nodes, 2):
            old = 1000 * np.linalg.norm(a[first] - a[second])
            new = 1000 * np.linalg.norm(b[first] - b[second])
            results.append(dict(corner=corner, pair=[first, second], previous_mm=old,
                                candidate_mm=new, increase_mm=new-old, passed=bool(new <= old + tolerance)))
    return dict(passed=all(row['passed'] for row in results), tolerance_mm=tolerance, pairs=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference_zip', type=Path)
    parser.add_argument('reference_recording', type=Path)
    parser.add_argument('candidate_zip', type=Path)
    parser.add_argument('candidate_recording', type=Path)
    parser.add_argument('--datum', nargs='+', required=True, help='Matching chassis node suffixes for rigid alignment')
    parser.add_argument('--tolerance-mm', type=float, required=True, help='Allowed increase in each pair displacement')
    options = parser.parse_args()
    if len(set(options.datum)) < 3 or not np.isfinite(options.tolerance_mm) or options.tolerance_mm < 0:
        parser.error('Supply three distinct reference stations and a finite, nonnegative tolerance')
    output = compare(read_recording(options.reference_zip, options.reference_recording),
                     read_recording(options.candidate_zip, options.candidate_recording),
                     options.datum, options.tolerance_mm)
    print(json.dumps(output, indent=2, allow_nan=False))
    raise SystemExit(0 if output['passed'] else 1)

