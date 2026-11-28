"""Trace an authored weld path over the original tessellated sheet and support."""
import numpy as np

from frame_harness.calibration import surface_distances
from frame_harness.cad import Body


SNAP_M = 1e-7
DISTANCE_STEP_M = .001


def clip_segment(start, end, triangles, tolerance, edge_snap):
    """Project a segment to each face and clip by its barycentric and gap bounds."""
    p, q, r = np.moveaxis(triangles, 1, 0)
    edge1, edge2 = q-p, r-p
    normals = np.cross(edge1, edge2)
    areas = np.linalg.norm(normals, axis=1)
    normals /= areas[:, None]
    transform = np.cross(edge2, normals)/areas[:, None]
    second = np.cross(normals, edge1)/areas[:, None]

    def inequalities(point):
        delta = point-p
        u = np.einsum('ij,ij->i', delta, transform)
        v = np.einsum('ij,ij->i', delta, second)
        gap = np.einsum('ij,ij->i', delta, normals)
        return np.column_stack((1-u-v, u, v, tolerance-gap, tolerance+gap))

    first = inequalities(start)
    slopes = inequalities(end)-first
    if edge_snap:
        lengths = np.linalg.norm(triangles-np.roll(triangles, -1, axis=1), axis=2)
        slack = edge_snap*lengths[:, [1, 2, 0]]/areas[:, None]
        # CAD edges are evaluated in double precision. An STL edge may differ
        # at float32 precision. Allow that drift along an edge, while clipping
        # a path that crosses the sheet boundary to the actual triangle.
        first[:, :3] += np.where(abs(slopes[:, :3]) <= slack, slack, 0.)
    with np.errstate(divide='ignore', invalid='ignore'):
        crosses = -first/slopes
    lower = np.maximum(0, np.max(np.where(slopes > 1e-12, crosses, -np.inf), axis=1))
    upper = np.minimum(1, np.min(np.where(slopes < -1e-12, crosses, np.inf), axis=1))
    invalid = np.any((abs(slopes) <= 1e-12) & (first < -1e-10), axis=1)
    return lower, upper, normals, (upper > lower+1e-10) & ~invalid


def snap_to_triangle(portions, triangle, normal, allowance):
    vectors = np.roll(triangle, -1, axis=0)-triangle
    covered = []
    for point in portions:
        delta = point-triangle
        on_face = np.cross(vectors, delta) @ normal
        if np.any(on_face < 0):
            lengths = (vectors*vectors).sum(axis=1)
            t = np.clip((delta*vectors).sum(axis=1)/lengths, 0, 1)
            edge_points = triangle+t[:, None]*vectors
            gaps = np.linalg.norm(edge_points-point, axis=1)
            nearest = np.argmin(gaps)
            if gaps[nearest] > allowance+1e-12:
                return None
            point = edge_points[nearest]
        covered.append(point)
    return covered


def triangle_segments(start, end, triangles, tolerance, edge_snap=0.):
    delta = end-start
    length = np.linalg.norm(delta)
    if length <= SNAP_M:
        raise ValueError('Two consecutive points on this weld are at the same location.')
    lo, hi = np.minimum(start, end)-tolerance, np.maximum(start, end)+tolerance
    nearby = np.flatnonzero(np.all(triangles.max(axis=1) >= lo, axis=1) & np.all(triangles.min(axis=1) <= hi, axis=1))
    if not len(nearby):
        yield start, end, False
        return
    lower, upper, normals, hits = clip_segment(start, end, triangles[nearby], tolerance, edge_snap)
    lower, upper, normals = lower[hits], upper[hits], normals[hits]
    faces = triangles[nearby[hits]]
    origins = faces[:, 0]
    events = np.unique(np.concatenate(([0., 1.], lower, upper)))
    for a, b in zip(events, events[1:]):
        if (b-a)*length <= SNAP_M:
            continue
        center = (a+b)/2
        candidates = np.flatnonzero((lower <= center) & (upper >= center))
        portions = start+np.array([a, b])[:, None]*delta
        errors = np.einsum('ij,ij->i', start+center*delta-origins[candidates], normals[candidates])
        for selected in candidates[np.argsort(abs(errors))]:
            normal, origin = normals[selected], origins[selected]
            projected = portions-((portions-origin) @ normal)[:, None]*normal
            if edge_snap:
                projected = snap_to_triangle(projected, faces[selected], normal, edge_snap)
            if projected is not None:
                yield projected[0], projected[1], True
                break
        else:
            yield portions[0], portions[1], False


def embed_point(point, points, faces):
    closest = np.argmin(np.linalg.norm(points-point, axis=1))
    if np.linalg.norm(points[closest]-point) <= SNAP_M:
        return int(closest), points, faces
    triangles = points[faces]
    nearby = np.flatnonzero(np.all(triangles.min(axis=1) <= point+SNAP_M, axis=1)
                            & np.all(triangles.max(axis=1) >= point-SNAP_M, axis=1))
    if not len(nearby):
        raise ValueError('This weld leaves the panel surface.')
    selected = triangles[nearby]
    a, b, c = np.moveaxis(selected, 1, 0)
    normals = np.cross(b-a, c-a)
    sizes = np.linalg.norm(normals, axis=1)
    d = point-a
    u = np.einsum('ij,ij->i', np.cross(d, c-a), normals)/sizes**2
    v = np.einsum('ij,ij->i', np.cross(b-a, d), normals)/sizes**2
    gap = np.einsum('ij,ij->i', d, normals)/sizes
    lengths = np.linalg.norm(selected-np.roll(selected, -1, axis=1), axis=2)
    edges = np.column_stack((u, v, 1-u-v))*sizes[:, None]/lengths[:, [2, 0, 1]]
    local = np.flatnonzero((abs(gap) <= SNAP_M) & (edges.min(axis=1) >= -SNAP_M))
    if not len(local):
        raise ValueError('A point on this weld could not be placed on the panel mesh.')
    index = len(points)
    kept = np.ones(len(faces), dtype=bool)
    added = []
    for i in local:
        face_index = nearby[i]
        face = faces[face_index]
        kept[face_index] = False
        for j, edge_distance in enumerate(edges[i, [1, 2, 0]]):
            if edge_distance > SNAP_M:
                added.append([face[j], face[(j+1) % 3], index])
    return index, np.vstack((points, point)), np.vstack((faces[kept], added))


def support_gap(start, end, support, tolerance, shifts):
    count = max(2, int(np.ceil(np.linalg.norm(end-start)/DISTANCE_STEP_M))+1)
    bounds = support.vertices.min(axis=0)-tolerance, support.vertices.max(axis=0)+tolerance
    samples = np.linspace(start, end, count)
    gaps = [verified_gap(samples+shift, support, tolerance) for shift in shifts
            if np.all(samples+shift >= bounds[0]) and np.all(samples+shift <= bounds[1])]
    return min(gaps, default=np.inf)


def verified_gap(samples, support, tolerance):
    triangles = support.vertices[support.faces]
    lo, hi = samples.min(axis=0)-tolerance, samples.max(axis=0)+tolerance
    nearby = np.all(triangles.max(axis=1) >= lo, axis=1) & np.all(triangles.min(axis=1) <= hi, axis=1)
    if not nearby.any():
        return np.inf
    region = Body(support.name, support.vertices, support.faces[nearby])
    distances = surface_distances(samples, region)
    largest = float(distances.max())
    if largest > tolerance:
        return largest
    left, right = samples[:-1], samples[1:]
    a, b = distances[:-1], distances[1:]
    while len(left):
        lengths = np.linalg.norm(right-left, axis=1)
        # Surface distance is 1-Lipschitz. An interval is supported when
        # the radius left by its two endpoint gaps covers its full length.
        undecided = lengths+a+b > 2*tolerance
        if not undecided.any():
            break
        if np.any(lengths[undecided] <= SNAP_M):
            return np.inf
        left, right, a, b = left[undecided], right[undecided], a[undecided], b[undecided]
        middle = (left+right)/2
        gap = surface_distances(middle, region)
        largest = max(largest, float(gap.max()))
        if largest > tolerance:
            return largest
        left, right = np.vstack((left, middle)), np.vstack((middle, right))
        a, b = np.hstack((a, gap)), np.hstack((gap, b))
    return largest


def sampled_gap(start, end, body, shifts):
    samples = np.array([start, (start+end)/2, end])
    return min(float(surface_distances(samples+shift, body).max()) for shift in shifts)


def embed_span(start, end, points, faces):
    a, points, faces = embed_point(start, points, faces)
    b, points, faces = embed_point(end, points, faces)
    path = [a]
    if a == b:
        return points, faces, path
    for _, q, on_panel in triangle_segments(points[a], points[b], points[faces], SNAP_M):
        if not on_panel:
            raise ValueError('This weld could not follow the panel surface.')
        c, points, faces = embed_point(q, points, faces)
        if c != path[-1]:
            path.append(c)
    return points, faces, path


def span_edges(points, faces, spans, issues, per_seam=None):
    edges = {tuple(sorted((a, b))) for face in faces for a, b in zip(face, np.roll(face, -1))}
    result = {}
    for a, b, owner, seam_index in spans:
        # A later seam may cross and subdivide an existing seam edge.
        if tuple(sorted((a, b))) in edges:
            path = [a, b]
        else:
            direction = points[b]-points[a]
            relative = points-points[a]
            fraction = relative @ direction/(direction @ direction)
            close = np.linalg.norm(relative-fraction[:, None]*direction, axis=1) <= SNAP_M
            interior = np.flatnonzero(close & (fraction > 0) & (fraction < 1))
            path = [a, *interior[np.argsort(fraction[interior])], b]
        for p, q in zip(path, path[1:]):
            key = tuple(sorted((int(p), int(q))))
            if key not in edges:
                issues.append('A reviewed weld could not be added to the panel mesh.')
                return list(result.values())
            if key in result and result[key][2] != owner:
                issues.append('Two welds assign the same part of the panel to different frame bodies.')
                return list(result.values())
            result[key] = [*key, owner]
            if per_seam is not None:
                per_seam[seam_index-1].setdefault(key, (int(p), int(q)))
    return list(result.values())


def preview_rows(seams, labels):
    rows = []
    for i, seam in enumerate(seams, 1):
        owner = seam.get('SupportBodyId') if isinstance(seam, dict) else None
        rows.append(dict(Index=i, Support=labels.get(owner, owner) or 'Unknown supporting body', MatchedLength=0.,
                         MissingLength=0., MatchedSpans=[], MissingSpans=[], RetainPaths=[]))
    return rows


def span_length(spans):
    return float(sum(np.linalg.norm(np.asarray(b)-a) for a, b in spans))


def retain_paths(points, spans):
    paths = []
    for a, b in spans:
        if paths and paths[-1][-1] == a:
            paths[-1].append(b)
        else:
            paths.append([a, b])
    return [points[path].tolist() for path in paths]


def insert_seams(points, faces, seams, bodies, labels, tolerance, shifts, issues, missing, report=None):
    supports = {body.name: body for body in bodies}
    original_triangles = points[faces]
    panel = Body('panel', points, faces)
    spans = []
    for i, seam in enumerate(seams, 1):
        name = f'Weld {i}'
        missing_start = len(missing)
        try:
            path = np.array(seam.get('Path') or [], dtype=float)
            support = supports.get(seam.get('SupportBodyId'))
            if path.ndim != 2 or path.shape[1] != 3 or len(path) < 2 or not np.isfinite(path).all():
                raise ValueError('Select connected panel edges in order or two different points.')
            if support is None:
                raise ValueError('Select a supporting body assigned to Frame.')
            outside_length = support_length = join_length = 0.
            panel_gap = frame_gap = 0.
            previous = None
            for start, end in zip(path, path[1:]):
                for p, q, on_panel in triangle_segments(start, end, original_triangles, tolerance, edge_snap=SNAP_M):
                    if previous is not None:
                        gap = np.linalg.norm(previous-p)
                        if gap > SNAP_M:
                            missing.append([previous.tolist(), p.tolist()])
                            join_length += gap
                    previous = q
                    if not on_panel:
                        outside_length += np.linalg.norm(q-p)
                        panel_gap = max(panel_gap, sampled_gap(p, q, panel, (np.zeros(3),)))
                        missing.append([p.tolist(), q.tolist()])
                        continue
                    gap = support_gap(p, q, support, tolerance, shifts)
                    if gap > tolerance:
                        support_length += np.linalg.norm(q-p)
                        measured = gap if np.isfinite(gap) else sampled_gap(p, q, support, shifts)
                        frame_gap = max(frame_gap, measured)
                        missing.append([p.tolist(), q.tolist()])
                        continue
                    points, faces, indices = embed_span(p, q, points, faces)
                    spans.extend([a, b, support.name, i] for a, b in zip(indices, indices[1:]))
            reasons = []
            if outside_length:
                reasons.append(f'{outside_length*1000:.2f} mm outside the exported panel '
                               f'(sampled distance up to {panel_gap*1000:.6g} mm)')
            if support_length:
                owner = labels.get(support.name, support.name)
                reasons.append(f'{support_length*1000:.2f} mm could not be verified within {tolerance*1000:g} mm of {owner} '
                               f'(sampled support gap up to {frame_gap*1000:.6g} mm)')
            if join_length:
                reasons.append(f'{join_length*1000:.2f} mm across gaps between panel surfaces')
            if reasons:
                issues.append(f'{name} has gaps. '+'. '.join(reasons)+'.')
        except (TypeError, ValueError, AttributeError) as error:
            issues.append(f'{name}. {error}')
        if report is not None:
            failed = missing[missing_start:]
            report[i-1].update(MissingLength=span_length(failed), MissingSpans=failed)
    per_seam = None if report is None else [{} for _ in report]
    resolved = span_edges(points, faces, spans, issues, per_seam)
    if report is not None:
        for row, edges in zip(report, per_seam):
            matched = [[points[a].tolist(), points[b].tolist()] for a, b in edges]
            row.update(MatchedLength=span_length(matched), MatchedSpans=matched,
                       RetainPaths=retain_paths(points, edges.values()))
    return points, faces, resolved
