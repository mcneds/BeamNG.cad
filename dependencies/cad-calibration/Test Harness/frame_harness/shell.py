"""Elastic faceted midsurface reference with MITC3+ assumed shear.

Each CAD triangle has a constant director. The internal tilt is condensed
locally. The drilling constraint follows the in-plane spin, so a rigid
body rotation has no drilling energy. This is a small-strain reference.
"""
import numpy as np
from scipy.sparse import coo_matrix


_GRADIENT = np.array([[-1., -1.], [1., 0.], [0., 1.]])
_GAUSS, _WEIGHTS = np.polynomial.legendre.leggauss(3)
_GAUSS = (_GAUSS+1)/2
_WEIGHTS /= 2
_QUADRATURE = [(u, (1-u)*v, a*b*(1-u)) for u, a in zip(_GAUSS, _WEIGHTS) for v, b in zip(_GAUSS, _WEIGHTS)]
_DRILLING_SCALE = 1e-4
_D = 1/10000


def shapes(r, s):
    linear = np.array([1-r-s, r, s])
    bubble = 27*r*s*(1-r-s)
    bubble_gradient = 27*np.array([s*(1-2*r-s), r*(1-r-2*s)])
    return linear, np.append(linear-bubble/3, bubble), np.vstack((_GRADIENT-bubble_gradient/3, bubble_gradient))


def shear_coefficients(jacobian, tilt_x, tilt_y):
    # Lee, Lee & Bathe (2014), equations (15)-(17) and Table 1.
    # These rows use engineering shear with the two natural in-plane directions.
    def at(r, s):
        _, h, _ = shapes(r, s)
        shear = np.zeros((2, 20))
        shear[:, [2, 8, 14]] = _GRADIENT.T
        shear[:, tilt_x] = -jacobian[1, :, None]*h
        shear[:, tilt_y] = jacobian[0, :, None]*h
        return shear

    a, b, c = at(1/6, 2/3), at(2/3, 1/6), at(1/6, 1/6)
    constant = np.vstack((2*b[0]-b[1]+c[0]+c[1], 2*a[1]-a[0]+c[0]+c[1]))/3
    d, e, f = at(1/3+_D, 1/3-2*_D), at(1/3-2*_D, 1/3+_D), at(1/3+_D, 1/3+_D)
    twist = (f[0]-d[0]-f[1]+e[1])/3
    return constant, twist


def facet_matrix(triangle, young, poisson, thickness):
    _, first, second = triangle-triangle[0]
    e1 = first/np.linalg.norm(first)
    normal = np.cross(first, second)
    twice_area = np.linalg.norm(normal)
    if twice_area <= 1e-14:
        raise ValueError('Degenerate formed-shell triangle')
    normal /= twice_area
    axes = np.vstack((e1, np.cross(normal, e1), normal))
    jacobian = axes[:2] @ np.column_stack((first, second))
    inverse = np.linalg.inv(jacobian)
    gradient = _GRADIENT @ inverse

    ux, uy = [0, 6, 12], [1, 7, 13]
    tilt_x, tilt_y = [3, 9, 15, 18], [4, 10, 16, 19]
    drilling = [5, 11, 17]
    membrane = np.zeros((3, 20))
    membrane[0, ux] = membrane[2, uy] = gradient[:, 0]
    membrane[1, uy] = membrane[2, ux] = gradient[:, 1]
    elastic = young/(1-poisson**2)*np.array([[1, poisson, 0], [poisson, 1, 0], [0, 0, (1-poisson)/2]])
    matrix = thickness*twice_area/2*(membrane.T @ elastic @ membrane)
    shear_modulus = young/(2*(1+poisson))
    shear_constant, shear_twist = shear_coefficients(jacobian, tilt_x, tilt_y)
    for r, s, weight in _QUADRATURE:
        linear, _, df = shapes(r, s)
        dx, dy = (df @ inverse).T
        bending = np.zeros((3, 20))
        bending[0, tilt_y] = dx
        bending[1, tilt_x] = -dy
        bending[2, tilt_y] = dy
        bending[2, tilt_x] = -dx
        shear = inverse.T @ (shear_constant+np.array([3*s-1, 1-3*r])[:, None]*shear_twist)
        spin = np.zeros(20)
        spin[ux] = gradient[:, 1]/2
        spin[uy] = -gradient[:, 0]/2
        spin[drilling] = linear
        matrix += weight*twice_area*(thickness**3/12*(bending.T @ elastic @ bending)
                                    + thickness*shear_modulus*(5/6*(shear.T @ shear)+_DRILLING_SCALE*np.outer(spin, spin)))

    transform = np.kron(np.eye(6), axes)
    condensed = matrix[:18, :18]-matrix[:18, 18:] @ np.linalg.solve(matrix[18:, 18:], matrix[18:, :18])
    return transform.T @ ((condensed+condensed.T)/2) @ transform


def stiffness(points, faces, young, poisson, thickness):
    points, faces = np.asarray(points), np.asarray(faces)
    local = np.array([facet_matrix(points[face], young, poisson, thickness) for face in faces])
    dofs = (6*faces[:, :, None]+np.arange(6)).reshape(-1, 18)
    return coo_matrix((local.ravel(), (np.repeat(dofs, 18, axis=1).ravel(), np.tile(dofs, (1, 18)).ravel())),
                      shape=(6*len(points), 6*len(points))).tocsc()


def tube_mapping(point, elements, positions):
    from .membrane import tube_mapping as translation_mapping

    dofs, translations, fraction = translation_mapping(point, elements, positions, np.eye(3), return_station=True)
    zero, identity = np.zeros((3, 3)), np.eye(3)
    rotation = np.column_stack((zero, (1-fraction)*identity, zero, fraction*identity))
    return dofs, np.vstack((translations, rotation))
