"""Reviewed, project-scoped inputs to the assembled vehicle build."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import numpy as np
from scipy.optimize import minimize
from frame_harness.torsion import columns


FORMAT = 'beamng-cad-vehicle-calibration'
HASH = re.compile(r'[0-9a-f]{64}\Z')
FIT_KEYS = ('MvpRole', 'Template', 'Configuration', 'MassPolicy', 'CustomMassKg', 'SurfaceMassMode', 'Thickness',
            'Representation', 'VisualParentId', 'VisualParentMemberId', 'WheelBodyRoles', 'CoiloverMassMaterials',
            'CoiloverSpring', 'Hull', 'Spacing', 'Method', 'Alpha', 'WrapOffset', 'FrameAttachment', 'WeldSeams',
            'SurfaceMaterialFallback', 'BodyMaterialFallbacks')
MESH_KEYS = ('Id', 'BodyKind', 'MassKg', 'DensityKgM3', 'SurfaceAreaM2', 'NativeCenterAssembly',
             'NativeAxesAssembly', 'NativeUnitDensityProperties', 'ProjectBodyMaterial')


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return sha256(encoded(value)).hexdigest()


def number(value, context, minimum=0, maximum=1e30):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f'Vehicle calibration has an invalid {context}')
    return value


def local_name(name, namespace):
    return name.removeprefix(namespace+'__')


def capacity_value(current, requested):
    # The upstream capacity fit can already apply the same floor. Canonicalize
    # the difference between independently computed roundoff-level values.
    return requested if math.isclose(current, requested, rel_tol=1e-9) else max(current, requested)


def normalized_frame(part, namespace, capacity=None):
    from vehicle_revisions import VISUAL_SECTIONS

    def normalized(value):
        if isinstance(value, str):
            return local_name(value, namespace)
        if isinstance(value, list):
            return [normalized(item) for item in value]
        if isinstance(value, dict):
            return {local_name(key, namespace): normalized(item) for key, item in value.items()}
        return value

    result = normalized({key: value for key, value in part.items() if key not in VISUAL_SECTIONS})
    for section, width, damping in (('beams', 2, 'beamDamp'), ('torsionbars', 4, 'damp')):
        for row in result.get(section, [])[1:]:
            if not isinstance(row, list) or len(row) <= width or not isinstance(row[-1], dict):
                continue
            options = row[-1]
            if damping in options:
                options[damping] = float(format(options[damping], '.10g'))
            floor = (capacity or {}).get('|'.join(row[:width]), {})
            for key, requested in floor.items():
                options[key] = capacity_value(options.get(key, 0.), requested)
    return result


def input_seals(project, definition, frame, reference, namespace, capacity=None, *, precision_version=1):
    """Seal physical contents independently of export directory and package name."""
    from auto_connect import mount_geometry_hash, read_mount_meshes

    def seal_component(component):
        data = {key: component[key] for key in FIT_KEYS if component.get(key) is not None}
        if data.get('BodyMaterialFallbacks'):
            data['BodyMaterialFallbacks'] = sorted(data['BodyMaterialFallbacks'], key=lambda entry: entry['BodyId'])
        if component.get('_AttachmentAppearanceOnly'):
            return digest(data | {'appearance_only': True})
        meshes = read_mount_meshes(component)
        # Native properties can differ in the last digits between CAD exports.
        # Keep eight significant digits, well below the build comparison tolerances.
        def precision(value):
            if isinstance(value, list):
                return [precision(item) for item in value]
            return float(format(value, '.8g')) if isinstance(value, float) else value

        properties = []
        for mesh, _ in meshes:
            row = {key: precision(mesh[key]) for key in MESH_KEYS if mesh.get(key) is not None}
            native = row.get('NativeUnitDensityProperties')
            if precision_version == 2 and native and len(native) == 12:
                # Products of inertia near zero carry absolute roundoff from
                # SolidWorks. Scale the cutoff to this body's principal size.
                noise = max(abs(moment) for moment in native[6:9]) * 1e-10
                native[9:12] = [0. if abs(product) <= noise else product for product in native[9:12]]
            properties.append(row)
        return digest(dict(options=data, mesh=mount_geometry_hash(meshes),
                           properties=sorted(properties, key=lambda mesh: mesh['Id'])))

    components = [*project['Components'], *(project.get('JointWorkspace') or {}).get('Members', [])]
    return dict(components={item['Id']:seal_component(item) for item in components},
                definition=digest({key: value for key, value in definition.items() if key != 'joint_authoring_sha256'}),
                frame=digest(normalized_frame(frame, namespace, capacity)), reference=digest(reference))


def parse(raw):
    value = json.loads(raw.decode('utf-8-sig'))
    if (not isinstance(value, dict) or value.get('format') != FORMAT
            or type(value.get('version')) is not int or value['version'] not in (1, 2, 3, 4)):
        raise ValueError('Choose a supported vehicle calibration record (version 1–4)')
    if not isinstance(value.get('name'), str) or not value['name'].strip():
        raise ValueError('Vehicle calibration needs a name')
    try:
        version = value.get('input_precision_version', 1)
        if type(version) is not int or version not in (1, 2):
            raise ValueError('Unsupported vehicle calibration input precision version')
        seals = value['inputs']
        if any(not HASH.fullmatch(seals[key]) for key in ('definition', 'frame', 'reference')):
            raise ValueError('Vehicle calibration is missing a physical input fingerprint')
        if not seals['components'] or any(not HASH.fullmatch(item) for item in seals['components'].values()):
            raise ValueError('Vehicle calibration is missing a component fingerprint')
        mass = value['mass']
        number(mass['loaded_kg'], 'loaded node mass', .01, 100)
        number(mass['wheel_kg'], 'wheel support mass', .01, 100)
        for role, weight in mass['hardpoints_kg'].items():
            if role not in ('upper_ball', 'upper_inner_front', 'upper_inner_rear'):
                raise ValueError('Invalid calibrated mass target: '+role)
            number(weight, 'hardpoint mass', .01, 100)
        if mass['upright'] != 'hardpoint_lumped':
            raise ValueError('Unsupported calibrated upright representation')
        steering = value['steering']
        for axle in ('front_damping', 'rear_damping'):
            number(steering[axle], axle, 0, 10000)
        if value['version'] >= 2:
            number(steering['front_damping_cap'], 'front damping cap', 0, steering['front_damping'])
        elif 'front_damping_cap' in steering:
            raise ValueError('A front damping cap requires vehicle calibration version 2')
        if value['version'] == 4:
            release = steering['front_damper_release']
            spring = number(release['spring_nm_per_rad'], 'pivot release spring')
            angle = number(release['break_rotation_rad'], 'pivot release rotation', 0, math.pi)
            if not np.float32(spring) or not np.float32(spring * angle):
                raise ValueError('Pivot release needs a positive native spring and break torque')
        elif 'front_damper_release' in steering:
            raise ValueError('Front damper release requires vehicle calibration version 4')
        if value['version'] >= 3:
            number(value['frame_tear_extension_ratio'], 'frame tear extension ratio', 0, 1)
            if value['frame_tear_extension_ratio'] == 0:
                raise ValueError('Frame tear extension ratio must be positive')
        elif 'frame_tear_extension_ratio' in value:
            raise ValueError('Frame tear extension ratio requires vehicle calibration version 3')
        if 'frame_fracture_paths' in value:
            if value['version'] < 3:
                raise ValueError('Frame fracture paths require calibrated frame tearing')
            from frame_fracture import validate as validate_fracture_paths
            validate_fracture_paths(value['frame_fracture_paths'])
        if 'pickup_angular_mode' in value:
            from pickup_angular import validate as validate_pickup_mode
            validate_pickup_mode(value['pickup_angular_mode'])
        if 'angular_brace_limits' in value:
            if value['version'] < 3:
                raise ValueError('Angular brace limits require vehicle calibration version 3')
            limits = value['angular_brace_limits']
            onset = number(limits['yield_rotation_rad'], 'brace yield rotation', 0, math.pi)
            failure = number(limits['break_rotation_rad'], 'brace break rotation', 0, math.pi)
            rows = limits['rows']
            if not (0 < onset < failure and isinstance(rows, list) and rows):
                raise ValueError('Angular brace limits need positive ordered rotations and selected rows')
            if any(not isinstance(row, str) or len(row.split('|')) != 4 or '' in row.split('|')
                   or len(set(row.split('|'))) != 4 for row in rows) or len(set(rows)) != len(rows):
                raise ValueError('Invalid or duplicate calibrated angular brace')
        number(steering['rack_multiplier'], 'rack multiplier', .01, 10)
        for row, properties in value['internal_capacity'].items():
            keys = {2: {'beamDeform', 'beamStrength'}, 4: {'deform', 'strength'}}.get(len(row.split('|')))
            if keys is None or set(properties) != keys:
                raise ValueError('Invalid calibrated capacity row: '+row)
            for key, limit in properties.items():
                number(limit, key, 0)
        for row, spring in value['rear_pickups'].items():
            if len(set(row.split('|'))) != 2:
                raise ValueError('Invalid calibrated rear pickup pair: '+row)
            number(spring, 'rear pickup stiffness', 0, 1e9)
        count = value['remove_frame_support_links']
        if type(count) is not int or count < 0:
            raise ValueError('Vehicle calibration needs a nonnegative support link removal count')
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError('Vehicle calibration has incomplete or malformed settings') from error
    return value


def load(project, project_path):
    selected = project.get('VehicleCalibration')
    if not selected:
        return None, None, None
    name = selected.get('File') or ''
    if not name or Path(name).name != name:
        raise ValueError('Vehicle calibration must be stored beside the project. Choose the record again in Build.')
    path = Path(project_path).resolve().parent/name
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ValueError('Vehicle calibration file is missing. Choose the record again in Build.') from error
    if sha256(raw).hexdigest() != selected.get('Sha256'):
        raise ValueError('Selected vehicle calibration changed. Review and choose the record again in Build.')
    return parse(raw), raw, path


def validate_inputs(profile, project, definition, frame, reference, namespace):
    actual = input_seals(project, definition, frame, reference, namespace, profile['internal_capacity'],
                         precision_version=profile.get('input_precision_version', 1))
    expected = profile['inputs']
    labels = {'definition': 'resolved joints, steering, driveline or fasteners',
              'frame': 'calibrated frame physics', 'reference': 'frame calibration load cases'}
    changed = [label for key, label in labels.items() if actual[key] != expected[key]]
    owners = [*project['Components'], *(project.get('JointWorkspace') or {}).get('Members', [])]
    names = {item['Id']: item.get('Name') or item['Id'] for item in owners}
    changed.extend(names.get(owner, owner) for owner in sorted(actual['components'].keys() | expected['components'].keys())
                   if actual['components'].get(owner) != expected['components'].get(owner))
    if changed:
        raise ValueError('Vehicle calibration needs review. Changed inputs: '+', '.join(changed)+'.')


def calibrated_definition(definition, profile):
    mass = profile['mass']
    return definition | {'parameters': definition.get('parameters', {}) | dict(
        minimum_loaded_node_kg=mass['loaded_kg'], minimum_wheel_support_node_kg=mass['wheel_kg'],
        loaded_hardpoint_mass_targets_kg=mass['hardpoints_kg'], upright_representation=mass['upright'])}


def apply_frame_tearing(part, chassis_nodes, positions, extension_ratio):
    """Give calibrated frame links a finite tensile travel after first yield."""
    chassis = set(chassis_nodes)
    applied = 0
    defaults = {}
    for row in part['beams'][1:]:
        if isinstance(row, dict):
            defaults.update(row)
            continue
        a, b = row[:2]
        if a not in chassis or b not in chassis:
            continue
        options = defaults | (row[2] if len(row) > 2 else {})
        if (options.get('beamType', '|NORMAL') != '|NORMAL' or options.get('breakGroup')
                or options.get('beamPrecompression', 1) != 1):
            continue
        ultimate = options['beamStrength']
        if ultimate >= 1e30:
            continue  # Rigid support connections have no fitted rupture force.
        length = math.dist(positions[a]['position'], positions[b]['position'])
        force_scale = options['beamSpring'] * length
        if not (math.isfinite(force_scale) and force_scale > 0 and 0 < options['beamDeform'] <= ultimate):
            raise ValueError(f'Invalid calibrated frame beam for tensile tearing: {a}, {b}')
        if len(row) == 2:
            row.append({})
        # Equal extension and compression tangents preserve the elastic fit.
        # The former axial ultimate proxy caps hardening. A chord that shortens
        # can fold, while positive extension beyond the reviewed bound tears it.
        row[2].update(cadFrameTear=True, beamType='|ANISOTROPIC', springExpansion=options['beamSpring'],
                      dampExpansion=options['beamDamp'], transitionZone=0,
                      deformLimitExpansion=1 + extension_ratio,
                      deformLimitStress=ultimate, beamStrength=max(ultimate, force_scale),
                      beamLongBound=max(extension_ratio, ultimate / force_scale))
        applied += 1
    if not applied:
        raise ValueError('Reviewed frame tear setting found no calibrated frame beams')
    return dict(axial_beams=applied, minimum_tear_extension_ratio=extension_ratio)


def apply_angular_brace_limits(part, namespace, limits):
    """Translate reviewed equivalent rotation limits into native torques."""
    selected = set(limits['rows'])
    matched = {}
    for row in part.get('torsionbars', [])[1:]:
        if not isinstance(row, list):
            continue
        key = '|'.join(local_name(n, namespace) for n in row[:4])
        if key not in selected:
            continue
        options = row[-1]
        if (key in matched or not isinstance(options, dict) or options.get('spring', 0) <= 0
                or min(options.get('deform', 0), options.get('strength', 0)) < 1e30):
            raise ValueError('Expected one elastic angular brace with unrestricted capacity: '+key)
        matched[key] = options
    if matched.keys() != selected:
        raise ValueError('Selected angular braces are missing: '+', '.join(sorted(selected - matched.keys())))
    for options in matched.values():
        options['deform'] = options['spring'] * limits['yield_rotation_rad']
        options['strength'] = options['spring'] * limits['break_rotation_rad']
    return len(matched)


def damping_layout(nodes, allocation, points, anchors, axis):
    pivot_a, pivot_b = (points[key] for key in axis)
    xyz = {n: np.asarray(nodes[n]['position']) for n in {*allocation, pivot_a, pivot_b, *(points[k] for k in anchors)}}
    direction = xyz[pivot_b]-xyz[pivot_a]
    direction /= np.linalg.norm(direction)
    arms = [n for n in allocation if n not in (pivot_a, pivot_b)
            and np.linalg.norm(np.cross(xyz[n]-xyz[pivot_a], direction)) > .055
            and nodes[n]['options']['nodeWeight'] >= .3]
    levers = [points[key] for key in anchors]
    names = list(dict.fromkeys([*levers, pivot_a, pivot_b, *arms]))
    rows = [[n, pivot_a, pivot_b, arm] for n in levers for arm in arms]
    if not rows:
        raise ValueError('No loaded upright lever can apply the reviewed axis damping')
    matrix = columns(np.array([xyz[n] for n in names]), [[names.index(n) for n in row] for row in rows])
    matrix /= np.sqrt(np.repeat([nodes[n]['options']['nodeWeight'] for n in names], 3))[:, None]

    def objective(weights):
        return np.linalg.eigvalsh((matrix*weights)@matrix.T)[-1]

    fit = minimize(objective, np.full(len(rows), 1/len(rows)), bounds=[(0, 1)]*len(rows),
                   constraints=[dict(type='eq', fun=lambda weights: weights.sum()-1)], method='SLSQP',
                   options={'ftol': 1e-8, 'maxiter': 200})
    if not fit.success:
        raise ValueError('Upright axis damping fit failed: '+fit.message)
    weights = np.where(fit.x > .001, fit.x, 0)
    weights /= weights.sum()
    return [(row, float(weight)) for row, weight in zip(rows, weights) if weight]


def prepare_assembly(graph, corners, owners, profile, namespace):
    """Apply reviewed setup before the assembled tangent is limited."""
    part = graph.part
    settings = profile['steering']
    selected = []
    angular = {}
    for corner, wheel in corners.items():
        front = corner.startswith('F')
        amount = settings['front_damping' if front else 'rear_damping']
        anchors = ('lower_inner_front', 'lower_inner_rear') if front else ('trailing_ball', 'shock_bottom')
        axis = ('lower_ball', 'upper_ball') if front else ('carrier_axis_a', 'carrier_axis_b')
        owner = owners[corner.lower()+'_upright']['Id']
        layout = damping_layout(graph.nodes, graph.mass_allocations[owner], wheel['hardpoint_nodes'], anchors, axis)
        angular[corner] = options = []
        for row, weight in layout:
            option = dict(spring=0., damp=amount*weight, strength=1e30, deform=1e30)
            part['torsionbars'].append(row+[option])
            options.append(option)
            selected.append(option)
    hydros = [row[-1] for row in part['hydros'][1:] if isinstance(row, list)]
    for option in hydros:
        option['beamSpring'] *= settings['rack_multiplier']

    # Resolve only the named, sealed frame constraints. A missing or ambiguous
    # location cannot borrow a nearby beam or touch component/breakaway rows.
    frame = set(graph.frame_ids)
    rows_by_key = defaultdict(list)
    for section, width in (('beams', 2), ('torsionbars', 4)):
        for row in part[section][1:]:
            if isinstance(row, list) and set(row[:width]) <= frame:
                key = '|'.join(local_name(name, namespace) for name in row[:width])
                rows_by_key[key].append(row)
    for key, floor in profile['internal_capacity'].items():
        match = rows_by_key[key]
        if len(match) != 1 or match[0][-1].get('breakGroup'):
            raise ValueError('Calibrated capacity must match one internal frame constraint: '+key)
        option = match[0][-1]
        for name, value in floor.items():
            option[name] = capacity_value(option.get(name, 0.), value)

    frame_nodes = {local_name(name, namespace): name for name in frame}
    pairs = {frozenset(key.split('|')): rows for key, rows in rows_by_key.items() if '|' in key and key.count('|') == 1}
    staged = []
    for key, value in profile['rear_pickups'].items():
        labels = key.split('|')
        match = pairs.get(frozenset(labels), [])
        if len(match) != 1 or match[0][-1].get('breakGroup'):
            raise ValueError('Calibrated rear pickup must match one unbreakable frame link: '+key)
        target = match[0][-1]
        if (target.get('beamType', '|NORMAL') != '|NORMAL' or target.get('beamPrecompression', 1) != 1
                or target.get('beamStrength') != 1e30 or target.get('beamDeform') != 1e30):
            raise ValueError('Calibrated rear pickup is not a sealed normal frame link: '+key)
        option = dict(beamType='|NORMAL', beamSpring=value, beamDamp=0., beamStrength=1e30,
                      beamDeform=1e30, beamPrecompression=1, breakGroup='')
        extra = [*(frame_nodes[label] for label in labels), option]
        part['beams'].append(extra)
        selected.append(option)
        staged.append((key, extra, target))
    return selected, (angular, hydros, staged)


def finish_assembly(part, staged, steering, budget):
    angular, hydros, pickups = staged
    report = {}
    if 'front_damping_cap' in steering:
        cap = steering['front_damping_cap']
        before = {}
        for corner in ('FL', 'FR'):
            options = angular[corner]
            total = sum(option['damp'] for option in options)
            before[corner] = total
            if total > cap:
                # Each selected row is a passive, zero-spring pivot damper. Reducing
                # its coefficient can only lower the screened tangent in this mode.
                for option in options:
                    option['damp'] *= cap / total
                budget['final_step_eigenvalue_is_upper_bound'] = True
        report['front_damping_before_cap'] = before
    if 'front_damper_release' in steering:
        release = steering['front_damper_release']
        spring = release['spring_nm_per_rad']
        torque = spring * release['break_rotation_rad']
        # A native zero-spring bar can carry a damping impulse without reaching
        # an elastic torque threshold. Give it a small elastic travel witness.
        # Trading dt*k/2 of damping for k leaves dt²*k + 2*dt*c unchanged.
        reduction = budget['step_seconds'] * spring / 2
        options = angular['FL'] + angular['FR']
        if not angular['FL'] or not angular['FR'] or any(o['spring'] != 0 or o['damp'] < reduction for o in options):
            raise ValueError('Pivot release exceeds the screened front damper budget')
        for option in options:
            option.update(spring=spring, damp=option['damp']-reduction, strength=torque)
        report['front_damper_release'] = dict(rows=len(options), break_torque_nm=torque,
                                              damping_reduction_per_row=reduction)
    extra_ids = {id(row) for _, row, _ in pickups}
    for _, row, target in pickups:
        target['beamSpring'] += row[-1]['beamSpring']
    part['beams'] = [row for row in part['beams'] if id(row) not in extra_ids]
    return dict(report, damping={corner: sum(option['damp'] for option in options) for corner, options in angular.items()},
                rack_spring_n_m=[option['beamSpring'] for option in hydros],
                rear_pickup_added_n_m={key: row[-1]['beamSpring'] for key, row, _ in pickups})
