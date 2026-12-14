"""CAD endpoint driveline contract and deterministic native torque-tree compiler.

CAD ownership is independent of device identity. Connections join explicit
endpoints; a shaft is a physical edge, not a front/rear role. No point, axis,
ratio, support or connection is inferred from display geometry.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math
import re
import numpy as np

TYPES = {'engine': ('combustionEngine', 0, 1), 'clutch': ('centrifugalClutch', 1, 1),
         'cvt': ('cvtGearbox', 1, 1), 'reduction': ('shaft', 1, 1),
         'shaft': ('shaft', 1, 1), 'differential': ('differential', 1, 2),
         'splitter': ('splitShaft', 1, 2), 'wheel': ('shaft', 1, 0)}
CORNERS = ('FL', 'FR', 'RL', 'RR')
FIXED_AXIS_VERSION = 3
VERSIONS = (1, 2, FIXED_AXIS_VERSION)
SHAFT_ROLE = 'drive_shaft'
FIXED_AXIS_SCOPE = ('Each simplified shaft keeps its CAD pose independently of its port datums. Fixed-axis sections follow '
                    'the upstream housing and halfshafts follow suspension motion. Gaps and angles do not create physical joints.')


def drive_role(role):
    return role in ('engine','cvt','rear_diff','front_diff','rear_final_drive','front_propshaft','cvt_output_shaft','shaft_carrier',SHAFT_ROLE) or (role or '').endswith('_halfshaft')


def settings(value):
    return dict((v['Key'], v['Value']) for v in value) if isinstance(value, list) else dict(value or {})


def template_hub_endpoints(spec):
    if spec.get('version') != FIXED_AXIS_VERSION:
        return set()
    return {p['endpoint'] for d in spec.get('devices', []) if d.get('type')=='wheel' for p in d['ports']}


def _halfshaft_reaction_corners(spec):
    if spec.get('version') != FIXED_AXIS_VERSION:
        return {}
    devices = spec.get('devices', [])
    wheels = {p['endpoint']: d['wheel'] for d in devices
              if d.get('type') == 'wheel' and d.get('wheel') in CORNERS
              for p in d['ports'] if p.get('direction') == 'input' and p.get('endpoint')}
    outputs = {p['endpoint'] for d in devices if d.get('type') != 'engine'
               for p in d['ports'] if p.get('direction') == 'output' and p.get('endpoint')}
    corners = {}
    for shaft in spec.get('shafts', []):
        a, b = shaft.get('a'), shaft.get('b')
        if shaft.get('representation') != 'ideal' or a == b:
            continue
        for output, wheel in ((a, b), (b, a)):
            if output in outputs and wheel in wheels:
                corners[output] = wheels[wheel]
    return corners


def _circle_reaction_axis(value, corner):
    if not isinstance(value, (list, tuple)) or len(value) != 3 or any(type(v) not in (int, float) for v in value):
        return None
    try:
        length = math.sqrt(sum(v * v for v in value))
    except OverflowError:
        return None
    if not math.isfinite(length) or length < 1e-8 or abs(value[0] / length) <= 1e-6:
        return None
    # Orient the housing reaction from outboard to inboard on each side.
    inboard_x = -1 if corner.endswith('L') else 1
    sign = 1 if value[0] * inboard_x > 0 else -1
    return [sign * v / length for v in value]


def required_port_datums(spec):
    endpoints=spec.get('endpoints',[])
    if spec.get('version')!=FIXED_AXIS_VERSION:
        ids={e.get('id') for e in endpoints}
        return ids,ids
    axes={p['endpoint'] for d in spec.get('devices',[]) if d.get('type')=='engine' for p in d['ports']}
    axes.update(_halfshaft_reaction_corners(spec))
    centres=axes|{s[key] for s in spec.get('shafts',[]) if s.get('measurement') is None for key in ('a','b') if s.get(key)}
    return centres-template_hub_endpoints(spec),axes


def indexed(values, label):
    result = {}
    for v in values:
        key = v.get('id')
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', key):
            raise ValueError(label + ': IDs must start with a letter and contain letters, digits or underscores')
        if key in result: raise ValueError(label + ': duplicate ID ' + key)
        result[key] = v
    return result


def vector(value, label, unit=False):
    a = np.asarray(value, float)
    if a.shape != (3,) or not np.isfinite(a).all(): raise ValueError(label + ': expected three finite coordinates')
    if unit:
        if np.linalg.norm(a) < 1e-8: raise ValueError(label + ': axis has no direction')
        a = a / np.linalg.norm(a)
    return a.tolist()


def shaft_measurement(value, label):
    if not isinstance(value, dict):
        raise ValueError(label + ': measure the shaft cylinder and both ordered caps')
    origin=np.asarray(vector(value.get('axis_origin'),label))
    axis=np.asarray(vector(value.get('axis'),label,True))
    result=dict(axis_origin=origin.tolist())
    for end in ('input','output'):
        centre=np.asarray(vector(value.get(end),label+' '+end+' cap'))
        normal=np.asarray(vector(value.get(end+'_normal'),label+' '+end+' cap normal',True))
        if np.linalg.norm(np.cross(centre-origin,axis))>1e-4 or np.linalg.norm(np.cross(normal,axis))>.001:
            raise ValueError(label+': the '+end+' cap must lie on the selected cylinder axis and face along it')
        result[end]=centre.tolist()
        result[end+'_normal']=normal.tolist()
    distance=float((np.asarray(result['output'])-result['input'])@axis)
    if abs(distance)<.001:
        raise ValueError(label+': the input and output caps must be at least 1 mm apart')
    result['axis']=(axis if distance>0 else -axis).tolist()
    return result


def _body_ids(anchor):
    return ['body_'+hashlib.sha256(((anchor.get('ComponentReference') or '')+'|'+body).encode()).hexdigest()[:24]
            for body in (anchor.get('BodyReferences') or []) if body]


def _approved_joint(joint, owner):
    return (joint and joint.get('Status') == 'approved' and not joint.get('Issue')
            and owner in (joint.get('Parent'), joint.get('Child')))


def _check_generated_anchors(spec, project, anchors, components):
    referenced = {e.get(key) for e in spec.get('endpoints', []) for key in ('anchor', 'axis_anchor')}
    for shaft in spec.get('shafts', []):
        measurement = shaft.get('measurement')
        if isinstance(measurement, dict):
            referenced.update(measurement.get(k) for k in ('shaft_axis', 'input_cap', 'output_cap'))
    workspace = project.get('JointWorkspace', {})
    cache = {}
    for key in sorted(filter(None, referenced)):
        point = anchors.get(key, {})
        source = point.get('GeneratedSource')
        if not source:
            continue
        owner = point.get('ComponentId')
        expected = point.get('GeometryHash')
        if source == 'auto_connect':
            from auto_connect import geometry_hash_matches
            try:
                if expected and geometry_hash_matches(components[owner], expected, cache):
                    continue
            except (OSError, KeyError, ValueError, TypeError) as error:
                raise ValueError(f'{key}: cannot verify the CAD export. Review Auto-connect. {error}') from error
            raise ValueError(f'{key}: geometry changed. Review Auto-connect before checking the graph.')
        if source == 'joint_inference':
            bindings = [b for b in workspace.get('Bindings', []) if b.get('AnchorId') == key]
            if len(bindings) == 1:
                binding = bindings[0]
                matches = [j for j in workspace.get('Joints', []) if j.get('Id') == binding.get('JointId')]
                if (binding.get('GeneratedSource') == source and binding.get('Status') == 'resolved'
                        and binding.get('Point') == 'anchor' and binding.get('ComponentId') == owner
                        and binding.get('JointId') and len(matches) == 1 and _approved_joint(matches[0], owner)
                        and expected and expected == matches[0].get('SourceHash')):
                    continue
            raise ValueError(f'{key}: review the inferred point and its approved source joint.')
        raise ValueError(f'{key}: unsupported generated binding. Capture the point again.')


def resolve(project):
    """Resolve private persistent reference bindings; output contains no CAD paths."""
    spec = copy.deepcopy(project.get('Driveline'))
    if not spec: return None
    if spec.get('version') not in VERSIONS: raise ValueError('Unsupported driveline graph version')
    anchors = {a['Id']: a for a in project.get('Anchors', [])}
    joints = {j['Id']: j for j in project.get('JointWorkspace', {}).get('Joints', [])}
    components = {c['Id']: c for c in project['Components']}
    _check_generated_anchors(spec, project, anchors, components)
    members = {m['Id']: m for m in project.get('JointWorkspace', {}).get('Members', [])}
    for shaft in spec.get('shafts',[]):
        measurement=shaft.get('measurement')
        if not isinstance(measurement,dict) or not {'shaft_axis','input_cap','output_cap'}.intersection(measurement):
            continue
        owner=components.get(shaft.get('component'),{})
        allowed=members.get(shaft.get('member'),owner).get('BodyIds',[])
        selected={}
        for key,kind in (('shaft_axis','shaft_axis'),('input_cap','shaft_cap'),('output_cap','shaft_cap')):
            anchor=anchors.get(measurement.get(key),{})
            bodies=_body_ids(anchor)
            if (anchor.get('Status')!='resolved' or anchor.get('ComponentId')!=owner.get('Id') or anchor.get('Kind')!=kind
                    or not bodies or any(body not in allowed for body in bodies)):
                raise ValueError(shaft['id']+': capture or repair the '+key.replace('_',' ')+' on the assigned shaft CAD')
            selected[key]=anchor
        axis=selected['shaft_axis'];a=selected['input_cap'];b=selected['output_cap']
        shaft['measurement']=shaft_measurement(dict(axis_origin=axis.get('Position'),axis=axis.get('CircleAxis'),
            input=a.get('Position'),input_normal=a.get('CircleAxis'),output=b.get('Position'),output_normal=b.get('CircleAxis')),shaft['id'])
    template_hubs = template_hub_endpoints(spec)
    reaction_corners = _halfshaft_reaction_corners(spec)
    required_centres,required_axes=required_port_datums(spec)
    for device in spec.get('devices',[]):device['parameters']=settings(device.get('parameters'))
    for e in spec.get('endpoints', []):
        owner = components.get(e.get('component'))
        if not owner: raise ValueError(e['id'] + ': endpoint owner is missing')
        if e['id'] in template_hubs:
            for key in ('anchor', 'axis_anchor', 'joint', 'position', 'axis'):
                e.pop(key, None)
            continue
        # Optional port references contribute join detail. They cannot prevent a measured shaft from building.
        if e['id'] not in required_axes and e.get('axis_anchor') and anchors.get(e['axis_anchor'],{}).get('Status')!='resolved':
            e.pop('axis_anchor',None);e.pop('axis',None)
        if e['id'] not in required_centres and (
            e.get('anchor') and anchors.get(e['anchor'],{}).get('Status')!='resolved' or
            e.get('joint') and joints.get(e['joint'],{}).get('Status')!='approved'):
            for key in ('anchor','axis_anchor','joint','position','axis'):e.pop(key,None)
            continue
        if e.get('member') and members.get(e['member'], {}).get('ComponentId') != e['component']:
            raise ValueError(e['id'] + ': moving member belongs to another component')
        def anchor(key):
            a = anchors.get(e.get(key))
            if not a or a.get('Status') != 'resolved' or a['ComponentId'] != owner['Id']:
                raise ValueError(e['id'] + ': capture or repair ' + key + ' on ' + owner['Name'])
            body_ids=_body_ids(a)
            allowed=members[e['member']].get('BodyIds',[]) if e.get('member') else owner.get('BodyIds',[])
            if any(b not in allowed for b in body_ids):raise ValueError(e['id'] + ': reference lies outside its assigned CAD body/member')
            return np.array(vector(a.get('Position'), e['id'] + '.' + key))
        if not any(e.get(k) for k in ('anchor','axis_anchor','joint')) and e.get('position') is not None:
            # Explicit reviewed-definition coordinates remain a supported input
            # contract. Native bindings always take precedence and must repair
            # rather than silently falling back to these snapshots.
            e['position']=vector(e['position'],e['id'])
            if e.get('axis') is not None or spec['version']==1:e['axis']=vector(e.get('axis'),e['id'],True)
        elif e.get('joint'):
            j = joints.get(e['joint'])
            if not _approved_joint(j, owner['Id']):
                raise ValueError(e['id'] + ': review the endpoint joint')
            e['position'] = vector(j.get('Center'), e['id'])
            if e.get('member') and e['member'] not in (j.get('ParentMember'),j.get('ChildMember')):raise ValueError(e['id']+': joint does not belong to the declared moving member')
            axis=anchor('axis_anchor')-np.array(e['position']) if e.get('axis_anchor') else j.get('Axis')
            e.pop('axis',None)
            if axis is not None or spec['version']==1:e['axis']=vector(axis,e['id'],True)
        elif spec['version']>=2 and not any(e.get(k) for k in ('anchor','axis_anchor','joint')) and e.get('position') is None and e.get('axis') is None:
            continue
        else:
            p=anchor('anchor')
            e['position']=p.tolist()
            e.pop('axis',None)
            if e.get('axis_anchor') or spec['version']==1:e['axis']=vector(anchor('axis_anchor')-p,e['id'],True)
            elif e['id'] in reaction_corners:
                axis = _circle_reaction_axis(anchors[e['anchor']].get('CircleAxis'), reaction_corners[e['id']])
                if axis is not None:
                    e['axis'] = axis
        for key in ('anchor', 'axis_anchor', 'joint'): e.pop(key, None)
    validate(spec, project)
    return spec


def validate(spec, project=None):
    if spec.get('version') not in VERSIONS: raise ValueError('Unsupported driveline graph version')
    fixed_axis_graph = spec['version'] == FIXED_AXIS_VERSION
    endpoints = indexed(spec.get('endpoints', []), 'Endpoints')
    devices = indexed(spec.get('devices', []), 'Devices')
    shafts = indexed(spec.get('shafts', []), 'Shafts')
    links = indexed(spec.get('connections', []), 'Connections')
    components = {c['Id']: c for c in project['Components']} if project else None
    members = {m['Id']: m for m in project.get('JointWorkspace', {}).get('Members', [])} if project else {}
    engine_outputs = {port.get('endpoint') for device in devices.values() if device.get('type') == 'engine'
                      for port in device.get('ports', []) if port.get('direction') == 'output'}
    for e in endpoints.values():
        if fixed_axis_graph and e['id'] in engine_outputs and (e.get('position') is None or e.get('axis') is None):
            raise ValueError(e['id'] + ': capture the engine crankshaft centre and axis for torque reaction')
        if spec['version']==1 or e.get('position') is not None or e.get('axis') is not None:
            vector(e.get('position'), e['id'])
            if spec['version']==1 or e.get('axis') is not None:vector(e.get('axis'), e['id'], True)
        if not e.get('component') or components is not None and e['component'] not in components:
            raise ValueError(e['id'] + ': missing physical owner')
    port_owners = {}; ports = {}
    for d in devices.values():
        kind = d.get('type')
        if kind not in TYPES: raise ValueError(d['id'] + ': unsupported device type ' + str(kind))
        if components is not None and d.get('component') not in components: raise ValueError(d['id'] + ': missing housing owner')
        _, inputs, outputs = TYPES[kind]
        declared = indexed(d.get('ports', []), d['id'] + ' ports')
        for direction, count in (('input', inputs), ('output', outputs)):
            actual = [p for p in declared.values() if p.get('direction') == direction]
            indices=[p.get('index') for p in actual]
            if any(type(i) is not int for i in indices) or sorted(indices) != list(range(1, count+1)):
                raise ValueError(d['id'] + ': declare ' + str(count) + ' indexed ' + direction + ' ports')
        if len(declared) != inputs+outputs: raise ValueError(d['id'] + ': unexpected ports')
        for p in declared.values():
            e = endpoints.get(p.get('endpoint'))
            if not e or e['component'] != d['component']: raise ValueError(d['id'] + ': port must reference an endpoint on its housing')
            if e['id'] in port_owners: raise ValueError(e['id'] + ': endpoint used by multiple ports')
            port_owners[e['id']] = d['id']; ports[e['id']] = p
        params = settings(d.get('parameters'))
        allowed={'engine':{'inertia','friction','dynamicFriction'},'clutch':{'engageRPMStart','engageRPMEnd','lockTorque'},
                 'cvt':{'minGearRatio','maxGearRatio','dynamicFriction','parkLockTorque'},'splitter':{'lockTorque','primaryOutputID','defaultVirtualInertia'},
                 'reduction':{'gearRatio','direction'},'shaft':{'gearRatio','direction'},'differential':{'gearRatio'},'wheel':set()}[kind]
        if set(params)-allowed:raise ValueError(d['id']+': unsupported settings '+', '.join(sorted(set(params)-allowed)))
        for k, v in params.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(d['id'] + ': ' + k + ' must be a finite number')
        ratio = params.get('gearRatio', 1.)
        if ratio <= 0: raise ValueError(d['id'] + ': gearRatio must be positive; port axes specify orientation')
        if params.get('direction',1) not in (-1,1):raise ValueError(d['id']+': direction must be +1 or -1')
        if any(params.get(k,1)<=0 for k in ('inertia','minGearRatio','maxGearRatio','lockTorque','parkLockTorque','defaultVirtualInertia')):raise ValueError(d['id']+': inertia, ratios and capacities must be positive')
        if params.get('minGearRatio',.8)>params.get('maxGearRatio',3.):raise ValueError(d['id']+': CVT minimum exceeds its maximum ratio')
        if params.get('engageRPMStart',1600)>=params.get('engageRPMEnd',2300):raise ValueError(d['id']+': clutch engagement RPM range is reversed')
        if params.get('primaryOutputID',1) not in (1,2):raise ValueError(d['id']+': primary output must be port 1 or 2')
        if kind == 'wheel' and d.get('wheel') not in CORNERS: raise ValueError(d['id'] + ': choose an existing suspension hub')
        if fixed_axis_graph and kind == 'wheel' and components is not None and components[d['component']].get('MvpRole') != d['wheel'].lower()+'_wheel':
            raise ValueError(d['id'] + ': select the CAD group for this suspension wheel')
    for kind in ('engine', 'cvt'):
        if sum(d['type'] == kind for d in devices.values()) != 1:
            raise ValueError('Driveline needs exactly one ' + kind + ' for the current vehicle controller')
    wheel_names = [d['wheel'] for d in devices.values() if d['type'] == 'wheel']
    if len(set(wheel_names)) != len(wheel_names): raise ValueError('Wheel hub has multiple torque inputs')
    adjacent = {e: [] for e in endpoints}; body_owners = set()
    for s in shafts.values():
        owner = s.get('member') or s.get('component')
        if owner in body_owners: raise ValueError(s['id'] + ': shaft physical owner is duplicated')
        body_owners.add(owner)
        if s.get('member') and any(v.get('component')==s.get('component') and not v.get('member') for v in shafts.values()):
            raise ValueError(s['id']+': whole-group and moving-member shaft ownership cannot overlap')
        if components is not None and s.get('component') not in components: raise ValueError(s['id'] + ': missing CAD owner')
        if s.get('member') and project is not None and 'JointWorkspace' in project and members.get(s['member'], {}).get('ComponentId') != s.get('component'):
            raise ValueError(s['id'] + ': moving member belongs to another component')
        representation = s.get('representation', 'detailed')
        measured = s.get('measurement')
        if measured is not None:
            if not fixed_axis_graph or representation not in ('fixed_axis','ideal'):
                raise ValueError(s['id']+': separate shaft measurement is for simplified shaft routes')
            measure_value=shaft_measurement(measured,s['id'])
        ideal = representation == 'ideal'
        fixed_axis = representation == 'fixed_axis'
        allowed = ('fixed_axis', 'ideal') if fixed_axis_graph else ('ideal', 'detailed') if spec['version']==2 else ('detailed',)
        if representation not in allowed:
            raise ValueError(s['id'] + ': unsupported shaft representation')
        if (ideal or fixed_axis) and (s.get('member') or any(v['component']==s['component'] for v in devices.values())):
            raise ValueError(s['id'] + ': assign a separate CAD shaft group')
        if fixed_axis_graph and components is not None:
            component = components[s['component']]
            if component.get('MvpRole') != SHAFT_ROLE or component.get('Representation') == 'visual_only':
                raise ValueError(s['id'] + ': assign a physical Driveshaft CAD group')
        travel = s.get('half_travel_m', 0)
        if type(travel) not in (int,float) or not math.isfinite(travel) or travel < 0 or travel and not ideal:
            raise ValueError(s['id'] + ': invalid ideal shaft half travel')
        if fixed_axis_graph and (travel or s.get('legacy_plunge_m')):
            raise ValueError(s['id'] + ': shaft travel is controlled by the suspension template')
        for key in ('a', 'b'):
            e = endpoints.get(s.get(key))
            if not e or not (fixed_axis or ideal and e['id'] in ports) and (e['component'] != s.get('component') or (e.get('member') or None) != (s.get('member') or None)):
                raise ValueError(s['id'] + ': both endpoints must belong to this shaft body/member')
        a, b = s['a'], s['b']
        if a==b:raise ValueError(s['id']+': choose two distinct shaft endpoints')
        positions=(measure_value['input'],measure_value['output']) if measured is not None else tuple(endpoints[k].get('position') for k in (a,b))
        if all(point is not None for point in positions):
            length=np.linalg.norm(np.asarray(positions[0])-positions[1])
            if length<.001:raise ValueError(s['id']+': shaft endpoints must be separated by at least 1 mm')
            if travel>=length*.5:raise ValueError(s['id']+': half travel must be less than half the shaft length')
        adjacent[a].append((b, 'shaft', s['id'])); adjacent[b].append((a, 'shaft', s['id']))
    pairs = set();shaft_ends={e for s in shafts.values() for e in (s['a'],s['b'])}
    for link in links.values():
        a, b = link.get('a'), link.get('b'); kind = link.get('kind')
        if a not in endpoints or b not in endpoints or a == b: raise ValueError(link['id'] + ': select two distinct endpoints')
        pair = frozenset((a, b))
        if pair in pairs: raise ValueError(link['id'] + ': duplicate endpoint connection')
        pairs.add(pair)
        if kind not in ('spherical', 'slider', 'bearing', 'internal', 'direct'): raise ValueError(link['id'] + ': unsupported connection kind')
        if fixed_axis_graph and kind not in ('internal', 'direct'):
            raise ValueError(link['id'] + ': use fixed-axis shaft routes or template halfshafts')
        ea, eb = endpoints[a], endpoints[b]
        if kind=='bearing' and ((a in shaft_ends)==(b in shaft_ends)):
            raise ValueError(link['id']+': a bearing connects one shaft endpoint to a separate support body')
        if kind in ('internal', 'direct'):
            if a not in ports or b not in ports or kind=='internal' and ea['component'] != eb['component']:
                raise ValueError(link['id'] + ': direct connection requires device ports; internal connections share a housing')
        else:
            if ea.get('position') is None or eb.get('position') is None:raise ValueError(link['id']+': capture both joint centres')
            if np.linalg.norm(np.array(ea['position'])-eb['position']) > 1e-4:
                raise ValueError(link['id'] + ': joint centres do not coincide; capture the actual shared centre')
            if kind == 'slider':
                travel = link.get('travel', 0)
                if isinstance(travel, bool) or not isinstance(travel, (int, float)) or not math.isfinite(travel) or travel <= 0:
                    raise ValueError(link['id'] + ': slider needs explicit positive half travel in metres')
                if abs(np.dot(vector(ea['axis'], a, True), vector(eb['axis'], b, True))) < .999:
                    raise ValueError(link['id'] + ': slider axes must align')
        if kind != 'bearing':
            adjacent[a].append((b, kind, link['id'])); adjacent[b].append((a, kind, link['id']))
    for s in shafts.values():
        legacy=s.get('legacy_plunge_m',0.)
        if isinstance(legacy,bool) or not isinstance(legacy,(int,float)) or not math.isfinite(legacy) or legacy<0:raise ValueError(s['id']+': invalid preserved plunge requirement')
        if s.get('representation')=='ideal':
            for end in (s['a'],s['b']):
                if end in ports and any(l['kind']=='bearing' and end in (l['a'],l['b']) for l in links.values()):
                    raise ValueError(s['id']+': use a detailed section for an explicit bearing')
                if end not in ports:
                    incident=[l for l in links.values() if end in (l['a'],l['b'])]
                    if len(incident)!=1 or incident[0]['kind']!='spherical' or not ({incident[0]['a'],incident[0]['b']}-{end}) <= ports.keys():
                        raise ValueError(s['id']+': ideal shaft ends must terminate on device ports')
            if legacy and abs(s.get('half_travel_m',0)-legacy)>1e-8:raise ValueError(s['id']+': preserve original half travel')
            continue
        if legacy and not any(l['kind']=='slider' and (l['a'] in (s['a'],s['b']) or l['b'] in (s['a'],s['b'])) and abs(l.get('travel',0.)-legacy)<1e-8 for l in links.values()):
            raise ValueError(s['id']+': preserve original '+str(legacy)+' m half plunge with a declared sliding interface and separate moving members; no fixed-length conversion is inferred')
    # Physical shafts cannot branch. Branches exist inside typed devices.
    bearing_sites={l[k] for l in links.values() if l['kind']=='bearing' for k in ('a','b')}
    for key, edges in adjacent.items():
        expected = 1 if key in ports else 0 if not edges and key in bearing_sites else 2
        if len(edges) != expected:
            raise ValueError(key + ': endpoint needs ' + str(expected) + ' torque-path connections; branching requires a device')
    routes = []; used_shafts = set()
    for source in sorted(ports):
        p = ports[source]
        if p['direction'] != 'output': continue
        previous = None; current = source; path = []; seen = set()
        while True:
            if current in seen: raise ValueError(source + ': shaft connection cycle')
            seen.add(current)
            edges = [v for v in adjacent[current] if v[0] != previous]
            if len(edges) != 1: raise ValueError(source + ': shaft route is disconnected or branches')
            nxt, kind, identity = edges[0]
            if kind == 'shaft': path.append(identity); used_shafts.add(identity)
            previous, current = current, nxt
            if current in ports:
                if ports[current]['direction'] != 'input': raise ValueError(source + ': output connects to another output')
                route = dict(source=port_owners[source], port=p['index'], target=port_owners[current], shafts=path)
                if fixed_axis_graph:
                    validate_template_route(route, source, current, devices, endpoints, shafts)
                routes.append(route)
                break
    if used_shafts != set(shafts): raise ValueError('Every shaft must belong to a connected device-to-device torque path')
    incoming = {}
    for r in routes:
        if r['target'] in incoming: raise ValueError(r['target'] + ': multiple torque inputs')
        incoming[r['target']] = r
    for key,d in devices.items():
        if d['type']=='clutch':
            route=incoming.get(key)
            if not route or devices[route['source']]['type']!='engine' or route['shafts']:
                raise ValueError(key+': native centrifugal clutch must connect directly to the engine')
    root = next(d['id'] for d in devices.values() if d['type'] == 'engine')
    engine_routes = [r for r in routes if r['source'] == root]
    if len(engine_routes) != 1 or devices[engine_routes[0]['target']]['type'] != 'clutch' or engine_routes[0]['shafts']:
        target=devices[engine_routes[0]['target']] if len(engine_routes)==1 else None
        if target and target['type']=='cvt':
            name=target.get('name') or 'CVT'
            destination=name if 'cvt' in name.lower() else name+' (CVT)'
            raise ValueError(root+': connect a launch clutch between the combustion engine and '+destination+'.')
        raise ValueError(root+': connect a launch clutch directly after the combustion engine. Connect the downstream route after the clutch.')
    visited = set(); order = []
    def walk(key):
        if key in visited: raise ValueError(key + ': torque cycle or multiple parents')
        visited.add(key); order.append(key)
        for r in sorted((r for r in routes if r['source'] == key), key=lambda r: (r['port'], r['target'])): walk(r['target'])
    walk(root)
    if visited != set(devices): raise ValueError('Driveline contains devices disconnected from the engine')
    if not wheel_names: raise ValueError('Connect at least one driven wheel hub')
    wheel_ports={p['endpoint'] for device in devices.values() if device['type']=='wheel' for p in device['ports']}
    required=set(engine_outputs)
    required.update(end for shaft in shafts.values() if shaft.get('representation','detailed')=='detailed' for end in (shaft['a'],shaft['b']))
    required_centres={e for shaft in shafts.values() if shaft.get('measurement') is None for e in (shaft['a'],shaft['b'])}
    for key in required_centres-wheel_ports:
        if endpoints[key].get('position') is None:raise ValueError(key+': capture the shaft attachment centre')
    for route in routes:
        if devices[route['target']]['type']=='wheel':
            required.update(p['endpoint'] for p in devices[route['source']]['ports'] if p['direction']=='output' and p['index']==route['port'])
    for key in required-wheel_ports:
        if endpoints[key].get('axis') is None:raise ValueError(key+': capture the attachment or reaction datum')
    return dict(devices=devices, endpoints=endpoints, shafts=shafts, routes=routes, incoming=incoming, order=order)


def validate_template_route(route, output, input_, devices, endpoints, shafts):
    sections = [shafts[key] for key in route['shafts']]
    target = devices[route['target']]
    if target['type'] == 'wheel':
        if len(sections) != 1 or sections[0]['representation'] != 'ideal':
            raise ValueError(target['id'] + ': bind one Driveshaft CAD group to this suspension halfshaft')
        if {sections[0]['a'], sections[0]['b']} != {output, input_}:
            raise ValueError(sections[0]['id'] + ': suspension halfshaft must connect directly to its device ports')
        return
    if not sections:
        return
    if any(section['representation'] != 'fixed_axis' for section in sections):
        raise ValueError(sections[0]['id'] + ': use fixed-axis shafts between mounted devices')

    ordered = [output]
    for section in sections:
        if ordered[-1] not in (section['a'], section['b']):
            raise ValueError(section['id'] + ': consecutive sections must share one captured centre')
        ordered.append(section['b'] if section['a'] == ordered[-1] else section['a'])
    if ordered[-1] != input_:
        raise ValueError(sections[-1]['id'] + ': connect the last section to the device input')
    for a, b, key in zip(sections, sections[1:], ordered[1:-1]):
        if endpoints[key]['component'] not in (a['component'], b['component']) or endpoints[key].get('member'):
            raise ValueError(key + ': capture the shared centre on one of the adjoining shaft groups')

    for a,b,section in zip(ordered,ordered[1:],sections):
        if section.get('measurement') is not None:
            continue
        p,q=(endpoints[key].get('position') for key in (a,b))
        if p is None or q is None:
            raise ValueError(section['id']+': measure its shaft cylinder and caps, or supply its legacy end centres')
        if np.linalg.norm(np.asarray(q)-p)<.001:
            raise ValueError(section['id']+': shaft end centres must be at least 1 mm apart')


def native_names(data):
    return {key: ('mainEngine' if d['type'] == 'engine' else 'gearbox' if d['type'] == 'cvt' else 'drive_'+key)
            for key, d in data['devices'].items()}


def compile(spec, engine_nodes, cvt_node, parameters):
    """Compile topology; reuse the current device recipes, never their wiring."""
    from vehicle_drivetrain import generate
    data = validate(spec); names = native_names(data)
    recipe_parameters={k:v for k,v in parameters.items() if k not in ('rear_reduction','front_reduction','front_output_ratio')}
    part, old = generate('cvt_rear_drive', recipe_parameters, engine_nodes, cvt_node)
    engine = copy.deepcopy(part['mainEngine']); clutch = copy.deepcopy(part.pop('clutch')); cvt = copy.deepcopy(part['gearbox'])
    rows = [['type', 'name', 'inputName', 'inputIndex']]; devices = {}; terminal = {}; reductions = {}
    for identity in data['order']:
        d = data['devices'][identity]; name = names[identity]; kind = d['type']; opts = settings(d.get('parameters'))
        ratio = float(opts.get('gearRatio', 1))*opts.pop('direction',1)
        if kind == 'engine': parent, port = 'dummy', 0; reductions[identity] = 1.
        else:
            route = data['incoming'][identity]; parent = names[route['source']]; port = route['port']
            for shaft in route['shafts']:
                shaft_name = 'shaft_'+shaft
                rows.append(['shaft', shaft_name, parent, port, {'gearRatio': 1}])
                devices[shaft_name] = dict(type='shaft', inputName=parent, inputIndex=port, gearRatio=1)
                parent, port = shaft_name, 1
            reductions[identity] = reductions[route['source']] * ratio
        config = {}
        if kind == 'engine': config = engine
        elif kind == 'clutch': config = copy.deepcopy(clutch)
        elif kind == 'cvt': config = copy.deepcopy(cvt)
        elif kind == 'differential': opts['diffType'] = 'open'
        elif kind == 'splitter': opts.update(splitType='locked', primaryOutputID=int(opts.get('primaryOutputID',1)), defaultVirtualInertia=opts.get('defaultVirtualInertia',10))
        elif kind == 'wheel': opts['connectedWheel'] = d['wheel']; terminal[d['wheel']] = name
        if kind in ('shaft', 'reduction', 'differential'): opts['gearRatio'] = ratio
        if config:
            config.update(opts); part[name] = config; rowopts = {}
            if kind=='cvt' and not 0<config['minGearRatio']<=config['maxGearRatio']:raise ValueError(identity+': invalid effective CVT ratio range')
        else: rowopts = opts
        rows.append([TYPES[kind][0], name, parent, port, rowopts])
        devices[name] = dict(type=TYPES[kind][0], inputIndex=port, **({'inputName': parent} if kind != 'engine' else {}),
                             **({'gearRatio': ratio} if kind in ('shaft', 'reduction', 'differential') else {}))
        if kind=='splitter':devices[name]['primaryOutputID']=opts['primaryOutputID']
    part['powertrain'] = rows
    clutches = [names[k] for k, d in data['devices'].items() if d['type'] == 'clutch']
    shaft_scope = (FIXED_AXIS_SCOPE+' Spin animation, Cardan phasing and torsional rupture are outside the model.'
                   if spec['version']==FIXED_AXIS_VERSION else
                   'Explicit CAD endpoint graph; positional shaft articulation and ideal torque routing. Spin animation, Cardan phasing and torsional rupture are not modeled.')
    contract = dict(version=2, template='driveline_graph', roles=dict(engine='mainEngine', transmission='gearbox',
                    **({'clutch': clutches[0]} if len(clutches) == 1 else {})), devices=devices,
                    driven_wheels=sorted(terminal), wheel_devices=terminal, device_ids=names,
                    wheel_reductions={d['wheel']: abs(reductions[k]) for k, d in data['devices'].items() if d['type'] == 'wheel'},
                    reduction_reference='Engine output, excluding variable CVT ratio',
                    wheel_rotation_signs={d['wheel']:1 if reductions[k]>0 else -1 for k,d in data['devices'].items() if d['type']=='wheel'},
                    graph_sha256=hashlib.sha256(json.dumps(spec, sort_keys=True, allow_nan=False).encode()).hexdigest(),
                    graph=copy.deepcopy(spec), assumptions=[v for v in old['assumptions'] if 'locked carrier takeoff' not in v and 'clutch engagement begins' not in v] + [
                        'Device operating defaults remain provisional unless explicitly supplied; graph connectivity does not qualify hardware settings.',
                        shaft_scope])
    if 'engine_reference' in old: contract['engine_reference'] = old['engine_reference']
    return part, contract


def wheel_housings(spec):
    return {corner:value['component'] for corner,value in wheel_reactions(spec).items()}


def wheel_reactions(spec):
    data = validate(spec); result = {}
    for key, d in data['devices'].items():
        if d['type'] != 'wheel': continue
        route=data['incoming'][key];current = route['source']
        # React against the explicitly owned final drive device, including
        # standalone reductions or ideal shafts in another mounted housing.
        device=data['devices'][current]
        port=next(p for p in device['ports'] if p['direction']=='output' and p['index']==route['port'])
        result[d['wheel']] = dict(component=device['component'],axis=data['endpoints'][port['endpoint']]['axis'])
    return result
