"""Reconcile a saved vehicle's numerical mass and screen read-only counterfactuals.

Consumes an existing production manifest and its matching generated ZIP. It does
not edit captures, generate a tune, or qualify native dynamics. Optional analytic
expectations must describe the same assembly in the same SI coordinate frame.
"""
import argparse
import contextlib
import copy
import csv
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import platform
import sys
from types import SimpleNamespace
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'beamng.cad/FramePipeline'),
               str(ROOT / 'dependencies/cad-calibration/Test Harness')]
spec = importlib.util.spec_from_file_location('mass_feasibility', ROOT / 'tools/audit-mass-feasibility.py')
feasibility = importlib.util.module_from_spec(spec)
spec.loader.exec_module(feasibility)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def positive(value, label, zero=False):
    value = float(value)
    if not math.isfinite(value) or (value < 0 if zero else value <= 0):
        raise ValueError('Invalid ' + label)
    return value


def table_rows(table):
    """Expand JBeam section defaults without modifying the source document."""
    if not table or not isinstance(table[0], list):
        raise ValueError('Missing JBeam table header')
    defaults = {}
    for row in table[1:]:
        if isinstance(row, dict):
            defaults.update(row)
        elif isinstance(row, list):
            options = defaults | (row[-1] if isinstance(row[-1], dict) else {})
            yield (row[:-1] if isinstance(row[-1], dict) else row), options
        else:
            raise ValueError('Invalid JBeam table row')


def load_part(manifest, archive):
    from vehicle_revisions import physical_snapshot
    name = manifest['vehicle_directory'].rstrip('/') + '/' + manifest['main_jbeam']
    with zipfile.ZipFile(archive) as source:
        names = source.namelist()
        if len(set(names)) != len(names) or names.count(name) != 1:
            raise ValueError('Archive must contain exactly one matching main JBeam')
        contents = {n:source.read(n) for n in names if n.endswith(('.jbeam', '.lua', '.pc'))}
        raw = contents[name]
    seal = manifest.get('physics_sha256')
    if not seal or physical_snapshot(contents, manifest)['sha256'] != seal:
        raise ValueError('Archive does not match the production physics seal')
    document = json.loads(raw)
    if set(document) != {manifest['main_part']}:
        raise ValueError('Audit requires a single generated main part')
    part = document[manifest['main_part']]
    actual = {}
    for row, options in table_rows(part['nodes']):
        if len(row) != 4 or row[0] in actual:
            raise ValueError('Duplicate or malformed explicit node')
        actual[row[0]] = dict(position=row[1:], mass_kg=positive(options['nodeWeight'], 'node mass'))
    if set(actual) != set(manifest['nodes']):
        raise ValueError('Archive/manifest node identities differ')
    for name, node in actual.items():
        expected = manifest['nodes'][name]
        feasibility.close(node['mass_kg'], expected['mass_kg'], name + ' archive mass')
        if not np.allclose(node['position'], expected['position'], rtol=0, atol=1e-10):
            raise ValueError('Archive/manifest position differs: ' + name)
    return part, hashlib.sha256(raw).hexdigest()


def ring_body(row, options, positions):
    """Two tire rings and two hub rings; no offsets or generated hubcaps."""
    if len(row) != 8:
        raise ValueError('Unsupported pressure wheel header/layout')
    for key in ('wheelOffset', 'hubOffset', 'tireOffset', 'hubRadiusOffset', 'wheelOffset:'):
        if options.get(key, 0) != 0:
            raise ValueError('Unsupported wheel offset: ' + key)
    if options.get('enableHubcaps') or not options.get('hasTire', True):
        raise ValueError('Audit requires tire and hub rings without hubcaps')
    rays = positive(options['numRays'], 'ray count')
    if rays != int(rays) or rays < 3:
        raise ValueError('Wheel requires an integer ray count >= 3')
    tire, hub = [positive(options[k], k) for k in ('nodeWeight', 'hubNodeWeight')]
    radius, hub_radius, width, hub_width = [positive(options[k], k)
        for k in ('radius', 'hubRadius', 'tireWidth', 'hubWidth')]
    a, b = [np.asarray(positions[n], float) for n in row[3:5]]
    axis = b - a
    axis /= positive(np.linalg.norm(axis), 'wheel axis length')
    axial = 2 * rays * (tire * radius**2 + hub * hub_radius**2)
    transverse = axial / 2 + 2 * rays * (tire * (width/2)**2 + hub * (hub_width/2)**2)
    tensor = transverse * np.eye(3) + (axial-transverse) * np.outer(axis, axis)
    return dict(mass_kg=2*rays*(tire+hub), center_m=((a+b)/2).tolist(),
        inertia_kg_m2=tensor.tolist(), num_rays=int(rays), generated_node_count=4*int(rays),
        tire_node_mass_kg=tire, hub_node_mass_kg=hub, axial_inertia_kg_m2=axial,
        transverse_inertia_kg_m2=transverse, radius_m=radius)


def parallel_axis(mass, position):
    p = np.asarray(position, float)
    return mass * (np.dot(p, p) * np.eye(3) - np.outer(p, p))


def moments(positions, weights, bodies=()):
    """Independent additive moments; tensors use negative products of inertia."""
    mass = 0.
    first = np.zeros(3)
    inertia_origin = np.zeros((3, 3))
    for name, value in weights.items():
        value = positive(value, 'point mass', zero=True)
        point = np.asarray(positions[name], float)
        if point.shape != (3,) or not np.isfinite(point).all():
            raise ValueError('Invalid point position')
        mass += value
        first += value * point
        inertia_origin += parallel_axis(value, point)
    for body in bodies:
        value = positive(body['mass_kg'], 'body mass', zero=True)
        point = np.asarray(body['center_m'], float)
        tensor = np.asarray(body['inertia_kg_m2'], float)
        if point.shape != (3,) or tensor.shape != (3, 3) or not np.isfinite([*point, *tensor.flat]).all():
            raise ValueError('Invalid body moments')
        if not np.allclose(tensor, tensor.T, rtol=0, atol=1e-10) or np.linalg.eigvalsh(tensor)[0] < -1e-9:
            raise ValueError('Invalid body inertia')
        if value == 0 and np.any(tensor):
            raise ValueError('Massless body has inertia')
        mass += value
        first += value * point
        inertia_origin += tensor + parallel_axis(value, point)
    if mass <= 0:
        return dict(mass_kg=0., center_m=None, inertia_origin_kg_m2=inertia_origin.tolist(), inertia_com_kg_m2=None)
    center = first / mass
    tensor = inertia_origin - parallel_axis(mass, center)
    return dict(mass_kg=mass, center_m=center.tolist(), inertia_origin_kg_m2=inertia_origin.tolist(),
                inertia_com_kg_m2=tensor.tolist(), principal_inertias_kg_m2=np.linalg.eigvalsh(tensor).tolist())


def axle_loads(body, front, rear, gravity=9.80665):
    """Level-ground axle statics; no unsupported per-corner load split."""
    span = positive(rear-front, 'front-to-rear Y span')
    if body['center_m'] is None:
        return dict(front_kg=0., rear_kg=0., front_n=0., rear_n=0., front_fraction=None)
    fraction = (rear-body['center_m'][1])/span
    mass = body['mass_kg']
    return dict(front_kg=mass*fraction, rear_kg=mass*(1-fraction),
                front_n=gravity*mass*fraction, rear_n=gravity*mass*(1-fraction), front_fraction=fraction)


def category(reasons):
    # Exclusive attribution only; retain every original reason on the node row.
    suffixes = {r.split(':', 1)[-1] for r in reasons if r[:3] in ('FL:', 'FR:', 'RL:', 'RR:')}
    if suffixes & {'axis_in', 'axis_out'}:
        return 'wheel_axis'
    hardpoints = {'lower_ball', 'upper_ball', 'lower_inner_front', 'lower_inner_rear',
        'upper_inner_front', 'upper_inner_rear', 'tie_inner', 'tie_outer', 'shock_top',
        'shock_bottom', 'hinge_inner', 'hinge_outer'}
    if suffixes & hardpoints:
        return 'suspension_hardpoint'
    if any(r in ('shaft endpoint', 'driveline shaft joint', 'driveline sliding interface') for r in reasons):
        return 'shaft_endpoint'
    if suffixes & {'nodeArm', 'torqueArm', 'torqueArm2', 'torqueCoupling'} or 'engine torque reaction' in reasons:
        return 'torque_reaction'
    if any(r.startswith('loaded spherical support:') for r in reasons):
        return 'spherical_parent_support'
    if any(r.startswith('steering rack') for r in reasons):
        return 'rack_interface'
    return 'other_loaded' if reasons else 'unloaded'


def subsystem(role):
    from driveline import drive_role
    if role == 'frame':
        return 'frame'
    if drive_role(role):
        return 'powertrain'
    if role.endswith('_wheel'):
        return 'wheels'
    if role.startswith(('fl_', 'fr_')) or role == 'steering_rack':
        return 'front_suspension_and_steering'
    if role.startswith(('rl_', 'rr_')):
        return 'rear_suspension'
    return 'body_and_accessories'


def owner_ring(owner, roles, rings):
    role = roles.get(owner, '')
    if not role.endswith('_wheel'):
        return None
    corner = role.removesuffix('_wheel').upper()
    if corner not in rings:
        raise ValueError('Unsupported wheel component role: '+role)
    return rings[corner]


def fixed_coefficient_screen(part, positions, weights):
    """Reuse the shipped tangent operator without allowing coefficient changes."""
    from rigid_bracing import budget_connections
    if part.get('cadConstraintGroups'):
        raise ValueError('Fixed-coefficient diagnostic does not support coupled constraint groups')
    trial = copy.deepcopy(part)
    for section in ('beams', 'hydros', 'torsionbars', 'slidenodes'):
        if section in trial:
            trial[section] = [trial[section][0], *[r+[o] for r, o in table_rows(trial[section])]]
    for section in ('beams', 'hydros'):
        for row, options in table_rows(trial.get(section, [['id1:', 'id2:']])):
            if len(row) != 2:
                raise ValueError('Unsupported explicit beam columns')
            if options.get('beamType', '|NORMAL') not in ('|NORMAL', '|BOUNDED'):
                raise ValueError('Unsupported explicit beam tangent')
            if options.get('beamPrecompressionTime') and options.get('beamType', '|NORMAL') != '|BOUNDED':
                raise ValueError('Time-dependent precompression requires native state')
            if options.get('beamType', '|NORMAL') == '|NORMAL' and options.get('beamPrecompression', 1.) != 1.:
                raise ValueError('Prestressed normal beams require a separate equilibrium/tangent audit')
            for key in ('beamSpring', 'beamDamp'):
                positive(options.get(key, 0), key, zero=True)
    for section, width, keys in (('torsionbars', 4, ('spring', 'damp')), ('slidenodes', 2, ('spring',))):
        for row, options in table_rows(trial.get(section, [[]])):
            if len(row) != width:
                raise ValueError('Unsupported '+section+' columns')
            for key in keys:
                positive(options[key], section+' '+key, zero=True)
    before = copy.deepcopy(trial)
    nodes = {n: dict(position=positions[n], options={'nodeWeight': positive(v, 'screen mass')}) for n, v in weights.items()}
    # With no selected adjustable beam and a deliberately unreachable cap, the
    # production routine evaluates its matrix but cannot tune these coefficients.
    with contextlib.redirect_stdout(io.StringIO()):
        receipt = budget_connections(trial, nodes, [], limit=1e100)
    if trial != before or receipt['limited_connections']:
        raise ValueError('Read-only screen attempted to change a constraint')
    value = positive(receipt['final_step_eigenvalue'], 'step eigenvalue', zero=True)
    return dict(step_seconds=receipt['step_seconds'], step_eigenvalue=value,
        production_screen_limit=3.2, within_explicit_tangent_limit=value <= 3.2,
        maximum_uniform_coefficient_multiplier=3.2/value if value > 0 else None,
        native_stability='unqualified', coefficients_changed=False,
        exclusions=['pressure-wheel generated graph', 'contact and friction', 'nonlinear stops',
                    'filtered coilover state', 'finite motion and damage'])


def audit(manifest_path, archive, expectations=None, floors=(0., .25, .5, 1., 1.5, 2.)):
    m = json.loads(Path(manifest_path).read_bytes())
    allocation, extra, ring_mass = feasibility.recover(m)
    ledger = m['numerical_mass']
    # This study reverses floor additions, not later representation transfers.
    if ledger.get('spectral_mass_increments') or ledger.get('redistribution'):
        raise ValueError('Floor counterfactual requires a ledger before spectral additions/redistribution')
    if ledger['policy'] != 'reported_ballast':
        raise ValueError('Floor counterfactual requires reported_ballast input')
    part, jbeam_sha = load_part(m, archive)
    positions = {n: v['position'] for n, v in m['nodes'].items()}
    current = {n: v['mass_kg'] for n, v in m['nodes'].items()}
    original = {n: sum(a.get(n, 0) for a in allocation.values()) for n in positions}
    rings = {}
    for row, options in table_rows(part['pressureWheels']):
        if row[0] in rings:
            raise ValueError('Duplicate pressure wheel')
        rings[row[0]] = ring_body(row, options, positions)
    if set(rings) != set(m['wheels']):
        raise ValueError('Archive/manifest wheel identities differ')
    for name, body in rings.items():
        wheel = m['wheels'][name]
        feasibility.close(body['mass_kg'], wheel['wheel_mass_kg'], name+' rings')
        feasibility.close(wheel['wheel_mass_kg'], wheel['cad_wheel_mass_kg'], name+' unchanged ring allocation')
        if (wheel['mass_allocation']['support_mass_source'] != 'separate_reported_ballast'
                or wheel['mass_allocation'].get('added_per_axle_node_kg', 0) != 0):
            raise ValueError('Unsupported wheel mass transfer')
    feasibility.close(sum(w['mass_kg'] for w in rings.values()), ring_mass, 'all rings')
    if set(rings) != {'FL', 'FR', 'RL', 'RR'}:
        raise ValueError('Axle diagnostic requires FL, FR, RL and RR')
    front, rear = [np.mean([rings[k]['center_m'][1] for k in names]) for names in (('FL', 'FR'), ('RL', 'RR'))]
    for names in (('FL', 'FR'), ('RL', 'RR')):
        if abs(rings[names[0]]['center_m'][1]-rings[names[1]]['center_m'][1]) > 1e-7:
            raise ValueError('Axles must be aligned with the X axis')
    bodies = rings.values()
    properties = dict(source_discrete=moments(positions, original, bodies),
                      generated=moments(positions, current, bodies),
                      numerical_addition=moments(positions, {n:current[n]-original[n] for n in current}))
    reference = None
    if expectations:
        reference = json.loads(Path(expectations).read_bytes())
        source = moments({}, {}, reference['components'].values())
        expected = reference['assembly']
        for actual, wanted in ((source['mass_kg'], expected['mass_kg']),
            *zip(source['center_m'], expected['center_m']),
            *zip(np.array(source['inertia_com_kg_m2']).flat, np.array(expected['inertia_kg_m2']).flat)):
            feasibility.close(actual, wanted, 'independent analytic component assembly')
        feasibility.close(source['mass_kg'], m['cad_dry_mass_kg'], 'analytic/source mass')
        if {o for o,v in reference['components'].items() if v['mass_kg'] > 0} != set(allocation):
            raise ValueError('Analytic component identities differ')
        for owner, values in allocation.items():
            ring = owner_ring(owner, m['component_roles'], rings)
            feasibility.close(sum(values.values()) + (ring['mass_kg'] if ring else 0),
                              reference['components'][owner]['mass_kg'], owner+' analytic mass')
        properties['analytic_continuum'] = source
    for value in properties.values():
        value['static_axle_loads'] = axle_loads(value, front, rear)
    components, node_rows, categories, subsystems = [], [], {}, {}
    for owner, values in allocation.items():
        role = m['component_roles'].get(owner, 'unknown')
        row = dict(owner=owner, role=role, subsystem=subsystem(role),
            source_explicit_kg=sum(values.values()), numerical_kg=extra[owner],
            generated_explicit_kg=sum(m['mass_allocations'][owner].values()))
        ring = owner_ring(owner, m['component_roles'], rings)
        row['ring_mass_kg'] = ring['mass_kg'] if ring else 0.
        row['source_discrete_moments'] = moments(positions, values, [ring] if ring else [])
        row['generated_moments'] = moments(positions, m['mass_allocations'][owner], [ring] if ring else [])
        row['analytic_continuum'] = reference['components'].get(owner) if reference else None
        components.append(row)
        subsystems[row['subsystem']] = subsystems.get(row['subsystem'], 0.) + extra[owner]
    feasibility.close(sum(r['source_explicit_kg']+r['ring_mass_kg'] for r in components), m['cad_dry_mass_kg'], 'all source component masses')
    feasibility.close(sum(r['generated_explicit_kg']+r['ring_mass_kg'] for r in components), m['expected_dry_mass_kg'], 'all generated component masses')
    base = positive(ledger['target_kg'], 'loaded floor')
    for name in sorted(positions):
        row = ledger['nodes'].get(name, {})
        reasons = row.get('reasons', [])
        added = current[name]-original[name]
        if row:
            feasibility.close(original[name], row['cad_assembled_mass_kg'], name+' original mass')
            feasibility.close(added, max(0, row['target_kg']-original[name]), name+' floor decision')
        kind = category(reasons)
        categories[kind] = categories.get(kind, 0.) + added
        node_rows.append(dict(node=name, category=kind, source_kg=original[name],
            target_kg=row.get('target_kg'), numerical_kg=added, generated_kg=current[name],
            position_m=positions[name], reasons=reasons,
            added_by_component_kg=row.get('added_by_component_kg', {})))
    for group in (categories, subsystems):
        feasibility.close(sum(group.values()), ledger['added_mass_kg'], 'exclusive grouping')
    target = {n: row['target_kg'] for n, row in ledger['nodes'].items()}
    baseline_screen = fixed_coefficient_screen(part, positions, current)
    recorded = m['connection_budget']['final_step_eigenvalue']
    if abs(baseline_screen['step_eigenvalue']-recorded) > 2e-6*max(1., abs(recorded)):
        raise ValueError('Recomputed tangent does not match generation receipt')
    studies = []
    for floor in sorted(set([base, *floors])):
        floor = positive(floor, 'counterfactual floor', zero=True)
        weights = {n: max(value, target.get(n, 0)*floor/base) for n, value in original.items()}
        body = moments(positions, weights, bodies)
        body['static_axle_loads'] = axle_loads(body, front, rear)
        studies.append(dict(floor_scale=floor/base, base_floor_equivalent_kg=floor,
            numerical_mass_kg=sum(weights.values())-sum(original.values()), mass_properties=body,
            screen=fixed_coefficient_screen(part, positions, weights)))
    bounds = {name: feasibility.bound(positions, allocation, target, order)
        for name, order in (('mass_only', 1), ('mass_com', 4), ('discrete_mass_com_inertia', 10))}
    # Reuse the production optional fitter with its donor protection. Freeze all
    # rack owners conservatively: the manifest does not export split ownership.
    from support_mass_fit import redistribute
    frozen = [o for o in allocation if m['component_roles'].get(o) == 'steering_rack']
    graph = SimpleNamespace(nodes={n:dict(position=p, options={'nodeWeight': original[n]}) for n, p in positions.items()},
        mass_allocations=copy.deepcopy(allocation), rigid_member_allocations={o:dict(owner=o) for o in frozen})
    try:
        fit = redistribute(graph, target, .25)
    except ValueError as error:
        fit = dict(status='rejected_by_production_fitter', error=str(error),
            minimum_donor_mass_kg=.25, frozen_split_owners=frozen,
            interpretation='Original allocations plus free shortfall variables are a feasible mathematical witness. A solver refusal does not establish mathematical infeasibility.',
            native_stability='unqualified')
    else:
        fit['status'] = 'allocation_fit_only'
        redistributed = {n:sum(a.get(n, 0) for a in graph.mass_allocations.values()) for n in positions}
        for owner in allocation:
            if not allocation[owner]:
                continue
            before, after = [moments(positions, a) for a in (allocation[owner], graph.mass_allocations[owner])]
            if not np.allclose(before['inertia_origin_kg_m2'], after['inertia_origin_kg_m2'], rtol=1e-7, atol=1e-7):
                raise ValueError('Redistribution changed owner inertia: '+owner)
            if not np.allclose(before['center_m'], after['center_m'], rtol=0, atol=1e-7):
                raise ValueError('Redistribution changed owner COM: '+owner)
            feasibility.close(before['mass_kg'], after['mass_kg'], owner+' redistributed mass')
        fit_weights = {n:max(v, target.get(n, 0)) for n, v in redistributed.items()}
        fit['numerical_mass_kg'] = sum(fit_weights.values())-sum(original.values())
        fit['mass_properties'] = moments(positions, fit_weights, bodies)
        fit['mass_properties']['static_axle_loads'] = axle_loads(fit['mass_properties'], front, rear)
        fit['screen'] = fixed_coefficient_screen(part, positions, fit_weights)
        fit['scope'] += ' Conservative rack freeze; allocation-only study, not a fully refitted vehicle.'
    ray_study = {n:[dict(num_rays=r, generated_node_count=4*r,
        tire_node_mass_kg=w['tire_node_mass_kg']*w['num_rays']/r,
        hub_node_mass_kg=w['hub_node_mass_kg']*w['num_rays']/r,
        mass_kg=w['mass_kg'], axial_inertia_kg_m2=w['axial_inertia_kg_m2'],
        transverse_inertia_kg_m2=w['transverse_inertia_kg_m2'],
        circular_chord_sagitta_m=w['radius_m']*(1-math.cos(math.pi/r)),
        fixed_local_coefficient_to_mass_ratio_relative=r/w['num_rays']) for r in (12, 16, 24, 32)] for n,w in rings.items()}
    from importlib.metadata import version
    dependencies = [Path(__file__), ROOT/'tools/audit-mass-feasibility.py',
        ROOT/'beamng.cad/FramePipeline/rigid_bracing.py', ROOT/'beamng.cad/FramePipeline/support_mass_fit.py',
        ROOT/'beamng.cad/FramePipeline/driveline.py', ROOT/'beamng.cad/FramePipeline/vehicle_revisions.py']
    return dict(format='beamng.cad.numerical-mass-audit/1',
        inputs=dict(manifest_sha256=sha(manifest_path), archive_sha256=sha(archive), jbeam_sha256=jbeam_sha,
                    analytic_expectations_sha256=sha(expectations) if expectations else None,
                    physics_sha256=m.get('physics_sha256'), project_fingerprint=m.get('project_fingerprint')),
        implementation={p.relative_to(ROOT).as_posix():sha(p) for p in dependencies},
        runtime=dict(python=platform.python_version(), numpy=version('numpy'), scipy=version('scipy')),
        mass_properties=properties, wheel_rings=rings, components=components, nodes=node_rows,
        numerical_kg_by_subsystem=subsystems, numerical_kg_by_exclusive_node_category=categories,
        generation_decisions=dict(policy=ledger['policy'], base_floor_kg=base,
            loaded_nodes=len(target), nodes_receiving_addition=sum(r['numerical_kg']>1e-10 for r in node_rows),
            unloaded_nodes=len(positions)-len(target),
            base_floor_addition_kg=sum(max(0,base-original[n]) for n in target),
            target_boost_addition_kg=sum(max(0,target[n]-original[n])-max(0,base-original[n]) for n in target),
            wishbone_geometry_conditioning=ledger.get('wishbone_geometry_conditioning'),
            redistribution=None, spectral_addition_kg=0., wheel_mass_transfer_kg=0.),
        recorded_connection_budget=m['connection_budget'], baseline_screen=baseline_screen,
        floor_counterfactuals=studies, optimistic_fixed_layout_bounds=bounds,
        protected_donor_redistribution=fit, ring_discretization=ray_study,
        assumptions=dict(coordinates='m; X lateral, Y rearwards, Z upwards; tensors kg*m^2',
            axle_statics='Level ground, gravity 9.80665 m/s^2; no per-corner compliance assumption',
            axle_y_m=dict(front=float(front), rear=float(rear)),
            category_precedence='wheel axis, suspension hardpoint, shaft endpoint, torque reaction, spherical parent, rack, other; reasons retain overlaps',
            floor_study='Scale all recorded target floors uniformly; hold positions, springs, damping, wheel rings and ownership fixed. No export.',
            bounds='Optimistic: donors may become massless; split owners may mix; stiffness/timestep/native response omitted.',
            ray_study='Ideal uniform rings; fixed total mass, widths and radii. Chord error is geometric, not a contact or tire stiffness model.'),
        native_stability='unqualified', physical_qualification=False, production_change_proposed=False)


def write_report(result, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    (output/'analysis.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    for name in ('nodes', 'components'):
        rows = result[name]
        with (output/(name+'.csv')).open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({k:json.dumps(v, sort_keys=True) if isinstance(v, (dict,list)) else v for k,v in row.items()} for row in rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--expectations', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--floors', type=float, nargs='+', default=[0, .25, .5, 1, 1.5, 2])
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a fresh output directory')
    result = audit(args.manifest, args.archive, args.expectations, args.floors)
    write_report(result, args.output)
    print(json.dumps({k:v['mass_kg'] for k,v in result['mass_properties'].items()}))


if __name__ == '__main__':
    main()
