"""Select CAD quadrature points that let a folded panel match all six inertia entries."""
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree

from frame_harness.calibration import fit_masses


def support(points, moments, meshes, thickness):
    mass, center, inertia = moments
    triangles = np.concatenate(meshes)
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    normals /= np.linalg.norm(normals, axis=1)[:, None]

    # Integrate quadratic mass moments with three positive barycentric samples
    # per triangle and two Gauss points through the specified thickness.
    samples = np.stack([triangles.sum(axis=1) / 6 + triangles[:, i] / 2 for i in range(3)], axis=1)
    offsets = normals * thickness / np.sqrt(12)
    sites = np.concatenate((samples + offsets[:, None], samples - offsets[:, None])).reshape(-1, 3)
    sites = sites[cKDTree(points).query(sites)[0] > 1e-7]

    pool = np.vstack((points, sites))
    span = np.max(np.ptp(pool, axis=0))
    x, y, z = ((pool - center) / span).T
    features = np.array([np.ones(len(pool)), x, y, z, y*y + z*z, x*x + z*z, x*x + y*y, -x*y, -x*z, -y*z])
    inertia_scale = mass * span**2
    target = np.r_[1, 0, 0, 0, np.diag(inertia) / inertia_scale,
                   inertia[0, 1] / inertia_scale, inertia[0, 2] / inertia_scale, inertia[1, 2] / inertia_scale]

    # The last variable maximizes the minimum mass fraction on existing CAD
    # collision and mount nodes. Each such node contributes just two nonzeros:
    # -fraction_i + floor <= 0. Optional quadrature sites have no floor.
    original = np.arange(len(points))
    rows = np.repeat(original, 2)
    cols = np.column_stack((original, np.full(len(points), len(pool)))).ravel()
    entries = np.tile([-1., 1.], len(points))
    floor_constraints = coo_matrix((entries, (rows, cols)), shape=(len(points), len(pool) + 1)).tocsr()
    result = linprog(np.r_[np.zeros(len(pool)), -1.],
                     A_eq=np.column_stack((features, np.zeros(len(target)))), b_eq=target,
                     A_ub=floor_constraints, b_ub=np.zeros(len(points)), bounds=(0, None), method='highs')
    if not result.success:
        raise ValueError(result.message)

    selected = np.flatnonzero(result.x[len(points):-1] > 1e-7)
    retained = np.vstack((points, sites[selected]))
    masses, fit = fit_masses(retained, *moments)
    if not fit['accepted'] or fit['inertia_relative_error'] > 1e-5:
        raise ValueError('Positive exact CAD quadrature mass allocation failed')
    return retained, masses, fit
