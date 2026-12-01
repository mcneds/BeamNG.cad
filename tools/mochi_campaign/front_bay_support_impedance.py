"""Compare elastic support reactions for prescribed original support motion."""
import numpy as np
from scipy.linalg import eigh, null_space, solve_triangular
from scipy.sparse import bmat, csc_matrix
from scipy.sparse.linalg import splu

from frame_harness.member_stiffness import rigid_map
from frame_port_compare import cad_port_maps
from rail_step_bound import frame_budget


def support_coordinates(fixture, names):
    fixed = np.array([3 * names.index(n) + axis for n in fixture['supports'] for axis in range(3)])
    free = np.setdiff1d(np.arange(3 * len(names)), fixed)
    return free, fixed


def support_work(K, factor, free, fixed, basis):
    motion = -factor.solve(K[free][:, fixed] @ basis)
    reaction = K[fixed][:, fixed] @ basis + K[fixed][:, free] @ motion
    work = basis.T @ reaction
    return .5 * (work + work.T), motion


def original_support_target(cad, full, names, fixture):
    points = {n: fixture['rest'][n] for n in fixture['supports']}
    xyz = np.asarray(list(points.values()))
    basis = null_space(rigid_map(xyz - xyz.mean(axis=0)).T)
    ports = csc_matrix(np.vstack(list(cad_port_maps(cad, points, True).values())))
    stiffness = csc_matrix(cad['matrix'])
    system = splu(bmat([[stiffness, ports.T], [ports, None]], format='csc'))
    reaction = system.solve(np.vstack((np.zeros((stiffness.shape[0], basis.shape[1])), basis)))[stiffness.shape[0]:]
    raw = -basis.T @ reaction
    reference = .5 * (raw + raw.T)
    cap, ordered, _, _ = frame_budget(full, set(names), retain_frame_damping=True)
    cap = csc_matrix(cap)
    free, fixed = support_coordinates(fixture, ordered)
    attainable, _ = support_work(cap, splu(cap[free][:, free].tocsc()), free, fixed, basis)
    root = np.linalg.cholesky(reference)
    scaled = solve_triangular(root, attainable, lower=True)
    scaled = solve_triangular(root, scaled.T, lower=True).T
    values, vectors = eigh(.5 * (scaled + scaled.T))
    if values[0] <= 0.:
        raise ValueError('The original support-work bound is not positive')
    lifted = root @ vectors
    target = (lifted * np.minimum(values, 1.)) @ lifted.T
    return basis, target, dict(cad=reference.tolist(), cap=attainable.tolist(), target=target.tolist(),
                               support_basis=basis.tolist(), ceiling_relative_to_cad=values.tolist())


class SupportImpedance:
    def __init__(self, basis, target, free, fixed):
        self.basis = solve_triangular(np.linalg.cholesky(target), basis.T, lower=True).T
        self.free = free
        self.fixed = fixed

    def evaluate(self, K, factor, columns):
        work, motion = support_work(K, factor, self.free, self.fixed, self.basis)
        value, mode = eigh(work)
        if value[0] <= 0.:
            raise ValueError('Original support impedance has an indefinite elastic direction')
        stress = columns[self.free].T @ motion + columns[self.fixed].T @ self.basis
        residual = np.log(value)
        change = np.mean((stress @ mode)**2 * (residual / value)[None, :], axis=1)
        return float(.5 * np.mean(residual**2)), change, work
