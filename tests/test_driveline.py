"""Offline graph/mass/constraint checks, not native vehicle qualification."""
import copy
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'beamng.cad/FramePipeline'))
import driveline as d
from driveline_physics import configure, fixed_axis_declarations, ideal_declarations


def graph(layout='rwd', *, with_clutch=True):
    result=dict(version=1,devices=[],endpoints=[],shafts=[],connections=[])
    def device(identity,kind,owner=None,wheel=None,ratio=None):
        item=dict(id=identity,name=identity,type=kind,component=owner or identity,ports=[],parameters={})
        if wheel:item['wheel']=wheel
        if ratio is not None:item['parameters']['gearRatio']=ratio
        for direction,count in (('input',0 if kind=='engine' else 1),('output',0 if kind=='wheel' else 2 if kind in ('differential','splitter') else 1)):
            for i in range(1,count+1):
                key=identity+'_'+direction+str(i)
                item['ports'].append(dict(id=key,name=key,direction=direction,index=i,endpoint=key))
                result['endpoints'].append(dict(id=key,name=key,component=item['component'],position=[0,0,0],axis=[1,0,0]))
        result['devices'].append(item)
    def connect(a,b,port=1):
        result['connections'].append(dict(id='link_'+str(len(result['connections'])),a=a+'_output'+str(port),b=b+'_input1',kind='direct'))
    device('motor','engine')
    if with_clutch:
        device('engagement','clutch','motor')
        connect('motor','engagement')
    device('variable','cvt');device('reduction','reduction',ratio=8)
    connect('engagement' if with_clutch else 'motor','variable');connect('variable','reduction')
    if layout=='awd':
        device('takeoff','splitter');device('front_gears','reduction',ratio=.125);device('front_diff','differential',ratio=8)
        connect('reduction','takeoff');connect('takeoff','front_gears',2);connect('front_gears','front_diff');rear='takeoff'
    else:rear='reduction'
    device('final','differential');connect(rear,'final')
    for corner in ('FL','FR') if layout=='fwd' else ('FL','FR','RL','RR') if layout=='awd' else ('RL','RR'):
        device('wheel_'+corner,'wheel',corner.lower()+'_wheel',wheel=corner)
        connect('front_diff' if layout=='awd' and corner.startswith('F') else 'final','wheel_'+corner,1 if corner.endswith('L') else 2)
    return result


def fixed_axis_graph(layout='awd', *, with_clutch=True):
    spec=graph(layout,with_clutch=with_clutch);spec['version']=3
    endpoints={e['id']:e for e in spec['endpoints']}
    for link in spec['connections'][:]:
        if not link['b'].startswith('wheel_'):continue
        spec['connections'].remove(link)
        wheel=endpoints[link['b']]
        wheel.pop('position');wheel.pop('axis')
        spec['shafts'].append(dict(id='drive_'+link['b'],component='axle_'+link['b'],
                                   a=link['a'],b=link['b'],representation='ideal'))
    if layout=='awd':
        spec['connections']=[l for l in spec['connections'] if l['a']!='front_gears_output1']
        endpoints['front_diff_input1']['position']=[2,0,0]
        spec['endpoints'].append(dict(id='shared_centre',component='rear_section',position=[1,0,0]))
        spec['shafts'].extend([
            dict(id='rear_section',component='rear_section',a='front_gears_output1',b='shared_centre',representation='fixed_axis'),
            dict(id='front_section',component='front_section',a='shared_centre',b='front_diff_input1',representation='fixed_axis')])
    return spec


def project_with_halfshaft_circles():
    spec = fixed_axis_graph('rwd')
    owners = {e['component']: e['component'] for e in spec['endpoints']}
    owners.update({s['component']: 'drive_shaft' for s in spec['shafts']})
    anchors = []
    for index, normal in ((1, [3, 4, 0]), (2, [-3, 4, 0])):
        end = next(e for e in spec['endpoints'] if e['id'] == f'final_output{index}')
        end.pop('position')
        end.pop('axis')
        end['anchor'] = f'final_centre{index}'
        anchors.append(dict(Id=end['anchor'], ComponentId='final', Status='resolved',
                            Position=[0, 0, 0], CircleAxis=normal))
    return dict(Driveline=spec, Anchors=anchors, Components=[dict(Id=owner, Name=owner, MvpRole=role)
                                                            for owner, role in owners.items()])


class DrivelineTests(unittest.TestCase):
    def test_generated_sites_require_the_current_cad_export_or_joint_revision(self):
        import json
        import tempfile
        from auto_connect import geometry_hash
        project = project_with_halfshaft_circles()
        point = project['Anchors'][0]
        owner = next(c for c in project['Components'] if c['Id'] == 'final')
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'geometry.json'
            source.write_text(json.dumps({'Meshes': []}))
            owner['GeometryDirectory'] = directory
            point.update(GeneratedSource='auto_connect', GeometryHash=geometry_hash(owner))
            d.resolve(project)
            source.write_text(json.dumps({'Meshes': [], 'SourceDocument': 'changed'}))
            with self.assertRaisesRegex(ValueError, 'geometry changed'):
                d.resolve(project)
        point.update(GeneratedSource='joint_inference', GeometryHash='current')
        joint = dict(Id='joint', Status='approved', Issue='', Parent='final', Child='wheel', SourceHash='current')
        binding = dict(GeneratedSource='joint_inference', Status='resolved', AnchorId=point['Id'],
                       ComponentId='final', Point='anchor', JointId='joint')
        project['JointWorkspace'] = dict(Joints=[joint], Bindings=[binding])
        d.resolve(project)
        for item, field, changed in ((joint, 'Parent', 'other'), (joint, 'Status', 'review'),
                                     (joint, 'Issue', 'unresolved geometry'), (joint, 'SourceHash', 'changed'),
                                     (binding, 'ComponentId', 'other'),
                                     (binding, 'Status', 'stale'), (binding, 'JointId', 'missing')):
            with self.subTest(field=field):
                saved = item[field]
                item[field] = changed
                with self.assertRaisesRegex(ValueError, 'approved source joint'):
                    d.resolve(project)
                item[field] = saved
        project['JointWorkspace']['Bindings'].append(binding.copy())
        with self.assertRaisesRegex(ValueError, 'approved source joint'):
            d.resolve(project)

    def test_native_engine_requires_clutch_before_the_cvt_or_shaft(self):
        with self.assertRaisesRegex(ValueError,r'motor:.*launch clutch.*variable \(CVT\)'):
            d.compile(fixed_axis_graph('rwd',with_clutch=False),['a','b','c'],'v',{})
        for physical in (False, True):
            with self.subTest(physical=physical):
                spec = fixed_axis_graph('rwd')
                endpoints = {e['id']: e for e in spec['endpoints']}
                crank = endpoints['motor_output1']
                clutch = endpoints['engagement_output1']
                cvt = endpoints['variable_input1']
                link = next(link for link in spec['connections'] if link['a'] == clutch['id'])
                if physical:
                    spec['connections'].remove(link)
                    spec['shafts'].append(dict(id='extension', component='extension_group',
                        a=clutch['id'], b=cvt['id'], representation='fixed_axis'))
                    cvt['position'] = [.2, 0, 0]
                else:
                    cvt.pop('position')
                cvt.pop('axis')
                part, contract = d.compile(spec, ['cr1', 'cr2', 'cr3'], 'case', {})
                self.assertEqual(part['mainEngine']['torqueReactionNodes:'], ['cr1', 'cr2', 'cr3'])
                devices = contract['devices']
                native_clutch=contract['roles']['clutch']
                self.assertEqual(devices[native_clutch]['inputName'],'mainEngine')
                self.assertEqual(devices['gearbox']['inputName'], 'shaft_extension' if physical else native_clutch)
                sections = fixed_axis_declarations(spec)
                if physical:
                    self.assertEqual(devices['shaft_extension']['inputName'], native_clutch)
                    section = sections['extension_group']
                    self.assertEqual(section['parents'], ['motor', 'motor'])
                    self.assertEqual((section['inner'], section['outer']), (clutch['position'], cvt['position']))
                else:
                    self.assertNotIn('shaft_extension', devices)
                    self.assertEqual(sections, {})
                for missing in ('axis', 'position'):
                    with self.subTest(missing=missing):
                        old_value = crank.pop(missing)
                        with self.assertRaisesRegex(ValueError, 'motor_output1:.*engine crankshaft'):
                            d.validate(spec)
                        crank[missing] = old_value

    def test_fixed_axis_shaft_resolves_two_native_centres_without_port_axes(self):
        spec = fixed_axis_graph('rwd')
        a, b = 'variable_output1', 'reduction_input1'
        spec['connections'].remove(next(link for link in spec['connections'] if link['a'] == a and link['b'] == b))
        spec['shafts'].append(dict(id='cvt_shaft', component='cvt_shaft_group', a=a, b=b, representation='fixed_axis'))
        endpoints = {e['id']: e for e in spec['endpoints']}
        anchors = []
        for key, point in ((a, [0, 0, 0]), (b, [.2, 0, 0])):
            end = endpoints[key]
            end.pop('position')
            end.pop('axis')
            end['anchor'] = key + '_centre'
            anchors.append(dict(Id=end['anchor'], ComponentId=end['component'], Status='resolved',
                                Position=point, CircleAxis=[1, 0, 0]))
        shafts = {s['component'] for s in spec['shafts']}
        groups = shafts | {e['component'] for e in endpoints.values()}
        components = [dict(Id=owner, Name=owner, MvpRole='drive_shaft' if owner in shafts else owner)
                      for owner in groups]
        project = dict(Driveline=spec, Anchors=anchors, Components=components)

        resolved = d.resolve(project)
        anchors[0]['BodyReferences'] = None
        self.assertEqual(d.resolve(project), resolved)
        section = fixed_axis_declarations(resolved)['cvt_shaft_group']
        self.assertEqual((section['inner'], section['outer']), tuple(anchor['Position'] for anchor in anchors))
        self.assertTrue(all('axis' not in e for e in resolved['endpoints'] if e['id'] in (a, b)))
        _, contract = d.compile(resolved, ['a', 'b', 'c'], 'v', {})
        self.assertEqual(contract['devices']['drive_reduction']['inputName'], 'shaft_cvt_shaft')

        endpoints['final_output1'].pop('axis')
        with self.assertRaisesRegex(ValueError, 'final_output1: capture the attachment or reaction datum'):
            d.resolve(project)

    def test_halfshaft_circle_reaction_axes_are_oriented_inboard(self):
        project = project_with_halfshaft_circles()
        shaft = project['Driveline']['shafts'][0]
        shaft['a'], shaft['b'] = shaft['b'], shaft['a']
        resolved = d.resolve(project)
        self.assertEqual(d.wheel_reactions(resolved), {
            'RL': dict(component='final', axis=[-.6, -.8, 0]),
            'RR': dict(component='final', axis=[.6, -.8, 0]),
        })
        self.assertTrue(all('axis' not in e and 'position' not in e for e in resolved['endpoints']
                            if e['id'].startswith('wheel_')))

    def test_halfshaft_circle_reaction_axis_requires_valid_native_metadata(self):
        for normal in (None, [0, 1, 0], [1e-7, 1, 0], [1e-9, 0, 0], [1, 0], [float('inf'), 0, 0], [True, 0, 0]):
            with self.subTest(normal=normal):
                project = project_with_halfshaft_circles()
                project['Anchors'][0]['CircleAxis'] = normal
                with self.assertRaisesRegex(ValueError, 'final_output1: capture the attachment or reaction datum'):
                    d.resolve(project)

        project = project_with_halfshaft_circles()
        project['Driveline']['version'] = 2
        with self.assertRaisesRegex(ValueError, r'final_output[12]: capture the attachment or reaction datum'):
            d.resolve(project)

    def test_halfshaft_explicit_axis_and_joint_precede_circle_axis(self):
        project = project_with_halfshaft_circles()
        left = next(e for e in project['Driveline']['endpoints'] if e['id'] == 'final_output1')
        right = next(e for e in project['Driveline']['endpoints'] if e['id'] == 'final_output2')
        left['axis_anchor'] = 'left_axis'
        project['Anchors'].append(dict(Id='left_axis', ComponentId='final', Status='resolved', Position=[0, 1, 0]))
        right['joint'] = 'right_joint'
        project['JointWorkspace'] = {'Joints': [dict(Id='right_joint', Status='approved', Parent='final',
                                                      Child='shaft', Center=[0, 0, 0], Axis=[0, 0, -1])]}
        self.assertEqual(d.wheel_reactions(d.resolve(project)), {
            'RL': dict(component='final', axis=[0, 1, 0]),
            'RR': dict(component='final', axis=[0, 0, -1]),
        })

    def test_fixed_axis_routes_and_template_halfshaft_slots(self):
        for layout,corners in [('rwd',{'RL','RR'}),('awd',{'FL','FR','RL','RR'})]:
            spec=fixed_axis_graph(layout)
            spec['shafts'].reverse()
            _,contract=d.compile(spec,['a','b','c'],'v',{})
            self.assertEqual(set(contract['driven_wheels']),corners)
            self.assertEqual(len([s for s in spec['shafts'] if s['representation']=='ideal']),len(corners))
            if layout=='awd':
                self.assertEqual(contract['devices']['shaft_front_section']['inputName'],'shaft_rear_section')

    def test_fixed_axis_graph_reports_missing_or_incompatible_shaft_inputs(self):
        cases=[
            ('shaft endpoints must be separated', lambda spec: next(e for e in spec['endpoints'] if e['id']=='shared_centre').update(position=[0,0,0])),
            ('legacy end centres', lambda spec: next(e for e in spec['endpoints'] if e['id']=='shared_centre').pop('position')),
            ('physical owner is duplicated', lambda spec: spec['shafts'][-1].update(component='rear_section')),
            ('shaft travel is controlled', lambda spec: spec['shafts'][0].update(half_travel_m=.02)),
            ('use fixed-axis shaft routes', lambda spec: spec['connections'][0].update(kind='spherical')),
        ]
        for issue,edit in cases:
            with self.subTest(issue=issue):
                spec=fixed_axis_graph();edit(spec)
                with self.assertRaisesRegex(ValueError,issue):d.validate(spec)
        spec=fixed_axis_graph('rwd');shaft=spec['shafts'].pop()
        spec['connections'].append(dict(id='bypass',a=shaft['a'],b=shaft['b'],kind='direct'))
        with self.assertRaisesRegex(ValueError,'this suspension halfshaft'):d.validate(spec)

    def test_measured_sections_keep_gaps_angles_and_own_caps(self):
        spec=fixed_axis_graph()
        # Ports remain topology while every physical section retains its measured CAD axis and caps.
        for key in ('front_gears_output1','shared_centre','front_diff_input1'):
            endpoint=next(e for e in spec['endpoints'] if e['id']==key)
            endpoint.pop('position',None);endpoint.pop('axis',None)
        def measure(shaft,axis,start,end):
            shaft['measurement']=dict(axis_origin=start,axis=axis,input=start,output=end,input_normal=axis,output_normal=axis)
        measure(spec['shafts'][-2],[1,0,0],[0,0,0],[.9,0,0])
        measure(spec['shafts'][-1],[0,1,0],[1,0,0],[1,1,0])
        declarations=fixed_axis_declarations(spec)
        rear,front=(declarations[key] for key in ('rear_section','front_section'))
        self.assertNotEqual(rear['outer_datum'],front['inner_datum'])
        self.assertAlmostEqual(front['joins']['input']['gap_m'],.1)
        self.assertAlmostEqual(front['joins']['input']['angle_deg'],90.)
        self.assertEqual(front['outer'],[1,1,0])
        measure(spec['shafts'][0],[0,1,0],[.05,0,0],[.05,.2,0])
        for endpoint in spec['endpoints']:
            if endpoint['id'].startswith('wheel_'):
                endpoint['position']=[0,1,0]
        halfshaft=ideal_declarations(spec,{c:c+'_upright' for c in d.CORNERS})[spec['shafts'][0]['component']]
        self.assertEqual(halfshaft['outer'],[.05,.2,0])
        self.assertEqual(halfshaft['joins']['input']['gap_m'],.05)

    def test_live_shaft_measurement_requires_assigned_native_body(self):
        spec=fixed_axis_graph()
        shaft=spec['shafts'][-1];owner=shaft['component']
        body_id='body_'+hashlib.sha256(b'occurrence|body').hexdigest()[:24]
        shaft['measurement']=dict(shaft_axis='axis',input_cap='near',output_cap='far')
        anchors=[dict(Id=key,ComponentId=owner,Kind='shaft_axis' if key=='axis' else 'shaft_cap',Status='resolved',
                      Position=position,CircleAxis=[0,1,0],ComponentReference='occurrence',BodyReferences=['body'])
                 for key,position in [('axis',[1,0,0]),('near',[1,0,0]),('far',[1,1,0])]]
        owners={e['component'] for e in spec['endpoints']} | {s['component'] for s in spec['shafts']}
        components=[dict(Id=key,Name=key,MvpRole='drive_shaft' if key in {s['component'] for s in spec['shafts']} else key,
                         BodyIds=[body_id] if key==owner else []) for key in owners]
        project=dict(Driveline=spec,Components=components,Anchors=anchors)
        measured=d.resolve(project)['shafts'][-1]['measurement']
        self.assertEqual(measured['axis'],[0,1,0])
        self.assertNotIn('input_cap',measured)
        anchors[-1]['Position']=[1.003,1,0]
        with self.assertRaisesRegex(ValueError,'output cap.*cylinder axis'):d.resolve(project)
        anchors[-1]['BodyReferences']=['another_body']
        with self.assertRaisesRegex(ValueError,'repair.*output cap'):d.resolve(project)

    def test_layouts_and_device_ids_do_not_define_routing(self):
        for layout,driven in [('rwd',['RL','RR']),('fwd',['FL','FR']),('awd',['FL','FR','RL','RR'])]:
            spec=graph(layout);part,contract=d.compile(spec,['a','b','c'],'v',{})
            self.assertEqual(contract['driven_wheels'],driven)
            self.assertEqual(contract['devices']['drive_final']['inputName'],'drive_takeoff' if layout=='awd' else 'drive_reduction')
            spec['devices'].reverse();spec['connections'].reverse();spec['endpoints'].reverse()
            again,_=d.compile(spec,['a','b','c'],'v',{})
            self.assertEqual(part['powertrain'],again['powertrain'])

    def test_body_names_and_duplicate_roles_do_not_control_topology(self):
        spec=graph();project=dict(Components=[dict(Id=e,Name='Housing',MvpRole='') for e in {p['component'] for p in spec['endpoints']}])
        data=d.validate(spec,project)
        self.assertEqual(d.wheel_housings(spec),dict(RL='final',RR='final'))
        self.assertEqual(data['devices']['reduction']['parameters']['gearRatio'],8)

    def test_shaft_section_is_a_native_edge_between_explicit_ports(self):
        spec=graph();link=next(l for l in spec['connections'] if l['a']=='variable_output1');spec['connections'].remove(link)
        for key,p in [('shaft_a',[0,0,0]),('shaft_b',[0,1,0])]:spec['endpoints'].append(dict(id=key,component='physical_shaft',position=p,axis=[0,1,0]))
        next(e for e in spec['endpoints'] if e['id']=='reduction_input1')['position']=[0,1,0]
        spec['shafts'].append(dict(id='arbitrary_section',component='physical_shaft',a='shaft_a',b='shaft_b'))
        spec['connections'].extend([dict(id='joint_a',a='variable_output1',b='shaft_a',kind='spherical'),dict(id='joint_b',a='shaft_b',b='reduction_input1',kind='spherical')])
        part,contract=d.compile(spec,['a','b','c'],'v',{})
        self.assertEqual(contract['devices']['drive_reduction']['inputName'],'shaft_arbitrary_section')
        self.assertEqual(contract['devices']['shaft_arbitrary_section']['inputName'],'gearbox')

    def test_invalid_graphs_fail_before_generation(self):
        mutations={
            'duplicate ID':lambda s:s['devices'].append(copy.deepcopy(s['devices'][0])),
            'missing connection':lambda s:s['connections'].pop(),
            'duplicate output':lambda s:s['connections'].append(dict(id='extra',a='final_output1',b='wheel_RR_input1',kind='direct')),
            'port index':lambda s:s['devices'][-1]['ports'][0].update(index=2),
            'unknown type':lambda s:s['devices'][0].update(type='magic'),
            'bad ratio':lambda s:s['devices'][3]['parameters'].update(gearRatio=0),
            'nonfinite':lambda s:s['endpoints'][0].update(position=[float('nan'),0,0]),
            'zero axis':lambda s:s['endpoints'][0].update(axis=[0,0,0]),
            'double engine':lambda s:s['devices'][3].update(type='engine'),
            'duplicate wheel':lambda s:s['devices'][-1].update(wheel='RL'),
        }
        for name,mutate in mutations.items():
            with self.subTest(name=name):
                spec=graph();mutate(spec)
                with self.assertRaises(ValueError):d.validate(spec)

    def test_private_cad_bindings_resolve_without_publishing_references(self):
        spec=graph();anchors=[]
        for e in spec['endpoints']:
            for key,pos in [('anchor',[0,0,0]),('axis_anchor',[1,0,0])]:
                aid=e['id']+'_'+key;e[key]=aid;anchors.append(dict(Id=aid,ComponentId=e['component'],Status='resolved',Position=pos,References=['private']))
            e.pop('position');e.pop('axis')
        project=dict(Driveline=spec,Anchors=anchors,Components=[dict(Id=x,Name=x) for x in {e['component'] for e in spec['endpoints']}])
        resolved=d.resolve(project)
        self.assertFalse(any('anchor' in e or 'axis_anchor' in e for e in resolved['endpoints']))
        self.assertIn('anchor',project['Driveline']['endpoints'][0])
        project['Anchors'][0]['Status']='needs_repair'
        with self.assertRaisesRegex(ValueError,'repair'):d.resolve(project)

    def test_native_normalization_uses_actual_compiled_child_names(self):
        spec=graph('awd');part,contract=d.compile(spec,['a','b','c'],'v',{})
        wheels=dict(FL=.11,FR=.12,RL=.135,RR=.14);recoil={k:.0005 for k in wheels}
        configure(part,contract,wheels,recoil,{})
        self.assertEqual(contract['devices']['drive_takeoff']['inertiaChildren'],['drive_final','drive_front_gears'])
        self.assertEqual(set(contract['coupling_budgets']),{'drive_engagement','gearbox','drive_takeoff'})
        for budget in contract['coupling_budgets'].values():
            self.assertGreater(budget['native_inertia_kg_m2'],0)
            self.assertLess(budget['step_eigenvalue'],2)
            self.assertTrue(all(np.isfinite(list(budget['expected'].values()))))

    def test_clutch_load_follows_physical_split_port_and_open_diff_weights(self):
        spec=graph('awd')
        takeoff=next(v for v in spec['devices'] if v['id']=='takeoff')
        takeoff['parameters']['primaryOutputID']=2
        part,contract=d.compile(spec,['a','b','c'],'v',{})
        # The alphabetic first child differs from the physical primary. The
        # front diff senses the same weighted velocity to which it sends torque.
        diff=next(r for r in part['powertrain'][1:] if r[1]=='drive_front_diff')
        diff[4]['diffTorqueSplit']=.25
        wheels=dict(FL=.10,FR=.18,RL=.001,RR=.002)
        recoil=dict(FL=.03,FR=.05,RL=.0001,RR=.0002)
        configure(part,contract,wheels,recoil,{})
        budget=contract['coupling_budgets']['drive_engagement']
        reduction=part['gearbox']['maxGearRatio']*8
        a,b=.25*reduction,.75*reduction
        self.assertEqual(budget['wheel_torque_per_input_torque'],{'FL':a,'FR':b})
        measured=1/part['mainEngine']['inertia']+a*a/wheels['FL']+b*b/wheels['FR']
        measured+=(a/np.sqrt(recoil['FL'])+b/np.sqrt(recoil['FR']))**2
        self.assertAlmostEqual(1/budget['effective_inertia_kg_m2'],measured)

    def test_reviewed_coordinates_never_mask_broken_native_references(self):
        spec=graph();project=dict(Driveline=spec,Components=[dict(Id=x,Name=x) for x in {e['component'] for e in spec['endpoints']}])
        self.assertEqual(d.resolve(project)['version'],1)
        spec['endpoints'][0]['anchor']='deleted'
        with self.assertRaisesRegex(ValueError,'repair'):d.resolve(project)

    def test_primary_output_two_and_reversed_reduction_keep_native_normalization(self):
        spec=graph('awd');next(v for v in spec['devices'] if v['id']=='takeoff')['parameters']['primaryOutputID']=2
        next(v for v in spec['devices'] if v['id']=='front_gears')['parameters']['direction']=-1
        part,contract=d.compile(spec,['a','b','c'],'v',{})
        self.assertEqual(contract['devices']['drive_front_gears']['gearRatio'],-.125)
        self.assertEqual(contract['wheel_rotation_signs']['FL'],-1)
        wheels=dict(FL=.11,FR=.12,RL=.135,RR=.14);configure(part,contract,wheels,{k:.0005 for k in wheels},{})
        budget=contract['coupling_budgets']['drive_takeoff'];self.assertGreater(budget['native_inertia_kg_m2'],0)
        self.assertLess(budget['step_eigenvalue'],2)

    def test_wheel_reaction_follows_the_last_declared_gear_housing_axis(self):
        spec=graph();spec['devices'].append(dict(id='last_reduction',type='reduction',component='custom_case',parameters=dict(gearRatio=2),ports=[
            dict(id='in',direction='input',index=1,endpoint='new_in'),dict(id='out',direction='output',index=1,endpoint='new_out')]))
        spec['endpoints'].extend([dict(id=e,component='custom_case',position=[0,0,0],axis=[0,0,1]) for e in ('new_in','new_out')])
        link=next(l for l in spec['connections'] if l['b']=='wheel_RL_input1');link['b']='new_in'
        spec['connections'].append(dict(id='last_link',a='new_out',b='wheel_RL_input1',kind='direct'))
        self.assertEqual(d.wheel_reactions(spec)['RL'],dict(component='custom_case',axis=[0,0,1]))

    def test_bearing_sites_are_supports_instead_of_torque_branches(self):
        spec=graph();spec['connections']=[l for l in spec['connections'] if l['a']!='variable_output1']
        for name,owner,p in [('sa','shaftA',[0,0,0]),('sb','shaftA',[0,1,0]),('carrier','bearing',[0,1,0])]:
            spec['endpoints'].append(dict(id=name,component=owner,position=p,axis=[0,1,0]))
        next(e for e in spec['endpoints'] if e['id']=='reduction_input1')['position']=[0,1,0]
        spec['shafts']=[dict(id='section',component='shaftA',a='sa',b='sb')]
        spec['connections'].extend([dict(id='ja',a='variable_output1',b='sa',kind='spherical'),dict(id='jb',a='sb',b='reduction_input1',kind='spherical'),dict(id='bearing_link',a='sb',b='carrier',kind='bearing')])
        self.assertEqual(len(d.validate(spec)['routes']),6)

    def test_migration_keeps_plunge_and_does_not_assume_uuid_starts_with_a_letter(self):
        from driveline_presets import from_project
        import json,tempfile
        spec=graph();roles=['engine','cvt','rear_diff','rl_wheel','rr_wheel','rl_halfshaft']
        components=[dict(Id=('1abc' if r=='rl_halfshaft' else r),MvpRole=r,Name=r) for r in roles]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'definition.json';path.write_text(json.dumps(dict(halfshafts={'1abc':dict(plunge_m=.027)})))
            project=dict(Components=components,MvpTemplates=[dict(Category='drivetrain',Template='cvt_rear_drive')],TemplateDefinitionPath=str(path))
            converted=from_project(project);shaft=converted['shafts'][0]
            self.assertEqual(shaft['legacy_plunge_m'],.027)
            self.assertTrue(shaft['a'].startswith('cad_1abc'))
            self.assertNotIn('axis',next(e for e in converted['endpoints'] if e['id']==shaft['a']))

    def test_native_rate_checks_follow_device_ports_instead_of_axle_names(self):
        sys.path.insert(0,str(ROOT/'dependencies/cad-calibration/Test Harness'))
        from frame_harness.driveline_checks import sampled_checks
        part,contract=d.compile(graph('awd'),['a','b','c'],'v',{});state={}
        for row in part['powertrain'][1:]:
            kind,name,parent,port=row[:4];ratio=2.5 if kind=='cvtGearbox' else row[4].get('gearRatio',1.)
            incoming=state[parent]['output_av2' if port==2 else 'output_av'] if parent in state else 100.
            out=incoming/ratio
            state[name]=dict(input_av=incoming,output_av=out,ratio=ratio)
            if kind in ('differential','splitShaft'):state[name]['output_av2']=out
        checks,_=sampled_checks(contract,[dict(t=15,devices=state),dict(t=16,devices=state)])
        self.assertTrue(all(checks.values()))
        state['drive_front_gears']['input_av']*=2
        checks,_=sampled_checks(contract,[dict(t=15,devices=state)])
        self.assertFalse(checks['drive_front_gears_input_rate_matches_port'])
        state['drive_front_gears']['input_av']/=2;state['drive_front_diff'].pop('output_av2')
        checks,_=sampled_checks(contract,[dict(t=15,devices=state)])
        self.assertFalse(checks['drive_front_diff_native_ratio_law'])

    def test_reviewed_definition_graph_overrides_preset_roles_without_mutating_project(self):
        from component_worker import validate_project
        project=dict(Identity=dict(id='a'*32,namespace='fixture_aaaaaaaa'),
            Components=[dict(Id='front_case',Name='Front case',MvpRole='front_diff',BodyIds=['one_body'])],
            Anchors=[],Connections=[],MvpTemplates=[dict(Category='drivetrain',Template='cvt_rear_drive')])
        reviewed=dict(endpoints=[dict(component='front_case')])
        with patch('component_representation.validate'):
            with self.assertRaisesRegex(ValueError,'outside'):validate_project(project)
            validate_project(project,reviewed)
        self.assertNotIn('Driveline',project)


def physical_fixture(postprocess=None):
    from test_vehicle_template_graph import fixture
    from driveline_presets import from_project
    def customize(spec,components,moments):
        project=dict(Components=components,JointWorkspace=dict(Parameters=spec['parameters'],Bindings=[]),MvpTemplates=[dict(Category=k,Template=v) for k,v in spec['templates'].items()])
        spec['driveline']=from_project(project);spec['driveline']['version']=1;spec['version']=2
        ep={e['id']:e for e in spec['driveline']['endpoints']}
        for e in ep.values():e['position']=moments[e['component']][1].tolist();e['axis']=[1,0,0]
        for s in spec['driveline']['shafts']:
            s.pop('representation',None);s.pop('half_travel_m',None)
            s.pop('legacy_plunge_m',None) # Explicit fixed-length synthetic fixture, not a migrated user's vehicle.
            owner=s['component'];decl=(spec['shafts']|spec['halfshafts'])[owner]
            a,b=decl['inner'],decl['outer']
            if owner=='front_propshaft':a,b=b,a
            ep[s['a']]['position']=list(a);ep[s['b']]['position']=list(b)
            axis=np.array(b)-a;axis/=np.linalg.norm(axis)
            ep[s['a']]['axis']=axis.tolist();ep[s['b']]['axis']=axis.tolist()
        for link in spec['driveline']['connections']:
            if link['kind']!='spherical':continue
            a,b=ep[link['a']],ep[link['b']]
            shaft=a if any(s['a']==a['id'] or s['b']==a['id'] for s in spec['driveline']['shafts']) else b
            other=b if shaft is a else a;other['position']=shaft['position']
        spec['shafts']={};spec['halfshafts']={}
        if postprocess:postprocess(spec,components,moments)
    return fixture('primary',customize)


class DrivelinePhysicsTests(unittest.TestCase):
    def test_fixed_axis_two_section_vehicle_uses_one_housing_and_shared_centre(self):
        import components as c
        from vehicle_templates import generate
        def fixed_routes(spec,components,moments):
            drive=spec['driveline'];drive['version']=3
            endpoints={e['id']:e for e in drive['endpoints']}
            for shaft in drive['shafts'][:]:
                owner=shaft['component']
                next(v for v in components if v['Id']==owner)['MvpRole']='drive_shaft'
                for key in ('a','b'):
                    old=shaft[key]
                    link=next(l for l in drive['connections'] if old in (l['a'],l['b']))
                    port=endpoints[link['b'] if link['a']==old else link['a']]
                    port.update(position=endpoints[old]['position'])
                    if not owner.endswith('_halfshaft'):port['axis']=endpoints[old]['axis']
                    shaft[key]=port['id']
                    drive['connections'].remove(link);drive['endpoints'].remove(endpoints[old])
                shaft['representation']='ideal' if owner.endswith('_halfshaft') else 'fixed_axis'
                if owner=='front_propshaft':
                    b=shaft['b'];pa=np.array(endpoints[shaft['a']]['position']);pb=np.array(endpoints[b]['position'])
                    drive['endpoints'].append(dict(id='shared_centre',component=owner,position=((pa+pb)/2).tolist()))
                    shaft['b']='shared_centre'
                    drive['shafts'].append(dict(id='second_section',component='second_section',a='shared_centre',b=b,representation='fixed_axis'))
                    mass,centre,inertia=moments[owner]
                    moments[owner]=(mass/2,centre,inertia/2);moments['second_section']=moments[owner]
                    components.append(dict(Id='second_section',MvpRole='drive_shaft',Name='Second section',Template='bulk'))
        project,frame,spec,cad=physical_fixture(fixed_routes)
        with patch.object(c,'read_geometry',side_effect=cad):
            structure,_,_,_,contract,meshes,bindings=generate(project,frame,spec)
        sections={s['component']:s for s in structure.driveline_physics['sections']}
        rear,front=(sections[k] for k in ('front_propshaft','second_section'))
        self.assertEqual(rear['endpoints'][1],front['endpoints'][0])
        self.assertEqual(rear['parents'],['rear_final_drive']*2)
        self.assertEqual(rear['parents'],front['parents'])
        self.assertFalse(structure.driveline_physics['rails'])
        self.assertFalse(structure.driveline_physics['joints'])
        for section in (rear,front):
            owner=section['component']
            self.assertEqual(section['half_travel_m'],0)
            self.assertGreater(len(section['nodes']),2)
            self.assertTrue(all(j['kind']=='fixed_axis_locator' for j in structure.joints if j['child']==owner))
            self.assertAlmostEqual(sum(structure.mass_allocations[owner].values()),cad({'Id':owner})[1][0])
            self.assertIn(owner,meshes);self.assertIn(owner,bindings)
        self.assertEqual(contract['driven_wheels'],['FL','FR','RL','RR'])

    def test_ideal_port_routes_use_suspension_hubs_and_no_internal_shaft_nodes(self):
        import components as c
        from vehicle_templates import generate
        def route_ports(spec, components, moments):
            drive=spec['driveline']
            drive['version']=2
            for shaft in drive['shafts']:
                for key in ('a','b'):
                    old=shaft[key]
                    link=next(link for link in drive['connections'] if old in (link['a'],link['b']))
                    shaft[key]=link['b'] if link['a']==old else link['a']
                    drive['connections'].remove(link)
                    drive['endpoints']=[e for e in drive['endpoints'] if e['id']!=old]
                shaft.update(representation='ideal',half_travel_m=.025)
            for device in drive['devices']:
                if device['type']=='wheel':
                    endpoint=next(e for e in drive['endpoints'] if e['id']==device['ports'][0]['endpoint'])
                    endpoint.pop('position');endpoint.pop('axis')
        project,frame,spec,cad=physical_fixture(route_ports)
        with patch.object(c,'read_geometry',side_effect=cad):
            structure,part,_,_,contract,meshes,bindings=generate(project,frame,spec)
        self.assertFalse(structure.driveline_physics['rails'])
        self.assertEqual(contract['driven_wheels'],['FL','FR','RL','RR'])
        for section in structure.driveline_physics['sections']:
            owner=section['component'];self.assertEqual(section['representation'],'ideal')
            self.assertEqual(len(section['nodes']),2);self.assertEqual(section['half_travel_m'],.025)
            self.assertEqual(set(section['nodes']),set(structure.mass_allocations[owner]))
            self.assertEqual(sum(structure.mass_allocations[owner].values()),cad({'Id':owner})[1][0])
            self.assertIn(owner,meshes);self.assertIn(owner,bindings)
        self.assertFalse(any(n.startswith('driveline_axis_') for n in structure.nodes))

    def test_wrong_wheel_terminal_is_rejected_before_frame_calibration(self):
        from vehicle_templates import frame_mount_plan
        project,_,spec,_=physical_fixture()
        terminal=next(d for d in spec['driveline']['devices'] if d.get('wheel')=='FL')['ports'][0]['endpoint']
        next(e for e in spec['driveline']['endpoints'] if e['id']==terminal)['axis']=[0,1,0]
        with self.assertRaisesRegex(ValueError,'hub axis'):frame_mount_plan(spec,project['Components'])

    def test_floating_joint_and_explicit_slider_use_independent_rigid_bodies(self):
        import components as c
        from vehicle_templates import Structure
        from driveline_physics import generate,housing_points
        for kind in ('spherical','slider'):
            with self.subTest(kind=kind):
                spec=graph();spec['connections']=[l for l in spec['connections'] if l['a']!='variable_output1']
                points=[[0,0,0],[0,.5,0],[.2,1,0]] if kind=='spherical' else [[0,0,0],[0,.5,0],[0,1,0]]
                ep={e['id']:e for e in spec['endpoints']}
                ep['variable_output1']['position']=points[0];ep['reduction_input1']['position']=points[2]
                for name,owner,point in [('sa','sectionA',points[0]),('sb','sectionA',points[1]),('sc','sectionB',points[1]),('sd','sectionB',points[2])]:
                    spec['endpoints'].append(dict(id=name,component=owner,position=point,axis=[0,1,0]))
                spec['shafts']=[dict(id='first',component='sectionA',a='sa',b='sb'),dict(id='second',component='sectionB',a='sc',b='sd')]
                spec['connections'].extend([dict(id='ja',a='variable_output1',b='sa',kind='spherical'),dict(id='floating',a='sb',b='sc',kind=kind,travel=.02),dict(id='jb',a='sd',b='reduction_input1',kind='spherical')])
                components=[dict(Id=x,Name=x,MvpRole='',Template='bulk') for x in {e['component'] for e in spec['endpoints']}]
                project=dict(Components=components)
                frame=dict(nodes=[['id','posX','posY','posZ'],['f',0,0,-1,dict(nodeWeight=1,group=['frame'])]],beams=[['id1:','id2:']])
                structure=Structure(frame);structure.driveline_hub_owners={}
                centers={'variable':np.array(points[0]),'reduction':np.array(points[2]),'sectionA':(np.array(points[0])+points[1])/2,'sectionB':(np.array(points[1])+points[2])/2}
                def cad(comp):return [],(2.,centers[comp['Id']],np.eye(3)*.04),{}
                with patch.object(c,'read_geometry',side_effect=cad):
                    for owner in ('variable','reduction'):
                        p=centers[owner];required=housing_points(spec,owner)
                        required.update({owner+'_support_'+str(i):p+v for i,v in enumerate(([-.1,-.1,-.1],[.1,-.1,-.1],[0,.1,.1]))})
                        structure.rigid_component(next(v for v in components if v['Id']==owner),required)
                    contract=generate(spec,structure,project,{}, {},lambda g,o,p: __import__('vehicle_templates').joint_supports(g,o,p))
                self.assertEqual(len(contract['sections']),2)
                self.assertAlmostEqual(sum(structure.mass_allocations['sectionA'].values()),2.)
                self.assertAlmostEqual(sum(structure.mass_allocations['sectionB'].values()),2.)
                if kind=='spherical':
                    a,b=contract['sections'];self.assertEqual(a['endpoints'][1],b['endpoints'][0])
                    self.assertEqual(len([j for j in contract['joints'] if j['kind']=='floating']),1)
                    self.assertFalse(any(j.get('parent')=='frame' for j in contract['joints']))
                else:
                    self.assertEqual(len(contract['rails']),3)
                    self.assertEqual(len(structure.part['slidenodes']),4)
                    for rail in contract['rails']:
                        self.assertAlmostEqual(np.linalg.norm(structure.point(rail['b'])-structure.point(rail['a'])),.04)
                    centers=[(structure.point(r['a'])+structure.point(r['b']))/2 for r in contract['rails']]
                    sliders=[structure.point(r['slider']) for r in contract['rails']]
                    np.testing.assert_allclose(np.mean(centers,axis=0),points[1],atol=1e-12)
                    np.testing.assert_allclose(np.mean(sliders,axis=0),points[1],atol=1e-12)
                    np.testing.assert_allclose(structure.point('driveline_sc'),points[1],atol=1e-12)

    def test_graph_generates_with_cad_owned_rigid_sections(self):
        import components as c
        from vehicle_templates import generate
        project,frame,spec,cad=physical_fixture()
        with patch.object(c,'read_geometry',side_effect=cad):
            graph,part,wheels,_,contract,meshes,bindings=generate(project,frame,spec)
        self.assertEqual(contract['template'],'driveline_graph')
        self.assertEqual(set(contract['driven_wheels']),{'FL','FR','RL','RR'})
        self.assertEqual(len(graph.driveline_physics['sections']),len(spec['driveline']['shafts']))
        for section in spec['driveline']['shafts']:
            owner=section['component'];self.assertIn(owner,meshes)
            self.assertGreater(len(graph.mass_allocations[owner]),2)
            self.assertAlmostEqual(sum(graph.mass_allocations[owner].values()),cad(next(c for c in project['Components'] if c['Id']==owner))[1][0])
            self.assertLess(graph.reports[owner]['center_error_m'],1e-5)


if __name__=='__main__':unittest.main()
