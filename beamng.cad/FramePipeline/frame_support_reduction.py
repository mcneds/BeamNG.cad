"""Screen removable frame-side fastener supports against sealed load cases."""
from collections import defaultdict
from copy import deepcopy
from itertools import combinations, pairwise

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu
from frame_harness.build import beam_table, node_table
from frame_harness.torsion import gradient

from vehicle_calibration import local_name


def edge(nodes):
    return tuple(sorted(nodes))


def table(part, section):
    return (row for row in part.get(section, [])[1:] if isinstance(row, list))


def protected_edges(part, mounts):
    protected = {edge(pair) for mount in mounts for pair in mount['edges']}
    for row in table(part, 'controller'):
        if row[0] == 'cadSkin':
            protected.update(edge(pair) for region in row[1]['regions'] for pair in combinations(region['nodes'], 2))
    for bar in table(part, 'torsionbars'):
        protected.update(edge(pair) for pair in pairwise(bar[:4]))
    for triangle in table(part, 'triangles'):
        protected.update(edge(pair) for pair in combinations(triangle[:3], 2))
    for group in part.get('cadConstraintGroups', {}).values():
        protected.update(edge(pair) for pair in group.get('beams', []))
    return protected


def stiffness(beams, bars, positions):
    names = {name: index for index, name in enumerate(sorted(positions))}
    rows, cols, values = [], [], []

    def add(nodes, vector, spring):
        indices = [3*names[name]+axis for name in nodes for axis in range(3)]
        rows.extend(np.repeat(indices, len(indices)))
        cols.extend(indices*len(indices))
        values.extend((spring*np.outer(vector, vector)).ravel())

    for pair, options in beams.items():
        a, b = pair
        direction = positions[b]-positions[a]
        direction /= np.linalg.norm(direction)
        ratio = options.get('beamPrecompression', 1)
        spring = options['beamSpring']
        add(pair, np.r_[-direction, direction], spring*ratio)
        if ratio != 1:
            for axis in np.eye(3):
                add(pair, np.r_[-axis, axis], spring*(1-ratio))
    for bar in bars:
        nodes = bar[:4]
        add(nodes, gradient(np.array([positions[n] for n in nodes])).ravel(), bar[-1]['spring'])
    dimension = len(names)*3
    return coo_matrix((values, (rows, cols)), shape=(dimension, dimension)).tocsc(), names


def compliance(matrix, names, reference, namespace, witness=False):
    by_label = {local_name(name, namespace): index for name, index in names.items()}
    groups = defaultdict(list)
    for label in reference['reference_cases']:
        case = reference['fixtures'][label]
        fixed = sorted(by_label[local_name(n, namespace)] for n in case['fixed_nodes'])
        groups[tuple(fixed)].append((label, case))
    result, displacements = {}, []
    for fixed, cases in groups.items():
        free = np.setdiff1d(np.arange(matrix.shape[0]), [3*i+axis for i in fixed for axis in range(3)])
        try:
            factor = splu(matrix[free][:, free])
        except RuntimeError as error:
            raise ValueError('Frame support reduction produced a singular load case: '+cases[0][0]) from error
        loads = np.zeros((matrix.shape[0], len(cases)))
        for col, (_, case) in enumerate(cases):
            for name, vector in case['load_vectors'].items():
                offset = by_label[local_name(name, namespace)]*3
                loads[offset:offset+3, col] = vector
        rhs = loads[free]
        solved = factor.solve(rhs)
        for (label, _), amount in zip(cases, np.sum(rhs*solved, axis=0)):
            if not np.isfinite(amount) or amount <= 0:
                raise ValueError('Invalid frame support compliance: '+label)
            result[label] = float(amount)
        if witness:
            full = np.zeros_like(loads)
            full[free] = solved
            displacements.append(full.reshape(-1, 3, len(cases)))
    if witness:
        return result, np.concatenate(displacements, axis=2)
    return result


def apply(part, manifest, reference, count):
    from frame_harness.progress import emit
    from rigid_bracing import budget_connections

    namespace = manifest['model']
    frame = set(manifest['chassis_nodes'])
    nodes = node_table(part)
    positions = {name: np.asarray(nodes[name]['position']) for name in frame}
    mounts = manifest['mounts']
    locators = {n for mount in mounts for pair in mount['edges'] for n in pair if n in frame}
    internal = {n for n in frame-locators if not local_name(n, namespace).startswith('sh')}
    links = {}
    for row in table(part, 'beams'):
        if set(row[:2]) <= frame:
            pair = edge(row[:2])
            if pair in links:
                raise ValueError('Frame support reduction requires unique chassis beam endpoints: '+str(pair))
            links[pair] = row[-1]
    protected = protected_edges(part, mounts)
    candidates = ({edge((anchor, node)) for anchor in locators for node in internal} & links.keys()) - protected
    candidates = {pair for pair in candidates if not links[pair].get('breakGroup')
                  and links[pair].get('beamPrecompression', 1) == 1
                  and links[pair].get('beamType', '|NORMAL') == '|NORMAL'}
    if len(candidates) < count:
        raise ValueError(f'Only {len(candidates)} eligible frame support links for {count} removals')
    angular = [row for row in table(part, 'torsionbars') if set(row[:4]) <= frame]
    emit('Screen frame fastener supports', completed=0, total=2)
    matrix, names = stiffness(links, angular, positions)
    baseline, response = compliance(matrix, names, reference, namespace, witness=True)
    if 'flex' not in baseline or 'torsion' not in baseline:
        raise ValueError('Frame support reduction needs sealed flex and torsion load cases')
    bolt_cases = [label for label in baseline if label.startswith('mount_support_fastener')]
    if len(bolt_cases) != 3*len(mounts):
        raise ValueError('Frame support reduction needs three sealed load cases per fastener')
    # Keep the reference case order in the sum, as in the validated study.
    scales = np.asarray(list(baseline.values()))

    def rank(pair):
        a, b = pair
        direction = positions[b]-positions[a]
        length = np.linalg.norm(direction)
        direction /= length
        strain = direction@(response[names[b]]-response[names[a]])
        energy = links[pair]['beamSpring']*strain**2/scales
        return ((float(energy.max())+.08*float(energy.sum()))/(length+.1),
                tuple(local_name(n, namespace) for n in pair))

    removed = set(sorted(candidates, key=rank)[:count])
    matrix, names = stiffness({pair: options for pair, options in links.items() if pair not in removed},
                              angular, positions)
    emit('Screen frame fastener supports', completed=1, total=2)
    reduced = compliance(matrix, names, reference, namespace)
    change = {label: 100*(reduced[label]/value-1) for label, value in baseline.items()}
    for label in ['flex', 'torsion', *bolt_cases]:
        limit = .1 if label in ('flex', 'torsion') else .5
        if abs(change[label]) > limit:
            raise ValueError(f'Frame support reduction changed {label} compliance by {change[label]:.3g}% (limit {limit}%)')
    before = len(beam_table(part))
    remaining = [row for row in part['beams'] if not isinstance(row, list) or edge(row[:2]) not in removed]
    checked = deepcopy(part | {'beams': remaining})
    coupled = []
    for group in checked.get('cadConstraintGroups', {}).values():
        for section, pairs in group.items():
            for pair in pairs:
                match = [row[-1] for row in table(checked, section) if edge(row[:2]) == edge(pair)]
                if len(match) != 1:
                    raise ValueError('Frame support reduction changed an assembled constraint group')
                coupled.extend(match)
    budget = budget_connections(checked, nodes, coupled)
    if checked != part | {'beams': remaining} or budget['final_step_eigenvalue'] > 3.2:
        raise ValueError('Frame support reduction exceeds the assembled timestep budget without refitting')
    part['beams'] = remaining
    after = len(beam_table(part))
    if before-after != count:
        raise ValueError('Frame support reduction did not remove exactly the requested links')
    manifest.update(explicit_beams=after, connection_budget=budget)
    emit('Screen frame fastener supports', completed=2, total=2)
    return dict(authored_before=before, authored_after=after, eligible_links=len(candidates),
                removed_pairs=sorted(removed), compliance_change_pct=change, connection_budget=budget)
