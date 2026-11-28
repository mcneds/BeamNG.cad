"""Bind separate wheel bodies to native pressure-wheel rim or tire nodes.

Geometry is measured about the actual axle, independent of CAD axes and names.
Reviewed wheel bodies follow their physical roles. Alternate appearance bodies
can still use WheelVisualRoles (source body ID -> rim/tire).
"""
from pathlib import Path
import warnings
import numpy as np
from frame_harness.build import node_table


def tire_alignment(record, triangles, origin, axis):
    """Rigidly place an axisymmetric solid tire about the prescribed wheel axis."""
    from components import native_moments
    if record.get('BodyKind') != 'solid' or not all(key in record for key in
            ('NativeUnitDensityProperties', 'NativeAxesAssembly', 'NativeCenterAssembly')):
        raise ValueError('requires a solid tire with exported native CAD moments')
    center, tensor = native_moments(record, 1., triangles)
    moments, directions = np.linalg.eigh(tensor)
    # A tire has a distinct largest (spin) moment and equal transverse moments.
    # Do not choose an arbitrary principal axis for spherical or irregular bodies.
    if moments[2] - moments[1] <= .01 * moments[2] or moments[1] - moments[0] > .005 * moments[2]:
        raise ValueError('requires a tire with a distinct, axisymmetric native spin axis')
    spin = directions[:, 2]
    if np.dot(spin, axis) < 0:
        spin = -spin
    cross = np.cross(spin, axis)
    cosine = float(np.clip(spin @ axis, 0., 1.))
    x, y, z = cross
    skew = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
    rotation = np.eye(3) + skew + skew @ skew / (1. + cosine)
    target = origin + axis * ((center - origin) @ axis)
    return rotation, center, target, dict(
        axis_error_deg=float(np.rad2deg(np.arctan2(np.linalg.norm(cross), cosine))),
        radial_center_offset_m=float(np.linalg.norm(center - target)))


def render_component(part, corner, meshes, names, component, overrides, assigned):
    """Apply only explicitly selected tire corrections before binding the visual meshes."""
    flex, report = render(part, corner, meshes, names, overrides, assigned)
    aligned = {entry['BodyId'] for entry in component.get('WheelBodyRoles') or [] if entry.get('AlignTireMeshToAxle')}
    if aligned - {body for body, role in assigned.items() if role == 'tire'}:
        raise ValueError(f'{corner}: review the selected tire against the physical wheel body roles')
    by_id = {record['Id'] for record, _ in meshes}
    if aligned - by_id:
        raise ValueError(f'{corner}: align the reviewed CAD tire body or use its original appearance')
    tires = {body for body, role in assigned.items() if role == 'tire'}
    if not (tires & by_id):
        return meshes, flex, report
    # Alternate or pretransformed appearance sources can have a different coordinate
    # basis from the physical export. Native moments here belong to the reviewed body.
    transform = np.asarray(component.get('AppearanceTransform') or np.eye(4), dtype=float).reshape(4, 4)
    alternate = component.get('AppearanceDirectory')
    different_geometry = alternate and Path(alternate).resolve() != Path(component.get('GeometryDirectory') or '.').resolve()
    if different_geometry or not np.allclose(transform, np.eye(4), rtol=0, atol=1e-12):
        if aligned:
            raise ValueError(f'{corner}: use the reviewed wheel CAD geometry for tire mesh alignment')
        return meshes, flex, report
    wheel = next(row for row in part['pressureWheels'][1:] if isinstance(row, list) and row[0] == corner)
    nodes = node_table(part)
    origin = np.asarray(nodes[wheel[3]]['position'], dtype=float)
    axis = np.asarray(nodes[wheel[4]]['position'], dtype=float) - origin
    axis /= np.linalg.norm(axis)
    prepared = list(meshes)
    for i, (record, triangles) in enumerate(meshes):
        body = record['Id']
        if body not in tires:
            continue
        label = f"{component.get('Name', corner)} / {record.get('Body', body)}"
        try:
            rotation, center, target, evidence = tire_alignment(record, triangles, origin, axis)
        except ValueError as exc:
            if body in aligned:
                raise ValueError(f'{label}: {exc}') from exc
            continue
        evidence['applied'] = body in aligned
        if body in aligned:
            prepared[i] = (record, (np.asarray(triangles) - center) @ rotation.T + target)
            vertices = prepared[i][1].reshape(-1, 3) - origin
            radii = np.linalg.norm(np.cross(vertices, axis), axis=1)
            report['bodies'][body]['radial_range_m'] = [float(radii.min()), float(radii.max())]
        elif evidence['axis_error_deg'] >= 1.:
            warnings.warn(f"{label}: tire mesh is {evidence['axis_error_deg']:.2f} degrees off the wheel axle. "
                          "Choose Tire (align mesh to axle) in Physical properties to correct visible wobble.")
        report['bodies'][body]['native_tire_alignment'] = evidence
    return prepared, flex, report


def render(part, corner, meshes, names, overrides=None, assigned=None):
    rows = [row for row in part.get('pressureWheels', [])[1:]
            if isinstance(row, list) and row[0] == corner]
    if len(rows) != 1 or len(meshes) != len(names) or len(set(names)) != len(names):
        raise ValueError('Wheel appearance requires one pressure wheel and distinct mesh names')
    row = rows[0]; nodes = node_table(part); options = row[-1]
    origin = np.asarray(nodes[row[3]]['position'], dtype=float)
    axis = np.asarray(nodes[row[4]]['position'], dtype=float) - origin
    radius, rim_radius = float(options['radius']), float(options['hubRadius'])
    if np.linalg.norm(axis) < 1e-8 or not 0 < rim_radius < radius:
        raise ValueError('Wheel appearance requires a valid axle and radii')
    axis /= np.linalg.norm(axis)
    # Keep a gap between the inferred classes. A body in that gap needs an
    # explicit role, rather than silently assigning metal to deforming rubber.
    rim_limit = rim_radius + .25 * (radius - rim_radius)
    tire_limit = rim_radius + .65 * (radius - rim_radius)
    assigned = assigned or {}; overrides = overrides or {}; known = {item['Id'] for item, _ in meshes}
    if set(overrides) - known:
        raise ValueError('Wheel visual role names a missing CAD body')
    flex = []; report = {}
    for (item, triangles), name in zip(meshes, names):
        vertices = np.asarray(triangles, dtype=float).reshape(-1, 3) - origin
        if not len(vertices) or not np.isfinite(vertices).all():
            raise ValueError('Wheel appearance has empty or nonfinite geometry')
        radii = np.linalg.norm(vertices - np.outer(vertices @ axis, axis), axis=1)
        low, high = float(min(radii)), float(max(radii))
        body_id = item['Id']
        role = assigned.get(body_id, overrides.get(body_id))
        if role is None:
            if high <= rim_limit: role = 'rim'
            elif high >= tire_limit and low >= .8 * rim_radius: role = 'tire'
            else:
                raise ValueError('Ambiguous wheel body '+item['Id']+': separate rim/hub and tire bodies or set WheelVisualRoles')
        metal_roles = ('rim', 'rotating_hub', 'rotor') if body_id in assigned else ('rim',)
        if role not in (*metal_roles, 'tire'):
            raise ValueError('Wheel visual role must be rim or tire')
        group = row[2] if role == 'tire' else row[1]
        flex.append([name, [group], []])
        report[body_id] = dict(mesh=name, role=role, group=group,
                               radial_range_m=[low, high], explicit=body_id in assigned or body_id in overrides)
    return flex, dict(corner=corner, bodies=report)
