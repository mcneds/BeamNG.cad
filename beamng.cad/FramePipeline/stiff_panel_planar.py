"""Collision midsurfaces and positive mass nodes for an explicitly stiff flat sheet."""

from collections import Counter, defaultdict
import math

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import hstack, identity
from scipy.spatial import Delaunay, QhullError


def _edge_counts(faces):
    return Counter(tuple(sorted((int(a), int(b)))) for face in faces
                   for a, b in zip(face, np.roll(face, -1)))


def _index_point(points, p):
    for i, existing in enumerate(points):
        if np.linalg.norm(existing - p) <= 1e-7:
            return i
    points.append(p.copy())
    return len(points) - 1


def _rings(faces):
    adjacent = defaultdict(set)
    for (a, b), count in _edge_counts(faces).items():
        if count > 2:
            raise ValueError('Stiff panel CAD surface has a nonmanifold edge')
        if count == 1:
            adjacent[a].add(b)
            adjacent[b].add(a)
    if not adjacent or any(len(neighbors) != 2 for neighbors in adjacent.values()):
        raise ValueError('Stiff panel requires separate closed CAD outline loops')
    remaining = set(adjacent)
    result = []
    while remaining:
        first = min(remaining)
        ring = [first]
        previous = None
        current = first
        while True:
            following = min(adjacent[current] - {previous})
            if following == first:
                break
            ring.append(following)
            previous, current = current, following
        remaining.difference_update(ring)
        result.append(np.array(ring))
    return result


def _simplify(points, tolerance):
    """Bound the distance of the entire original outline to each retained chord."""
    ids = list(range(len(points)))
    maximum_error = 0.
    while len(ids) > 3:
        choices = []
        for i in range(len(ids)):
            a, b = ids[i - 1], ids[(i + 1) % len(ids)]
            arc = np.arange(a, b + 1) if b > a else np.r_[np.arange(a, len(points)), np.arange(b + 1)]
            delta = points[arc] - points[a]
            chord = points[b] - points[a]
            t = np.clip(delta @ chord / (chord @ chord), 0., 1.)
            error = float(np.linalg.norm(delta - t[:, None] * chord, axis=1).max())
            if error <= tolerance:
                choices.append((error, i))
        if not choices:
            break
        error, index = min(choices)
        maximum_error = max(maximum_error, error)
        ids.pop(index)
    return ids, maximum_error


def _inside(uv, triangles):
    a = triangles[:, 1] - triangles[:, 0]
    b = triangles[:, 2] - triangles[:, 0]
    p = uv - triangles[:, 0]
    def cross(s, t):
        return s[:, 0] * t[:, 1] - s[:, 1] * t[:, 0]
    det = cross(a, b)
    u, v = cross(p, b) / det, cross(a, p) / det
    return bool(np.any((u >= -1e-8) & (v >= -1e-8) & (u + v <= 1 + 1e-8)))


def _source_patches(faces):
    parent = list(range(len(faces)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    by_edge = {}
    for i, face in enumerate(faces):
        for edge in _edge_counts([face]):
            if edge in by_edge:
                parent[root(i)] = root(by_edge[edge])
            else:
                by_edge[edge] = i
    groups = defaultdict(list)
    for i in range(len(faces)):
        groups[root(i)].append(i)
    return list(groups.values())


def _mesh(points, axes, center, rings, patches):
    xy = (points - center) @ axes.T
    faces = []
    first_ring = 0
    for source, normal, count in patches:
        boundaries = [xy[ring] for ring in rings[first_ring:first_ring+count]]
        first_ring += count
        indices = np.array([i for i, q in enumerate(xy) if _inside(q, source)])
        for face in indices[Delaunay(xy[indices]).simplices]:
            # A Delaunay triangulation is a planar subdivision. Select the
            # filled side of every outer/hole ring and verify every constrained
            # segment below. This also admits a bounded chord replacing a
            # concave CAD arc without joining islands or bridging a CAD hole.
            x, y = np.mean(xy[face], axis=0)
            crossings = 0
            for ring in boundaries:
                following = np.roll(ring, -1, axis=0)
                mask = (ring[:, 1] > y) != (following[:, 1] > y)
                a, b = ring[mask], following[mask]
                intercept = a[:, 0] + (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / (b[:, 1] - a[:, 1])
                crossings += np.count_nonzero(intercept > x)
            if crossings % 2:
                a, b, c = points[face]
                faces.append(face if np.cross(b-a, c-a) @ normal > 0 else face[[0, 2, 1]])
    faces = np.asarray(faces, dtype=int)
    if len(faces) == 0 or len(set(faces.ravel())) != len(points):
        raise ValueError('Collision triangulation omitted a requested CAD point')
    expected = set()
    for ring in rings:
        for a, b in zip(ring, np.roll(ring, -1)):
            chord = xy[b] - xy[a]
            t = (xy - xy[a]) @ chord / (chord @ chord)
            distance = np.linalg.norm(xy - xy[a] - t[:, None]*chord, axis=1)
            on_edge = np.flatnonzero((t > 0) & (t < 1) & (distance <= 1e-9))
            chain = [a, *[i for i in on_edge[np.argsort(t[on_edge])] if i not in (a, b)], b]
            expected.update(tuple(sorted((first, second))) for first, second in zip(chain, chain[1:]))
    actual = {e for e, n in _edge_counts(faces).items() if n == 1}
    if actual != expected:
        raise ValueError('Collision triangulation changed the CAD outline or an opening')
    return faces


def _subdivide_cad(points, faces, extra_indices, axes, center):
    """Insert exact bolt/mass sites into a constrained original triangulation."""
    xy = (points - center) @ axes.T
    faces = list(map(list, faces))
    for i in extra_indices:
        updated = []
        used = False
        for face in faces:
            q = xy[face]
            matrix = np.column_stack((q[1] - q[0], q[2] - q[0]))
            v, w = np.linalg.solve(matrix, xy[i] - q[0])
            bary = np.array([1 - v - w, v, w])
            if bary.min() < -1e-9:
                updated.append(face)
                continue
            used = True
            for j in range(3):
                if bary[j - 1] > 1e-9:
                    updated.append([face[j], face[(j + 1) % 3], i])
        if not used:
            raise ValueError('No original CAD facet contains the requested stiff panel point')
        faces = updated
    return np.asarray(faces, dtype=int)


def _fit(points, moments, axes):
    """Exact projected CAD covariance avoids fitting the roundoff of a near-plane."""
    mass, center, inertia = moments
    xy = (points - center) @ axes.T
    covariance = (np.eye(3) * np.trace(inertia) / 2 - inertia) / mass
    cov = axes @ covariance @ axes.T
    scale = np.sqrt(np.diag(cov))
    if np.any(scale <= 0):
        return None
    uv = xy / scale
    n = len(uv)
    a = np.array([np.ones(n), *uv.T, uv[:, 0]**2, uv[:, 0]*uv[:, 1], uv[:, 1]**2])
    target = [1, 0, 0, 1, cov[0, 1]/np.prod(scale), 1]
    equations = np.column_stack((a, np.zeros(len(a))))
    lower = hstack((-identity(n, format='csr'), np.ones((n, 1))), format='csr')
    result = linprog(np.r_[np.zeros(n), -1], A_eq=equations, b_eq=target,
                     A_ub=lower, b_ub=np.zeros(n),
                     bounds=(0, None), method='highs')
    if not result.success or result.x[-1] <= 0:
        return None
    # Many positive fits have this floor. Among them, avoid concentrating the
    # remaining mass on a single skin vertex.
    floor = result.x[-1]
    balanced = linprog(np.r_[np.zeros(n), 1], A_eq=equations, b_eq=target,
                       A_ub=-lower, b_ub=np.zeros(n),
                       bounds=[(.99 * floor, 1)] * n + [(floor, 1)], method='highs')
    weights = (balanced.x if balanced.success else result.x)[:-1] * mass
    actual_center = weights @ points / weights.sum()
    r = points - actual_center
    tensor = np.eye(3) * np.sum(weights * np.sum(r*r, axis=1)) - (r.T * weights) @ r
    error = float(np.linalg.norm(tensor - inertia) / np.linalg.norm(inertia))
    center_error = np.linalg.norm(actual_center - center)
    if center_error > 1e-6 or error > .01:
        return None
    report = dict(accepted=True, target_mass_kg=float(mass), actual_mass_kg=float(weights.sum()),
                  target_center_m=center.tolist(), actual_center_m=actual_center.tolist(),
                  center_error_m=float(center_error), target_inertia_kg_m2=inertia.tolist(),
                  actual_inertia_kg_m2=tensor.tolist(), inertia_relative_error=error,
                  minimum_node_mass_kg=float(weights.min()),
                  allocation_method='positive planar masses fitted to projected CAD covariance and centre')
    return weights, report


def _mass_samples(moments, axes):
    mass, center, inertia = moments
    cov = axes @ ((np.eye(3) * np.trace(inertia) / 2 - inertia) / mass) @ axes.T
    values, directions = np.linalg.eigh(cov)
    yield np.empty((0, 3))
    yield np.asarray([center])
    # Small quadrature layouts cover the measured principal spread. Every
    # candidate is checked against the actual sheet and full three-axis tensor.
    for count in (2, 3, 4):
        for radius in (.4, .7, 1.):
            for rotation in range(4):
                angle = (np.arange(count) + rotation/4) * 2 * math.pi / count
                uv = np.column_stack((np.cos(angle), np.sin(angle))) * np.sqrt(2 * values)
                yield center + radius * uv @ directions.T @ axes


def surface(triangles, anchors, moments, tolerance_m):
    """Return CAD collision nodes, oriented faces, ordered mount indices, masses, fit and review.

    Anchors may be empty during preview. Input anchors carry CAD-space Position
    values already expressed in vehicle coordinates. Off-plane attachment points
    belong to the formed-surface path.
    """
    triangles = np.asarray(triangles, dtype=float)
    if not np.isfinite(tolerance_m) or tolerance_m < 0:
        raise ValueError('Invalid stiff panel outline tolerance')
    if triangles.ndim != 3 or triangles.shape[1:] != (3, 3) or not len(triangles) or not np.all(np.isfinite(triangles)):
        raise ValueError('Stiff panel requires finite CAD triangles')
    vertices, inv = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    cad_faces = inv.reshape(-1, 3)
    center = vertices.mean(axis=0)
    _, _, basis = np.linalg.svd(vertices - center, full_matrices=False)
    axes = basis[:2]
    xyz = vertices[cad_faces]
    area_normals = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    area = np.linalg.norm(area_normals, axis=1)
    valid = area > 1e-14
    cad_faces = cad_faces[valid]
    if not len(cad_faces) or np.ptp((vertices - center) @ basis[2]) > 1e-6:
        raise ValueError('This component needs a formed collision surface')
    projected = (vertices[cad_faces] - center) @ axes.T
    groups = _source_patches(cad_faces)
    patches = []
    rings = []
    for group in groups:
        outlines = _rings(cad_faces[group])
        normal = area_normals[valid][group[np.argmax(area[valid][group])]]
        patches.append((projected[group], normal, len(outlines)))
        rings.extend(outlines)
    anchor_points = np.asarray([a['Position'] if isinstance(a, dict) else a for a in anchors],
                               dtype=float).reshape(-1, 3)
    if not np.all(np.isfinite(anchor_points)):
        raise ValueError('Stiff panel mounts require finite CAD coordinates')
    if any(np.linalg.norm(a - b) <= 1e-7 for i, a in enumerate(anchor_points) for b in anchor_points[:i]):
        raise ValueError('Two stiff panel mounts occupy the same CAD point')
    if len(anchor_points) and np.max(np.abs((anchor_points - center) @ basis[2])) > 1e-6:
        raise ValueError('This attachment lies outside the planar collision sheet')
    if any(not _inside((p - center) @ axes.T, projected) for p in anchor_points):
        raise ValueError('This attachment lies outside the planar collision footprint')
    # Prefer bounded contour reduction; an untriangulable concave candidate
    # gets another chance using the original contour. Holes and islands are
    # enforced by exact retained segment identities.
    for tolerance, reuse_mounts in ((tolerance_m, True), (tolerance_m, False), (0., False)):
        points = [p.copy() for p in anchor_points]
        boundaries = []
        errors = []
        for ring in rings:
            indices, error = _simplify(vertices[ring], tolerance)
            outline=[]
            shift=0.
            for point in vertices[ring[indices]]:
                if reuse_mounts and len(rings)==1 and len(anchor_points):
                    distances=np.linalg.norm(anchor_points-point,axis=1)
                    nearest=int(distances.argmin())
                    if nearest not in outline and distances[nearest]+error<=tolerance:
                        outline.append(nearest)
                        shift=max(shift,float(distances[nearest]))
                        continue
                outline.append(_index_point(points,point))
            boundaries.append(outline)
            errors.append(error+shift)
        base = np.asarray(points)
        candidates = []
        for extra in _mass_samples(moments, axes):
            if any(not _inside((p - center) @ axes.T, projected) for p in extra):
                continue
            points[:] = list(base)
            for p in extra:
                _index_point(points, p)
            trial = np.asarray(points)
            fit = _fit(trial, moments, axes)
            if fit is not None:
                weights, report = fit
                candidates.append((weights.min(), trial, weights, report))
        floor=max((item[0] for item in candidates),default=0.)/2
        for _, trial, weights, report in sorted(candidates, key=lambda item: (item[0]<floor,len(item[1]),-item[0])):
            try:
                faces = _mesh(trial, axes, center, boundaries, patches)
            except (ValueError, QhullError):
                continue
            review = dict(cad_faces=len(cad_faces), boundary_loops=len(rings),
                          max_outline_error_m=max(errors), max_outline_tolerance_m=float(tolerance_m),
                          collision_nodes=len(trial), collision_triangles=len(faces))
            return trial, faces, list(range(len(anchors))), weights, report, review
    # Unconstrained Delaunay can omit a concave boundary segment even when all
    # its vertices are present. Start from the CAD faces themselves in that case.
    points = list(anchor_points)
    original = np.array([_index_point(points, p) for p in vertices])
    original_faces = original[cad_faces]
    for p in vertices[cad_faces].mean(axis=1):
        _index_point(points, p)
    trial = np.asarray(points)
    fit = _fit(trial, moments, axes)
    if fit is None:
        raise ValueError('Stiff panel could not retain the CAD outline, mounts and positive mass moments')
    extra = sorted(set(range(len(trial))) - set(original_faces.ravel()))
    faces = _subdivide_cad(trial, original_faces, extra, axes, center)
    weights, report = fit
    return trial, faces, list(range(len(anchors))), weights, report, dict(
        cad_faces=len(cad_faces), boundary_loops=len(rings), max_outline_error_m=0.,
        max_outline_tolerance_m=float(tolerance_m), collision_nodes=len(trial),
        collision_triangles=len(faces), original_cad_triangulation=True)
