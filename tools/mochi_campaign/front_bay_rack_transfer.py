"""Derive original-fixture rack wrenches from the declared mounted component."""
import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigh, solve_triangular

from distributed_rail_fit import fixtures
from frame_harness.build import node_table
from frame_harness.member_stiffness import rigid_map
from frame_load_path import edge, table
from frame_port_compare import cad_port_maps
from front_bay_section_transfer import cad_fixture
from rail_step_bound import frame_budget


WRENCH_LABELS = ('lateral', 'fore_aft', 'vertical', 'moment_about_x', 'moment_about_y', 'moment_about_z')


def declared_rack_loads(sealed, manifest, fixture, names):
    """Transmit six independent wrenches through the sealed rack mount springs."""
    points = {n: np.asarray(row['position']) for n, row in node_table(sealed).items()}
    rates = {edge(row[:2]): row[-1] for row in table(sealed, 'beams')}
    fixed = manifest['fixed_attachment_contract'][manifest['steering_contract']['component']]
    name_map = {n: i for i, n in enumerate(names)}
    reference = next(row['sites'] for row in fixture['test_cases'] if row['id'] == 'rack_lateral')
    origin = np.mean([points[n] for n in reference], axis=0)
    tangent = np.zeros((6, 6))
    projections = []
    for constraint in fixed['constraints']:
        child = constraint['node'].replace(manifest['model'] + '__', 'mochi_pickup_test__', 1)
        motion = rigid_map((points[child] - origin)[None, :])
        for parent in constraint['selected_parents']:
            n = parent.replace(manifest['model'] + '__', 'mochi_pickup_test__', 1)
            row = rates[edge((child, n))]
            if n not in name_map or n in fixture['supports'] or row.get('beamPrecompression', 1.) != 1.:
                raise ValueError('The declared rack spring does not match the original fixture')
            direction = points[child] - points[n]
            direction /= np.linalg.norm(direction)
            leverage = direction @ motion
            k = row['beamSpring']
            tangent += k * np.outer(leverage, leverage)
            projections.append((n, direction, k * leverage))
    target = np.diag([250.] * 3 + [87.5] * 3)
    displacements = np.linalg.solve(tangent, target)
    forces = np.zeros((3 * len(names), 6))
    applied = {}
    for n, direction, projection in projections:
        applied.setdefault(n, np.zeros((3, 6)))
        applied[n] += np.outer(direction, projection @ displacements)
    wrench = rigid_map(np.array([points[n] for n in applied]) - origin).T @ np.vstack(list(applied.values()))
    error = float(np.max(abs(wrench - target)))
    if error > 1.e-7:
        raise ValueError('The declared rack forces do not reproduce the requested wrench')
    for n, f in applied.items():
        i = 3 * name_map[n]
        forces[i:i + 3] = f
    stages = [dict(forces={n: f[:, i] for n, f in applied.items()}) for i in range(len(WRENCH_LABELS))]
    fixture = dict(fixture, rest=fixture['rest'] | {n: points[n] for n in applied})
    fastener = np.repeat(['__mount_fastener_' in n for n in names], 3)
    info = dict(rack_nodes=sorted(applied), spring_rows=len(projections), wrench_error=error,
                force_scale_n=250., torque_scale_nm=87.5, components=WRENCH_LABELS,
                fastener_force_norm_n=np.linalg.norm(forces[fastener], axis=0).tolist())
    return forces, fixture, stages, info


def rack_cad_work(cad, fixture, stages):
    u, applied = cad_fixture(cad, fixture, stages)
    # cad_fixture returns the tangent load including support reactions. Their
    # work vanishes at the fixed supports, so the force work is unchanged.
    work = applied.T @ u
    if not np.allclose(work, work.T, rtol=1.e-7, atol=1.e-9) or np.linalg.eigvalsh(work)[0] <= 0.:
        raise ValueError('The original rack compliance is nonreciprocal or indefinite')
    return .5 * (work + work.T)


def rack_cad_reactions(cad, fixture, stages):
    _, tangent_load = cad_fixture(cad, fixture, stages)
    ports = cad_port_maps(cad, fixture['rest'], True)
    supports = np.vstack([ports[n] for n in fixture['supports']])
    applied = np.column_stack([sum(ports[n].T @ value for n, value in s['forces'].items()) for s in stages])
    reaction_load = tangent_load - applied
    reaction = np.linalg.solve(supports @ supports.T, supports @ reaction_load)
    if np.max(abs(supports.T @ reaction - reaction_load)) > 1.e-4:
        raise ValueError('The CAD rack support reactions do not balance the specified loads')
    return reaction


def attainable_rack_work(assembled, names, forces, fixture, target):
    """Respect the lower force-work bound set by the assembled step cap."""
    stiffness, ordered, exterior_step, _ = frame_budget(assembled, set(names), retain_frame_damping=True)
    order = {name: i for i, name in enumerate(names)}
    remap = [3 * order[n] + axis for n in ordered for axis in range(3)]
    free = fixtures(fixture, ordered)[0]
    applied = forces[remap][free]
    displacement = cho_solve(cho_factor(stiffness[np.ix_(free, free)]), applied)
    work = applied.T @ displacement
    lower = np.linalg.cholesky(target)
    scaled = solve_triangular(lower, .5 * (work + work.T), lower=True)
    scaled = solve_triangular(lower, scaled.T, lower=True).T
    eigen, vectors = eigh(.5 * (scaled + scaled.T))
    lifted = lower @ vectors
    result = (lifted * np.maximum(1., eigen)) @ lifted.T
    metadata = dict(exterior_step=exterior_step, work_floor=work.tolist(), generalized_floor=eigen.tolist())
    return .5 * (result + result.T), metadata


def add_longitudinal_rail_loads(forces, fixture, stages, names, points, reference, include_lateral=False):
    """Measure rack-to-rail cross work through geometrically matched pairs."""
    bands = {}
    for band in reference['bands']:
        port = band['chosen']
        if port is None:
            raise ValueError('An original rail band lacks a measured native load station')
        n = port['native_node']
        if (n not in names or n in fixture['supports'] or port['distance_m'] > port['max_distance_m']
                or not np.array_equal(points[n], port['native_position_m'])):
            raise ValueError('A longitudinal load port differs from the measured rail station')
        bands.setdefault(tuple(band['band_m']), {})[band['side']] = n
    additional, labels, extra_positions = [], [], {}
    directions = [('longitudinal', 1)]
    if include_lateral:
        directions.append(('lateral', 0))
    for low, high in sorted(bands):
        pair = bands[low, high]
        if set(pair) != {-1, 1} or pair[-1] == pair[1]:
            raise ValueError('Each original rail band needs two measured longitudinal stations')
        for direction, axis in directions:
            indexes = [3 * names.index(pair[s]) + axis for s in (-1, 1)]
            force_axis = 125. * np.eye(3)[axis]
            for label, signs in (('common', (1., 1.)), ('differential', (-1., 1.))):
                column = np.zeros(len(forces))
                column[indexes] = np.asarray(signs) * 125.
                force = {pair[side]: force_axis * sign for side, sign in zip((-1, 1), signs)}
                additional.append(column)
                stages.append(dict(forces=force))
                labels.append(f'{direction}_{low:g}_{high:g}_{label}')
        extra_positions.update({n: points[n] for n in pair.values()})
    fixture = dict(fixture, rest=fixture['rest'] | extra_positions)
    return np.column_stack((forces, *additional)), fixture, WRENCH_LABELS + tuple(labels)


class RackTransfer:
    def __init__(self, forces, target, offset, fore_aft_emphasis, pivot_loads=False):
        self.scale = np.sqrt(np.diag(target))
        scale_work = np.outer(self.scale, self.scale)
        self.load = forces / self.scale
        self.offset = offset / scale_work
        self.target = target / scale_work
        weights = np.ones(len(self.scale))
        weights[1] = fore_aft_emphasis
        if pivot_loads:
            weights[-2:] = np.sqrt(fore_aft_emphasis)
        self.weights = np.outer(weights, weights) / weights.sum()**2

    def evaluate(self, factor, columns):
        u = factor.solve(self.load)
        work = self.load.T @ u + self.offset
        residual = .5 * (work + work.T) - self.target
        weighted = self.weights * residual
        strain = columns.T @ u
        derivative = -np.sum((strain @ weighted) * strain, axis=1)
        return float(.5 * np.sum(weighted * residual)), derivative, work


def add_lower_pivot_loads(forces, fixture, stages, names, labels):
    """Measure reciprocal work between the declared rack and original lower pivots."""
    pivot_ids = ('FL_lower_lateral_+1', 'FR_lower_lateral_+1')
    levels = {stage['id']: stage for stage in fixture['levels']}
    _, pivot_forces, _, used = fixtures(dict(fixture, levels=[levels[n] for n in pivot_ids]), names)
    return np.column_stack((forces, pivot_forces)), [*stages, *used], (*labels, *pivot_ids)


class RackSupportTransfer:
    """Fit the reaction distribution at the unchanged original supports."""

    def __init__(self, forces, target, free, fixed):
        self.free = free
        self.fixed = fixed
        self.scale = np.linalg.norm(target, axis=0)
        if np.any(self.scale <= 0.):
            raise ValueError('The CAD rack load has a zero support reaction')
        self.forces = forces / self.scale
        self.target = target / self.scale

    def evaluate(self, K, factor, columns):
        free, fixed = self.free, self.fixed
        u = factor.solve(self.forces[free])
        support = K[fixed][:, free]
        reaction = support @ u - self.forces[fixed]
        error = reaction - self.target
        normalized = error / error.shape[1]
        dual = factor.solve(support.T @ normalized)
        strain = columns[free].T @ u
        gradient = np.sum((columns[fixed].T @ normalized - columns[free].T @ dual) * strain, axis=1)
        return float(.5 * np.sum(error * normalized)), gradient, reaction * self.scale
