"""Prepare flat welded plates from the physical CAD exports."""
from collections import Counter, defaultdict
import hashlib
from itertools import groupby
from pathlib import Path

import numpy as np

import components as c
from auto_connect import digest, mount_geometry_hash, read_mount_meshes
from frame_attachments import mode, validate, welded
from frame_harness.cad import Body
from frame_harness.calibration import surface_distances
from frame_harness.materials import load_snapshot


CONTACT_M = .001
FLATNESS_M = .0001
SEAM_STEP_M = .025
MAX_REFINED_FACES = 65536
INSUFFICIENT_CONTACT = 'Insufficient perimeter contact with Frame. Add welds that support the panel at three points that form a triangle.'


def plate_mesh(component):
    if len(component.get('BodyIds') or []) != 1:
        raise ValueError('Assign one sheet or plate body to each welded group.')
    if not component.get('GeometryDirectory'):
        raise ValueError('Capture the welded panel geometry')
    meshes = read_mount_meshes(component)
    if len(meshes) != 1 or [meshes[0][0]['Id']] != component['BodyIds']:
        raise ValueError('The welded panel export differs from its assigned CAD body')
    return meshes[0]


def plate_input(component, mesh=None, material=None, *, fingerprint_version=2):
    mesh = plate_mesh(component) if mesh is None else mesh
    record, triangles = mesh
    if material is None:
        root = Path(component['GeometryDirectory'])
        material = load_snapshot(root/'material-snapshot.json', [record['Id']])[record['Id']]
    facts = {k: record[k] for k in ('Id', 'BodyKind', 'MassKg', 'SurfaceAreaM2', 'DensityKgM3', 'NativeCenterAssembly',
                                   'NativeAxesAssembly', 'NativeUnitDensityProperties', 'AppearanceGroups', 'Appearance', 'TextureCoordinates') if k in record}
    if fingerprint_version == 2 and facts.get('MassKg') is not None:
        facts['MassKg'] = float(format(facts['MassKg'], '.10g'))

    def portable(value):
        if isinstance(value, list):
            return [portable(item) for item in value]
        if isinstance(value, dict):
            # Appearance source labels may name different copies of the same finish.
            return {k: hashlib.sha256(Path(v).read_bytes()).hexdigest() if k == 'TextureFile' and v else portable(v)
                    for k, v in value.items() if fingerprint_version == 1 or k != 'Source'}
        return value

    appearance = portable(facts)
    if any(k in facts for k in ('AppearanceGroups', 'TextureCoordinates')):
        appearance['triangle_order'] = hashlib.sha256(np.asarray(triangles, dtype='<f4').tobytes()).hexdigest()
    surface = record.get('BodyKind') == 'surface'
    fingerprint = digest([component['Id'], mount_geometry_hash([mesh]), material, appearance,
                          component.get('Thickness') if surface else None, component.get('SurfaceMassMode') if surface else None])
    return record, triangles, material, fingerprint


def fingerprints(project, *, fingerprint_version=2):
    validate(project, require_fixed_mass=False)
    panels = [v for v in project['Components'] if welded(v)]
    bodies = None
    if any(v.get('WeldSeams') or v.get('WeldReviewFingerprint') for v in panels):
        frame = next(v for v in project['Components'] if v['Template'] == 'calibrated_frame')
        bodies = frame_bodies(frame, read_mount_meshes(frame))
    return {v['Id']: weld_fingerprint(v, plate_input(v, fingerprint_version=fingerprint_version)[3], bodies) for v in panels}


def matching_fingerprints(project, snapshot):
    version = snapshot.get('fingerprint_version', 1)
    if version not in (1, 2):
        raise ValueError('Unknown welded-panel fingerprint version; prepare the frame again')
    current = fingerprints(project, fingerprint_version=version) if project else {}
    return current == {p['id']: p['fingerprint'] for p in snapshot.get('panels', [])}


def weld_fingerprint(panel, panel_fingerprint, bodies):
    seams = panel.get('WeldSeams')
    review = panel.get('WeldReviewFingerprint')
    if not seams and not review:
        return panel_fingerprint
    support_ids = {v.get('SupportBodyId') for v in seams} if seams else None
    return digest([2, panel_fingerprint, seams, review, support_fingerprints(bodies, support_ids)])


def support_fingerprints(bodies, ids):
    return sorted((body.name, mount_geometry_hash([({'Id': body.name}, body.vertices[body.faces])]))
                  for body in bodies if ids is None or body.name in ids)


def boundary_loops(faces):
    counts = Counter(tuple(sorted((a, b))) for face in faces for a, b in zip(face, np.roll(face, -1)))
    edges = defaultdict(list)
    for (a, b), count in counts.items():
        if count > 2:
            raise ValueError('The sheet surface has overlapping or nonmanifold triangles')
        if count == 1:
            edges[a].append(b)
            edges[b].append(a)
    if not edges or any(len(v) != 2 for v in edges.values()):
        raise ValueError('The sheet perimeter is ambiguous')
    remaining = set(edges)
    while remaining:
        start = min(remaining)
        loop = [start]
        previous, point = start, min(edges[start])
        while point != start:
            loop.append(point)
            following = next(x for x in edges[point] if x != previous)
            previous, point = point, following
        remaining.difference_update(loop)
        yield np.asarray(loop)


def sheet_thickness(component):
    thickness = float(component.get('Thickness') or 0)
    if component.get('SurfaceMassMode') == 'ignore' or not np.isfinite(thickness) or thickness <= 0:
        raise ValueError('Set a positive material thickness for the welded sheet')
    return thickness


def plane_mesh(record, triangles, thickness):
    points = np.unique(np.round(triangles.reshape(-1, 3), 8), axis=0)
    if len(points) < 3 or not np.isfinite(points).all():
        raise ValueError('The plate tessellation has too few finite vertices')
    origin = points.mean(axis=0)
    _, _, axes = np.linalg.svd(points-origin, full_matrices=False)
    surface = record.get('BodyKind') == 'surface'
    try:
        return project_plate(triangles, points, origin, axes, thickness, surface)
    except ValueError as error:
        if surface:
            raise
        # Uneven triangulation can tilt the vertex-cloud normal of a flat solid.
        edges = triangles[:, 1:]-triangles[:, :1]
        normals = np.cross(edges[:, 0], edges[:, 1])
        lengths = np.linalg.norm(normals, axis=1)
        largest = np.argmax(lengths)
        if lengths[largest] == 0:
            raise
        normal = normals[largest]/lengths[largest]
        if normal @ axes[2] < 0:
            normal = -normal
        axis = axes[np.argmin(abs(axes @ normal))]
        axis = axis-(axis @ normal)*normal
        axis /= np.linalg.norm(axis)
        facet_axes = np.array([axis, np.cross(normal, axis), normal])
        try:
            return project_plate(triangles, points, origin, facet_axes, thickness, surface)
        except ValueError:
            raise error from None


def project_plate(triangles, points, origin, axes, thickness, surface):
    height = (points-origin) @ axes[2]
    lower, upper = height.min(), height.max()
    local = (triangles-origin) @ axes.T
    if surface:
        if upper-lower > FLATNESS_M:
            raise ValueError('Automatic edge matching needs a flat panel. Use Add weld for a formed sheet.')
    else:
        thickness = upper-lower
        if thickness <= 0 or thickness > min(np.ptp(local[:, :, i]) for i in (0, 1))*.15:
            raise ValueError('Expected a thin solid plate with two parallel skins')
        tolerance = min(FLATNESS_M, thickness*.05)
        if np.any(np.minimum(abs(height-lower), abs(height-upper)) > tolerance):
            raise ValueError('The solid plate needs uniform thickness and flat parallel skins')
        skins = [local[np.all(abs(local[:, :, 2]-z) <= tolerance, axis=1)] for z in (lower, upper)]
        def area(skin):
            delta = skin[:, 1:, :2]-skin[:, :1, :2]
            return abs(delta[:, 0, 0]*delta[:, 1, 1]-delta[:, 0, 1]*delta[:, 1, 0]).sum()/2
        if not all(len(skin) for skin in skins) or not np.isclose(area(skins[0]), area(skins[1]), rtol=.005):
            raise ValueError('The two skins do not describe a plate of uniform thickness')
        local = skins[1]
    uv, indices = np.unique(np.round(local[:, :, :2].reshape(-1, 2), 8), axis=0, return_inverse=True)
    faces = np.unique(np.sort(indices.reshape(-1, 3), axis=1), axis=0)
    delta = uv[faces[:, 1:]]-uv[faces[:, :1]]
    if np.any(abs(delta[:, 0, 0]*delta[:, 1, 1]-delta[:, 0, 1]*delta[:, 1, 0]) <= 1e-14):
        raise ValueError('The plate tessellation contains degenerate triangles')
    return uv, faces, origin+(lower+upper)/2*axes[2], axes[:2], thickness, surface, axes[2]


def subdivide_face(uv, face, midpoints):
    a, b, c = face
    ab, bc, ca = midpoints
    split_count = int(ab >= 0)+int(bc >= 0)+int(ca >= 0)
    if split_count == 0:
        return (face,)
    if split_count == 3:
        return ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))
    if split_count == 1:
        if ab >= 0:
            return ((a, ab, c), (ab, b, c))
        if bc >= 0:
            return ((a, b, bc), (a, bc, c))
        return ((a, b, ca), (b, c, ca))

    # Rotate the face to put the unsplit edge first, then use the shorter
    # diagonal of the quadrilateral left after cutting off the split corner.
    if bc < 0:
        a, b, c, bc, ca = b, c, a, ca, ab
    elif ca < 0:
        a, b, c, bc, ca = c, a, b, ab, bc
    first = uv[a]-uv[bc]
    second = uv[b]-uv[ca]
    if first @ first <= second @ second:
        return ((a, b, bc), (a, bc, ca), (ca, bc, c))
    return ((a, b, ca), (b, bc, ca), (ca, bc, c))


def refine_sheet(uv, faces):
    """Conforming subdivisions preserve the native sheet outline and cutouts."""
    uniform = None
    while True:
        edge_pairs = np.sort(faces[:, ((0, 1), (1, 2), (2, 0))].reshape(-1, 2), axis=1)
        edges, first, inverse = np.unique(edge_pairs, axis=0, return_index=True, return_inverse=True)
        lengths = np.linalg.norm(uv[edges[:, 0]]-uv[edges[:, 1]], axis=1)
        long_edges = lengths > SEAM_STEP_M
        if not long_edges.any():
            return uv, faces
        if uniform is None:
            longest = lengths.max()
            projected = len(faces)
            while longest > SEAM_STEP_M and projected <= MAX_REFINED_FACES:
                longest /= 2
                projected *= 4
            uniform = projected <= MAX_REFINED_FACES

        selected = np.arange(len(edges)) if uniform else np.flatnonzero(long_edges)
        # Keep midpoint numbering in face traversal order for uniform refinement.
        selected = selected[np.argsort(first[selected])]
        midpoint_ids = np.full(len(edges), -1)
        midpoint_ids[selected] = len(uv)+np.arange(len(selected))
        splits = midpoint_ids[inverse].reshape(-1, 3)
        if len(faces)+np.count_nonzero(splits >= 0) > MAX_REFINED_FACES:
            raise ValueError('The panel mesh is too large to check weld contact.')
        bisected = edges[selected]
        uv = np.concatenate((uv, (uv[bisected[:, 0]]+uv[bisected[:, 1]])/2))
        faces = np.asarray([triangle for face, midpoints in zip(faces, splits)
                            for triangle in subdivide_face(uv, face, midpoints)])


def unresolved_span(candidates, lengths):
    """Find the first tied run that cannot be left free at a member handoff."""
    count = len(candidates)
    owners_by_span = [{owner for _, owner in hits} for hits in candidates]
    start = next((i for i, owners in enumerate(owners_by_span)
                  if len(owners) > 1 and len(owners_by_span[i-1]) < 2), None)
    if start is None:
        return 0 if count and len(owners_by_span[0]) > 1 else None
    # Start at the first span of a tied run so cyclic runs stay whole.
    order = ((start+i) % count for i in range(count))
    runs = [list(indices) for _, indices in groupby(order, key=lambda i: len(owners_by_span[i]) > 1)]

    def three_member_handoff(first, middle, second):
        if lengths[middle].sum() > CONTACT_M or lengths[first+middle+second].sum() > 3*CONTACT_M:
            return False
        before = owners_by_span[first[0]-1]
        bridge = owners_by_span[middle[0]]
        after = owners_by_span[(second[-1]+1) % count]
        owners = before | bridge | after
        if len(before) != 1 or len(bridge) != 1 or len(after) != 1 or len(owners) != 3:
            return False
        # Each candidate must have a unique match beside its tied span.
        return (all(owners_by_span[i] == bridge for i in middle)
                and before <= owners_by_span[first[0]] and bridge <= owners_by_span[first[-1]]
                and bridge <= owners_by_span[second[0]] and after <= owners_by_span[second[-1]]
                and all(owners_by_span[i] <= owners for i in first+second))

    junctions = set()
    if len(runs) >= 4:
        for i in range(0, len(runs), 2):
            first, middle, second = runs[i], runs[i+1], runs[(i+2) % len(runs)]
            if three_member_handoff(first, middle, second):
                junctions.update((first[0], second[0]))

    for run in runs[::2]:
        if run[0] in junctions:
            continue
        before = owners_by_span[run[0]-1]
        after = owners_by_span[(run[-1]+1) % count]
        owners = before | after
        if (len(before) == len(after) == 1 and len(owners) == 2 and lengths[run].sum() <= CONTACT_M
                and all(owners_by_span[i] == owners for i in run)):
            continue
        return run[0]
    return None


def match_perimeter(xyz, loop, frame_bodies, normal, thickness, geometry_issues, body_labels=None, unmatched=None):
    ends = np.roll(loop, -1)
    probes = np.stack((xyz[loop], (xyz[loop]+xyz[ends])/2, xyz[ends]), axis=1)
    distances_by_span = [{} for _ in loop]
    shifts = (np.zeros(3), normal*thickness/2, -normal*thickness/2) if thickness else (np.zeros(3),)
    for body in frame_bodies:
        lo, hi = body.vertices.min(axis=0)-CONTACT_M, body.vertices.max(axis=0)+CONTACT_M
        for shift in shifts:
            shifted = probes+shift
            nearby = np.flatnonzero(np.all((shifted >= lo)&(shifted <= hi), axis=(1, 2)))
            if not len(nearby):
                continue
            distances = surface_distances(shifted[nearby].reshape(-1, 3), body).reshape(-1, 3)
            for i, distance in zip(nearby, distances.max(axis=1)):
                if distance <= CONTACT_M:
                    hits = distances_by_span[i]
                    hits[body.name] = min(float(distance), hits.get(body.name, np.inf))
    candidates = []
    for hits in distances_by_span:
        if not hits:
            candidates.append([])
            continue
        closest = min(hits.values())
        candidates.append(sorted((distance, owner) for owner, distance in hits.items() if distance-closest <= FLATNESS_M))

    if unmatched is not None:
        for a, b, hits in zip(loop, ends, candidates):
            if len(hits) != 1:
                key = 'MissingSpans' if not hits else 'AmbiguousSpans'
                unmatched[key].append([xyz[a].tolist(), xyz[b].tolist()])

    if any(len(hits) > 1 for hits in candidates):
        conflict = unresolved_span(candidates, np.linalg.norm(xyz[ends]-xyz[loop], axis=1))
        if conflict is not None:
            # Weld matching uses X-ZY coordinates. Invert that mapping for CAD inspection.
            x, minus_z, y = probes[conflict, 1]*1000
            labels = body_labels or {}
            gaps = ', '.join(f'{labels.get(owner, owner)} ({distance*1000:.3f} mm)'
                             for distance, owner in candidates[conflict])
            detail = (f'A perimeter span matches multiple frame bodies at SolidWorks assembly '
                      f'(X={x:.3f}, Y={y:.3f}, Z={-minus_z:.3f}) mm. Maximum sampled gaps: {gaps}. '
                      'Review the frame body assignments and CAD contact.')
            if geometry_issues is None:
                raise ValueError(detail)
            geometry_issues.append(detail)
    return [[int(a), int(b), hits[0][1]] for a, b, hits in zip(loop, ends, candidates) if len(hits) == 1]


def frame_bodies(frame, meshes):
    if set(frame['BodyIds']) != {r['Id'] for r, _ in meshes}:
        raise ValueError('Welded panels require the current calibrated frame assignment')
    return [Body(r['Id'], np.asarray(t).reshape(-1, 3), np.arange(np.asarray(t).size//3).reshape(-1, 3))
            for r, t in meshes]


def frame_body_labels(meshes):
    return {record['Id']: ' / '.join(filter(None, (record.get('Component'), record.get('Body') or record['Id'])))
            for record, _ in meshes}


def perimeter_contact(record, triangles, bodies, thickness=0, geometry_issues=None, body_labels=None, unmatched=None):
    uv, faces, origin, axes, thickness, surface, normal = plane_mesh(record, triangles, thickness)
    uv, faces = refine_sheet(uv, faces)
    loops = list(boundary_loops(faces))

    def area(loop):
        points = uv[loop]
        return abs(points[:, 0] @ np.roll(points[:, 1], 1)-points[:, 1] @ np.roll(points[:, 0], 1))

    loop = max(loops, key=area)
    xyz = uv @ axes+origin
    spans = match_perimeter(xyz, loop, bodies, normal, 0 if surface else thickness, geometry_issues, body_labels, unmatched)
    check_ties(xyz, spans, geometry_issues, INSUFFICIENT_CONTACT)
    return dict(thickness_m=thickness, uv=uv.tolist(), xyz=xyz.tolist(), axes=axes.tolist(), faces=faces.tolist(),
                spans=spans, perimeter_m=loop_length(xyz, loop), welded_m=weld_length(xyz, spans))


def check_ties(xyz, spans, issues, message):
    tied = xyz[sorted({i for a, b, _ in spans for i in (a, b)})]
    if len(tied) < 3 or np.linalg.matrix_rank(tied-tied[0], tol=FLATNESS_M) < 2:
        if issues is None:
            raise ValueError(message)
        issues.append(message)


def loop_length(xyz, loop):
    return float(np.linalg.norm(xyz[loop]-xyz[np.roll(loop, -1)], axis=1).sum())


def weld_length(xyz, spans):
    return float(sum(np.linalg.norm(xyz[a]-xyz[b]) for a, b, _ in spans))


def formed_surface(triangles):
    points, indices = np.unique(np.round(np.asarray(triangles).reshape(-1, 3), 8), axis=0, return_inverse=True)
    if len(points) < 4 or not np.isfinite(points).all():
        raise ValueError('The formed sheet needs a finite tessellated CAD midsurface')
    faces = indices.reshape(-1, 3)
    edges = points[faces[:, 1:]]-points[faces[:, :1]]
    if np.any(np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]), axis=1) <= 1e-14):
        raise ValueError('The formed sheet contains degenerate triangles. Repair its CAD midsurface.')
    if len(np.unique(np.sort(faces, axis=1), axis=0)) != len(faces):
        raise ValueError('The formed sheet has duplicate faces. Supply one open CAD midsurface.')
    adjacency = defaultdict(list)
    for i, face in enumerate(faces):
        for a, b in zip(face, np.roll(face, -1)):
            adjacency[tuple(sorted((a, b)))].append(i)
    if any(len(v) > 2 for v in adjacency.values()):
        raise ValueError('The formed sheet contains nonmanifold edges')
    neighbors = defaultdict(list)
    for pair in adjacency.values():
        if len(pair) == 2:
            a, b = pair
            neighbors[a].append(b)
            neighbors[b].append(a)
    found = {0}
    pending = [0]
    while pending:
        for neighbor in neighbors[pending.pop()]:
            if neighbor not in found:
                found.add(neighbor)
                pending.append(neighbor)
    if len(found) != len(faces):
        raise ValueError('The formed sheet must be one connected CAD midsurface')
    list(boundary_loops(faces))
    return points, faces


def authored_contact(record, triangles, seams, bodies, thickness, row, body_labels):
    from weld_seams import insert_seams

    try:
        uv, faces, origin, axes, thickness, surface, normal = plane_mesh(record, triangles, thickness)
    except ValueError as error:
        if record.get('BodyKind') != 'surface':
            raise ValueError(f'{error}. For a formed solid, supply an open CAD midsurface and set its thickness.') from error
        xyz, faces = formed_surface(triangles)
        formed = True
        shifts = (np.zeros(3),)
    else:
        xyz = uv @ axes+origin
        formed = False
        shifts = (np.zeros(3),) if surface else (np.zeros(3), normal*thickness/2, -normal*thickness/2)
    xyz, faces = refine_sheet(xyz, faces)
    perimeter = max(loop_length(xyz, loop) for loop in boundary_loops(faces))
    xyz, faces, spans = insert_seams(xyz, faces, seams, bodies, body_labels, CONTACT_M, shifts,
                                    row['GeometryIssues'], row['MissingSpans'], row.get('Seams'))
    if len(faces) > MAX_REFINED_FACES:
        raise ValueError('The panel mesh is too large after adding welds.')
    check_ties(xyz, spans, row['GeometryIssues'], 'Insufficient weld support. Add welds that support the panel at three points that form a triangle.')
    result = dict(thickness_m=thickness, xyz=xyz.tolist(), faces=faces.tolist(), spans=spans,
                  perimeter_m=perimeter, welded_m=weld_length(xyz, spans))
    if formed:
        result['reference_model'] = 'mitc3plus_faceted'
    else:
        result.update(uv=((xyz-origin) @ axes.T).tolist(), axes=axes.tolist())
    return result


def prepare(project, frame_meshes, component_id=None):
    frame = validate(project, require_fixed_mass=False)
    panels = [v for v in project['Components'] if welded(v) and (component_id is None or v['Id'] == component_id)]
    if not panels:
        return {}, [], []
    owners = {v['Id']: v for v in project['Components']}
    bodies = frame_bodies(owners[frame], frame_meshes)
    body_labels = frame_body_labels(frame_meshes)
    declarations, meshes, materials = [], [], []
    failures = []
    for panel in sorted(panels, key=lambda v: v['Id']):
        row, declaration, mesh, material = inspect_panel(panel, bodies, body_labels)
        if row['Eligible']:
            declarations.append(declaration)
            meshes.append(mesh)
            materials.append(material)
        else:
            failures.append((panel['Name'], (row['CalibrationIssues'] + row['GeometryIssues'])[0]))
    if len(failures) == 1:
        name, error = failures[0]
        raise ValueError(f'{name}: {error}')
    if failures:
        names = ', '.join(name for name, _ in failures)
        details = '\n'.join(f'{name}: {error}' for name, error in failures)
        raise ValueError(f'Welded panel preparation failed for {names}. See Preparation log or open Check contact in Welds.\n{details}')
    version = 2 if any(v.get('WeldSeams') or v.get('WeldReviewFingerprint') for v in panels) else 1
    return dict(version=version, fingerprint_version=2, panels=declarations), meshes, materials


def preview(project, component_id=None):
    from component_representation import visual

    panels = [v for v in project['Components'] if welded(v) and (component_id is None or v['Id'] == component_id)]
    if not panels:
        return dict(Panels=[])
    frames = [v for v in project['Components'] if v['Template'] == 'calibrated_frame']
    if len(frames) != 1 or visual(frames[0]) or mode(frames[0]):
        raise ValueError('Assign one physical calibrated frame before checking weld contact.')
    frame, = frames
    frame_meshes = read_mount_meshes(frame)
    bodies = frame_bodies(frame, frame_meshes)
    body_labels = frame_body_labels(frame_meshes)
    return dict(Panels=[inspect_panel(panel, bodies, body_labels, include_seams=True)[0]
                        for panel in sorted(panels, key=lambda v: v['Id'])])


def inspect_panel(panel, bodies, body_labels, *, include_seams=False):
    seams = panel.get('WeldSeams')
    row = dict(Id=panel['Id'], Name=panel['Name'], WeldedLength=None, Perimeter=None, Spans=[],
               MissingSpans=[], AmbiguousSpans=[], GeometryIssues=[], CalibrationIssues=[], Eligible=False,
               Authored=bool(seams))
    if include_seams:
        from weld_seams import preview_rows
        row['Seams'] = preview_rows(seams or [], body_labels)
    try:
        mesh = plate_mesh(panel)
    except (OSError, ValueError, KeyError, TypeError) as error:
        row['GeometryIssues'].append('Unable to read panel geometry. '+str(error))
        return row, None, None, None
    record, triangles = mesh
    material, thickness = check_panel_calibration(panel, record, row['CalibrationIssues'])
    try:
        if seams:
            contact = authored_contact(record, triangles, seams, bodies, thickness, row, body_labels)
        else:
            contact = perimeter_contact(record, triangles, bodies, thickness, row['GeometryIssues'], body_labels, row)
        row.update(WeldedLength=contact['welded_m'], Perimeter=contact['perimeter_m'],
                   Spans=[[contact['xyz'][a], contact['xyz'][b]] for a, b, _ in contact['spans']])
    except (ValueError, np.linalg.LinAlgError) as error:
        row['GeometryIssues'].append(str(error))
    if row['GeometryIssues'] or row['CalibrationIssues']:
        return row, None, None, None
    try:
        _, _, _, inputs = plate_input(panel, mesh, material)
        fingerprint = weld_fingerprint(panel, inputs, bodies)
        support = support_fingerprints(bodies, {owner for _, _, owner in contact['spans']})
        review = digest([2, mount_geometry_hash([mesh]), material, contact['thickness_m'], seams, support])
        audit = None
        if record.get('BodyKind') == 'surface':
            density = material['density_kg_m3']
            mass, center, inertia = c.read_geometry(panel)[1]
            section = 'formed midsurface thickness' if contact.get('reference_model') else 'flat sheet thickness'
            audit = dict(name=record['Id'], valid=True, volume_m3=mass/density, center_m=center.tolist(),
                         inertia_per_density=(inertia/density).tolist(), section_model=section)
        row['ReviewFingerprint'] = review
        if panel.get('WeldReviewFingerprint') and panel['WeldReviewFingerprint'] != review:
            if panel['WeldReviewFingerprint'] == 'review-required':
                row['CalibrationIssues'].append('Open Joints → Welds and click Approve welds before preparing the frame.')
            else:
                row['CalibrationIssues'].append('Weld geometry, support, material, or thickness changed. Review the welds again.')
            return row, None, None, None
        row.update(Eligible=True, InputFingerprint=fingerprint)
        declaration = dict(id=panel['Id'], name=panel['Name'], body=record['Id'], fingerprint=fingerprint,
                           **contact, surface_audit=audit)
        return row, declaration, mesh, material
    except (OSError, ValueError, KeyError, TypeError) as error:
        row['CalibrationIssues'].append(str(error))
        return row, None, None, None


def check_panel_calibration(panel, record, issues):
    thickness = 0
    if (panel.get('MassPolicy') or 'cad') != 'cad':
        issues.append('Welded panels require CAD material mass')
    try:
        material = load_snapshot(Path(panel['GeometryDirectory'])/'material-snapshot.json', [record['Id']])[record['Id']]
    except FileNotFoundError:
        issues.append('SolidWorks material data is missing for the welded panel')
        material = None
    except (OSError, ValueError, AttributeError, TypeError) as error:
        issues.append(str(error))
        material = None
    if record.get('BodyKind') == 'surface':
        try:
            thickness = sheet_thickness(panel)
        except (TypeError, ValueError) as error:
            issues.append(str(error))
        density = record.get('DensityKgM3')
        if material and (not isinstance(density, (float, int)) or not np.isclose(density, material['density_kg_m3'], rtol=1e-7)):
            issues.append('Sheet geometry density differs from the assigned SolidWorks material snapshot')
    return material, thickness
