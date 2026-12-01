"""Measure and fit how the original fixture loads divide across front-bay cuts."""
import numpy as np
from scipy.sparse import bmat, coo_matrix, csc_matrix
from scipy.sparse.linalg import splu

from distributed_rail_fit import spring_columns
from frame_harness import membrane, shell
from frame_harness.member_stiffness import rigid_map
from frame_load_path import edge, table
from frame_port_compare import cad_port_maps


FRONT_BAY_CUTS_M = (.12, .36, .56)
BRANCHES = ('negative_x_lower', 'negative_x_upper', 'positive_x_lower', 'positive_x_upper')
MOMENT_ARM_M = .35


def branch_weights(points):
    """Share loads smoothly between rail quadrants at the actual crossing."""
    right = np.clip(.5 + points[..., 0] / .12, 0., 1.)
    upper = np.clip((points[..., 2] - .12) / .22, 0., 1.)
    return np.stack(((1. - right) * (1. - upper), (1. - right) * upper,
                     right * (1. - upper), right * upper), axis=-1)


def crossings(points, cut):
    start, end = points[:-1], points[1:]
    use = (start[:, 1] < cut) != (end[:, 1] < cut)
    if not np.any(use):
        return np.empty((0, 3))
    a, b = start[use], end[use]
    return a + ((cut - a[:, 1]) / (b[:, 1] - a[:, 1]))[:, None] * (b - a)


def wrench_map(points, cut, stride):
    basis = rigid_map(points - [0., cut, 0.]).reshape(len(points), 3, 6)
    if stride == 6:
        rotation = np.broadcast_to(np.eye(6)[3:], basis.shape)
        basis = np.concatenate((basis, rotation), axis=1)
    return basis.transpose(2, 0, 1)


def native_flux(keys, positions, names, columns=None):
    """One cut-wrench column per unit spring force in the native tangent."""
    if columns is None:
        columns = spring_columns(keys, positions, names)
    index = {n: i for i, n in enumerate(names)}
    flux = np.zeros((len(FRONT_BAY_CUTS_M), len(BRANCHES), 6, len(keys)))
    for i, (_, ends) in enumerate(keys):
        xyz = np.array([positions[n] for n in ends])
        y = xyz[:, 1]
        if y.max() < FRONT_BAY_CUTS_M[0] or y.min() >= FRONT_BAY_CUTS_M[-1]:
            continue
        local = (3 * np.array([index[n] for n in ends])[:, None] + np.arange(3)).ravel()
        force = columns[local, i].toarray().reshape(-1, 3)
        for c, cut in enumerate(FRONT_BAY_CUTS_M):
            at = crossings(xyz, cut)
            if not len(at):
                continue
            before = y < cut
            wrench = np.einsum('cij,ij->c', wrench_map(xyz[before], cut, 3), force[before])
            flux[c, :, :, i] = np.outer(branch_weights(at).mean(axis=0), wrench)
    return flux.reshape(-1, len(keys)), columns


def native_operator(part, positions, names):
    keys = [('axial', edge(r[:2])) for r in table(part, 'beams')]
    keys.extend(('angular', tuple(r[:4])) for r in table(part, 'torsionbars'))
    rates = []
    precompressed = []
    for r in table(part, 'beams'):
        rate = r[-1]['beamSpring']
        ratio = r[-1].get('beamPrecompression', 1.)
        rates.append(rate * ratio)
        if ratio != 1.:
            precompressed.append((edge(r[:2]), rate * (1. - ratio)))
    rates.extend(r[-1]['spring'] for r in table(part, 'torsionbars'))
    flux, B = native_flux(keys, positions, names)
    result = np.asarray(B @ (flux * rates).T).T.copy()
    index = {n: i for i, n in enumerate(names)}
    full = result.reshape(len(FRONT_BAY_CUTS_M), len(BRANCHES), 6, -1)
    for (a, b), rate in precompressed:
        xyz = np.array([positions[a], positions[b]])
        for c, cut in enumerate(FRONT_BAY_CUTS_M):
            at = crossings(xyz, cut)
            if not len(at):
                continue
            front, back = (a, b) if xyz[0, 1] < cut else (b, a)
            shape = branch_weights(at)[0, :, None, None] * wrench_map(
                np.array([positions[front]]), cut, 3)[:, 0, :] * rate
            full[c, :, :, 3 * index[front]:3 * index[front] + 3] += shape
            full[c, :, :, 3 * index[back]:3 * index[back] + 3] -= shape
    return result, {('axial', p) for p, _ in precompressed}


def cad_tube_operator(frame):
    xyz = frame['positions']
    n = len(xyz) * 6
    out = np.zeros((len(FRONT_BAY_CUTS_M), len(BRANCHES), 6, n))
    for element in frame['elements']:
        ids = element['dofs']
        transform = element['transform']
        K = transform.T @ element['local'] @ transform
        points = xyz[[element['a'], element['b']]]
        for c, cut in enumerate(FRONT_BAY_CUTS_M):
            at = crossings(points, cut)
            if not len(at):
                continue
            before = points[:, 1] < cut
            mask = np.repeat(before, 6)
            force = wrench_map(points[before], cut, 6).reshape(6, -1) @ K[mask]
            out[c][..., ids] += branch_weights(at)[0, :, None, None] * force
    return out.reshape(-1, n)


class CadPanelSections:
    """Recover sheet-facet and weld-transfer resultants before condensation."""

    def __init__(self, frame):
        self.xyz = frame['positions']
        size = (len(FRONT_BAY_CUTS_M) * len(BRANCHES) * 6, len(self.xyz) * 6)
        self.sheet = np.zeros(size)
        self.weld = np.zeros(size)

    @classmethod
    def attach(cls, frame):
        frame['section_panels'] = cls(frame)
        return frame['section_panels']

    def __call__(self, panel, properties, K, stride, tube_dofs, tied, ties, free, solution):
        xyz = np.asarray(panel['xyz'])
        faces = np.asarray(panel['faces'])
        take = faces[(((xyz[faces, 1].min(axis=1)[:, None] < FRONT_BAY_CUTS_M)
                       & (xyz[faces, 1].max(axis=1)[:, None] >= FRONT_BAY_CUTS_M)).any(axis=1))]
        if stride == 2:
            uv = np.asarray(panel['uv'])
            axes = np.asarray(panel['axes'])
        per_cut = len(BRANCHES) * 6
        count = len(FRONT_BAY_CUTS_M) * per_cut

        def sheet_basis(points, cut):
            basis = wrench_map(points, cut, stride)
            return basis if stride == 6 else basis @ axes.T

        rows, columns, values = [], [], []
        for face in take:
            polygon = xyz[face]
            if stride == 6:
                local = shell.facet_matrix(polygon, *properties)
            else:
                local = membrane.stiffness(uv[face], [[0, 1, 2]], *properties).toarray()
            dofs = (stride * face[:, None] + np.arange(stride)).ravel()
            for c, cut in enumerate(FRONT_BAY_CUTS_M):
                at = crossings(polygon[[0, 1, 2, 0]], cut)
                if not len(at):
                    continue
                before = polygon[:, 1] < cut
                first = sheet_basis(polygon[before], cut).reshape(6, -1)
                force = first @ local[np.repeat(before, stride)]
                by_branch = branch_weights(at).mean(axis=0)[:, None, None] * force
                rows.extend(np.repeat(np.arange(c * per_cut, (c + 1) * per_cut), len(dofs)))
                columns.extend(np.tile(dofs, per_cut))
                values.extend(by_branch.ravel())
        sheet = coo_matrix((values, (rows, columns)), shape=(count, K.shape[0])).tocsc()

        # Transport the weld reaction from its physical vertex to the tube
        # coordinates. The correction only acts when the mapping crosses a cut.
        at_weld = xyz[tied[::stride] // stride]
        weld_weights = branch_weights(at_weld)
        correction = np.zeros((count, len(tied)))
        for c, cut in enumerate(FRONT_BAY_CUTS_M):
            tube_fore = wrench_map(self.xyz, cut, 6) * (self.xyz[:, 1] < cut)[None, :, None]
            tube_fore = tube_fore.reshape(6, -1)[:, tube_dofs]
            panel_fore = sheet_basis(at_weld, cut) * (at_weld[:, 1] < cut)[None, :, None]
            mapped = (ties @ tube_fore.T).T.reshape(panel_fore.shape)
            correction[c * per_cut:(c + 1) * per_cut] = ((mapped - panel_fore)[None]
                                                         * weld_weights.T[:, None, :, None]).reshape(per_cut, -1)
        correction[abs(correction) < 1.e-12] = 0.
        weld = csc_matrix(correction) @ K[tied, :]

        def recover(operator):
            result = operator[:, tied] @ ties
            if solution is not None:
                result -= operator[:, free] @ solution
            return result

        self.sheet[:, tube_dofs] += recover(sheet)
        self.weld[:, tube_dofs] += recover(weld)


def cad_fixture(frame, spec, stages):
    ports = cad_port_maps(frame, spec['rest'], True)
    pins = csc_matrix(np.vstack([ports[n] for n in spec['supports']]))
    K = csc_matrix(frame['matrix'])
    F = np.column_stack([sum(ports[n].T @ f for n, f in r['forces'].items()) for r in stages])
    solution = splu(bmat([[K, pins.T], [pins, None]], format='csc')).solve(
        np.vstack((F, np.zeros((pins.shape[0], len(stages))))))
    U = solution[:K.shape[0]]
    return U, K @ U


def cut_balance(operator, displacement, applied, xyz, stride):
    measured = (operator @ displacement).reshape(len(FRONT_BAY_CUTS_M), len(BRANCHES), 6, -1)
    total = measured.sum(axis=1)
    expected = []
    for cut in FRONT_BAY_CUTS_M:
        fore = xyz[:, 1] < cut
        expected.append(wrench_map(xyz[fore], cut, stride).reshape(6, -1) @ applied[np.repeat(fore, stride)])
    residual = float(np.max(abs(total - expected)))
    if residual > 1.e-4:
        raise ValueError(f'Section resultants violate cut equilibrium by {residual:.6g} N or Nm')
    return measured, residual


class SectionTransfer:
    """Residual and exact adjoint gradient for branch resultants."""

    def __init__(self, base, flux, target, training_free, beam_columns, groups, delta):
        self.B = beam_columns[training_free]
        self.groups = groups
        self.delta = delta
        self.target = self.contrast(target)
        scale = np.maximum(np.sqrt(np.mean(self.target**2, axis=(1, 2), keepdims=True)), 22.)
        self.normalizer = np.broadcast_to(scale, self.target.shape).reshape(-1, target.shape[-1])
        self.target = self.target.reshape(-1, target.shape[-1]) / self.normalizer
        self.base = self.contrast(base).reshape(base.shape)[:, training_free]
        self.flux = self.contrast(flux).reshape(flux.shape)

    @staticmethod
    def contrast(values):
        view = values.reshape(len(FRONT_BAY_CUTS_M), len(BRANCHES), 6, -1).copy()
        view -= view.mean(axis=1, keepdims=True)
        view[:, :, 3:] /= MOMENT_ARM_M
        return view

    def objective(self, factor, U, x):
        rate_change = self.delta * x[self.groups]
        strain = self.B.T @ U
        prediction = self.base @ U + self.flux @ (rate_change[:, None] * strain)
        error = prediction / self.normalizer - self.target
        weight = error / (error.size * self.normalizer)
        flux_weight = self.flux.T @ weight
        load = self.base.T @ weight + self.B @ (rate_change[:, None] * flux_weight)
        adjoint = factor.solve(load)
        slope = np.sum((flux_weight - self.B.T @ adjoint) * strain, axis=1) * self.delta
        return .5 * np.mean(error**2), np.bincount(self.groups, weights=slope, minlength=len(x))
