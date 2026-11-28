"""Explicit CAD ownership and mass of the bodies that rotate at one wheel."""
import math

import numpy as np


ROLES = ('tire', 'rim', 'rotating_hub', 'rotor')


def assignments(component):
    entries = component.get('WheelBodyRoles')
    if entries is None:
        return None
    label = component.get('Name') or 'Wheel'
    if not isinstance(entries, list):
        raise ValueError(f'{label}: review wheel body roles in Physical properties')
    roles = {}
    for entry in entries:
        body = entry.get('BodyId') if isinstance(entry, dict) else None
        role = entry.get('Role') if isinstance(entry, dict) else None
        if not isinstance(body, str) or not body or body in roles or role not in ROLES:
            raise ValueError(f'{label}: assign one valid rotation role to each wheel body in Physical properties')
        align = entry.get('AlignTireMeshToAxle', False)
        if not isinstance(align, bool) or (align and role != 'tire'):
            raise ValueError(f'{label}: axle alignment requires a reviewed tire body')
        roles[body] = role
    owned = component.get('BodyIds') or []
    if len(roles) != len(owned) or set(owned) != set(roles):
        raise ValueError(f'{label}: CAD wheel ownership changed. Review wheel body roles in Physical properties')
    if 'tire' not in roles.values() or all(role == 'tire' for role in roles.values()):
        raise ValueError(f'{label}: assign tire and rotating metal bodies to the wheel')
    if (component.get('Representation') or 'physical') != 'physical' or (component.get('MassPolicy') or 'cad') != 'cad':
        raise ValueError(f'{label}: wheel body roles require a physical component using CAD material mass')
    return roles


def pressure_wheel(options, component, roles, meshes, moments, origin, axis):
    label = component.get('Name') or 'Wheel'
    if len(meshes) != len(roles) or {record['Id'] for record, _ in meshes} != set(roles):
        raise ValueError(f'{label}: refreshed CAD export differs from the reviewed wheel bodies')
    bodies = {}
    for record, _ in meshes:
        contribution = record['mass_contribution']
        mass = contribution['mass_kg']
        appearance_only = (mass == 0 and component.get('SurfaceMassMode') == 'ignore'
                           and record.get('BodyKind') == 'surface'
                           and contribution.get('kind') == 'surface' and contribution.get('mode') == 'ignore')
        if not appearance_only and (not math.isfinite(mass) or mass <= 0):
            raise ValueError(f"{label} / {record.get('Body', record['Id'])}: assign a native material that yields positive CAD mass")
        bodies[record['Id']] = dict(role=roles[record['Id']], mass_kg=mass)
        if appearance_only:
            bodies[record['Id']]['appearance_only'] = True
    masses = {role: sum(body['mass_kg'] for body in bodies.values() if body['role'] == role) for role in ROLES}
    tire_mass = masses['tire']
    metal_mass = sum(masses[role] for role in ROLES if role != 'tire')
    if tire_mass <= 0 or metal_mass <= 0:
        raise ValueError(f'{label}: assign positive CAD mass to the tire and rotating metal bodies')
    total, center, inertia = moments
    if not math.isclose(tire_mass + metal_mass, total, rel_tol=1e-9, abs_tol=1e-9):
        raise ValueError(f'{label}: wheel mass includes unassigned bodies. Attach stationary and visual hardware to its physical carrier')
    if not 0 < options['hubRadius'] < options['radius'] < math.inf:
        raise ValueError(f'{label}: the tire radius must be larger than the positive rim radius')
    result = dict(options, nodeWeight=tire_mass / (2 * options['numRays']),
                  hubNodeWeight=metal_mass / (2 * options['numRays']))
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    offset = center - origin
    radial_offset = offset - axis * np.dot(axis, offset)
    cad_spin = float(axis @ inertia @ axis + total * np.dot(radial_offset, radial_offset))
    hub_spin = metal_mass * result['hubRadius']**2
    ring_spin = hub_spin + tire_mass * result['radius']**2
    report = dict(model='cad_body_roles', bodies=bodies, role_mass_kg=masses, tire_mass_kg=tire_mass,
                  rotating_metal_mass_kg=metal_mass, generated_mass_kg=total, added_per_axle_node_kg=0.,
                  cad_spin_inertia_kg_m2=cad_spin, ring_spin_inertia_kg_m2=ring_spin,
                  spin_inertia_error_kg_m2=ring_spin-cad_spin, native_hub_inertia_kg_m2=hub_spin,
                  scope='CAD body masses are preserved at the specified tire and hub dimensions. Fixed rings approximate CAD inertia.')
    return result, report
