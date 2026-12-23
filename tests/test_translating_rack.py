"""Graph/kinematic checks use analytic moments; native acceptance is separate."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'beamng.cad/FramePipeline'),str(ROOT/'dependencies/cad-calibration/Test Harness')]
from test_vehicle_template_graph import fixture
from test_authored_vehicle import authored
from frame_attachments import active_points,build_project,component_mount_points
from joint_authoring import definition
from vehicle_templates import generate,TemplateModel,frame_mount_plan
from translating_rack import declaration,control_direction,travel_speed,fixed_appearance
from synthetic_vehicle import recipe
from vehicle_wizard.kinematics import Mechanism


def assign_point_rack_bodies(project):
    rack=next(c for c in project['Components'] if c['MvpRole']=='steering_rack')
    members=project['JointWorkspace']['Members']
    rack['BodyIds']=[m['Id']+'_body' for m in members]
    for member,body in zip(members,rack['BodyIds']):
        member['BodyIds']=[body]


class TranslatingRackTests(unittest.TestCase):
    def test_package_preflight_identifies_unattached_rack_housing(self):
        from full_vehicle_worker import template_input
        project,_=authored('primary')
        rack_anchors={a['Id'] for a in project['Anchors'] if a['ComponentId']=='steering_rack'}
        project['Connections']=[c for c in project['Connections']
                                if not rack_anchors.intersection((c['AnchorA'],c['AnchorB']))]
        with self.assertRaisesRegex(ValueError,'Steering rack housing has no chassis attachment'):
            template_input(project,packaging=True)

    def test_fixed_cad_housing_uses_only_reviewed_occurrences_without_rack_fasteners(self):
        project,_=authored('primary')
        assign_point_rack_bodies(project)
        rack=next(c for c in project['Components'] if c['MvpRole']=='steering_rack')
        rack['Configuration']='Design'
        workspace=project['JointWorkspace']
        workspace.update(ScanHash='synthetic-scan',ScanConfiguration='Design',
            RackMotion=dict(AxisSource='tie_rod_points',FixedHousingMemberId='h'))
        workspace['Joints'].clear()
        for member in workspace['Members']:
            member['Selections']=[dict(ComponentReference=member['Id']+'_occurrence')]
        workspace['Placements']=[dict(ComponentId='steering_rack',ComponentReference='h_occurrence',Fixed=True),
                                 dict(ComponentId='steering_rack',ComponentReference='s_occurrence',Fixed=False)]
        with self.assertRaisesRegex(ValueError,'reviewed rack fasteners'):
            definition(project)
        rack_anchors={a['Id'] for a in project['Anchors'] if a['ComponentId']=='steering_rack'}
        project['Connections']=[connection for connection in project['Connections']
                                if not rack_anchors.intersection((connection['AnchorA'],connection['AnchorB']))]
        compiled=definition(project)
        self.assertEqual(compiled['steering']['fixed_housing_member'],'h')
        self.assertNotIn('steering_rack',compiled['fixed_mounts'])
        workspace['Placements'][0]['Fixed']=False
        with self.assertRaisesRegex(ValueError,'Fix the housing occurrence'):
            definition(project)
        workspace['Placements'][0]['Fixed']=True
        workspace['RackMotion']['FixedHousingMemberId']='s'
        with self.assertRaisesRegex(ValueError,'body classifications'):
            definition(project)
        workspace['RackMotion']['FixedHousingMemberId']='h'
        workspace['ScanHash']=None
        with self.assertRaisesRegex(ValueError,'Refresh the native mate scan'):
            definition(project)

    def test_fixed_housing_graph_and_rigid_appearance_exclude_the_moving_rack(self):
        rack_owner='steering_rack'
        members=[dict(Id=key,ComponentId=rack_owner,Kind=kind,Name=kind,GeometryDirectory='synthetic',
                      BodyIds=[key+'_body'],Selections=[dict(ComponentReference=key+'_occurrence')])
                 for key,kind in [('h','housing'),('s','rack')]]
        workspace=dict(Mode='authored',Members=members,ScanHash='synthetic-scan',ScanConfiguration='Design',
                       RackMotion=dict(AxisSource='tie_rod_points',FixedHousingMemberId='h'),
                       Placements=[dict(ComponentId=rack_owner,ComponentReference='h_occurrence',Fixed=True)])
        def customize(spec,components,moments):
            rack=next(c for c in components if c['Id']==rack_owner)
            rack.update(BodyIds=['h_body','s_body'],Configuration='Design')
            points={corner+'.tie_inner':spec['hardpoints'][corner]['tie_inner'] for corner in ('FL','FR')}
            spec['steering']=declaration(dict(Components=components,JointWorkspace=workspace),[],points)
            spec['fixed_mounts'].pop(rack_owner)
        project,frame,spec,cad=fixture('primary',customize)
        project['JointWorkspace']=workspace
        original=cad(dict(Id=rack_owner))[1]
        def geometry(component):
            key=component['Id']
            if key not in ('h','s'):
                return cad(component)
            factor=.6 if key=='h' else .4
            triangles=np.array([[[0.,0.,0.],[.1,0.,0.],[0.,.1,0.]]])+original[1]
            return [(dict(Id=key+'_body'),triangles)],(original[0]*factor,original[1],original[2]*factor),{}
        with patch('components.read_geometry',side_effect=geometry):
            graph,part,_,_,_,meshes,_=generate(project,frame,spec)
        report=graph.fixed_attachment_contract[rack_owner]
        self.assertEqual(report['member'],'h')
        self.assertEqual(set(report['nodes']),set(graph.steering_contract['housing_nodes']))
        self.assertTrue(set(report['nodes']).isdisjoint(graph.steering_contract['slider_nodes']))
        slider=set(graph.steering_contract['slider_nodes'])
        housing=set(report['nodes'])
        self.assertTrue(any(isinstance(row,list) and set(row[:4])<=slider for row in part['torsionbars'][1:]))
        self.assertFalse(any(isinstance(row,list) and slider.intersection(row[:4]) and housing.intersection(row[:4])
                             for row in part['torsionbars'][1:]))
        slider_edges={frozenset(row[:2]) for row in part['beams'][1:]
                      if isinstance(row,list) and set(row[:2])<=slider}
        self.assertEqual(len(slider_edges),len(slider)*(len(slider)-1)//2)
        self.assertEqual(len(part['hydros'][1:]),2)
        contract=graph.steering_contract
        self.assertEqual(contract['actuation_location'],'opposed_tie_endpoints')
        self.assertEqual(len(contract['rail_nodes']),2)
        self.assertEqual(len(contract['rail_sliders']),3)
        self.assertEqual(contract['rail_sliders']['FL_tie_inner'],contract['rail_sliders']['FR_tie_inner'])
        self.assertEqual({row[1] for row in part['hydros'][1:]},{'FL_tie_inner','FR_tie_inner'})
        axis=np.array(contract['axis'])
        for base,moving,options in part['hydros'][1:]:
            offset=graph.point(moving)-graph.point(base)
            np.testing.assert_allclose(offset,(offset@axis)*axis,atol=1e-8)
            self.assertAlmostEqual(options['factor']*(offset@axis),contract['input_to_rack_sign']*contract['half_travel_m'])
            self.assertAlmostEqual(options['inRate']*np.linalg.norm(offset),contract['speed_m_s'])
            a,b=contract['rail_nodes'][contract['rail_sliders'][moving]]
            self.assertGreater((graph.point(moving)-graph.point(a))@axis,contract['half_travel_m'])
            self.assertGreater((graph.point(b)-graph.point(moving))@axis,contract['half_travel_m'])
        self.assertAlmostEqual(sum(graph.mass_allocations[rack_owner].values()),original[0])
        before=copy.deepcopy(part)
        _,props,flex,visual=fixed_appearance(part,graph.steering_contract,meshes[rack_owner],['housing_mesh','slider_mesh'])
        self.assertEqual(part,before)
        self.assertEqual([row[1] for row in props],['housing_mesh','slider_mesh'])
        self.assertTrue(set(visual['nodes'])<=set(report['nodes']))
        self.assertTrue(set(visual['slider']['nodes'])<=set(graph.steering_contract['slider_nodes']))
        self.assertTrue(set(props[1][2:5]).isdisjoint(report['nodes']))
        self.assertEqual(flex,[])
        with self.assertRaisesRegex(ValueError,'housing and slider body assignments'):
            fixed_appearance(part,graph.steering_contract,meshes[rack_owner][:1],['only_housing'])

    def test_symmetric_rack_does_not_steer_under_symmetric_transverse_load(self):
        import json,runpy,tempfile
        workspace=dict(RackMotion=dict(AxisSource='tie_rod_points'),Parameters=dict(rack_half_travel_m=.01),
                       Members=[dict(Id=i,ComponentId='steering_rack',Name=i,Kind=k,GeometryDirectory='fake',Selections=[],BodyIds=[i])
                                for i,k in [('housing','housing'),('slider','rack')]])
        def use_point_axes(spec,components,moments):
            points={corner+'.tie_inner':spec['hardpoints'][corner]['tie_inner'] for corner in ('FL','FR')}
            project=dict(Components=components,JointWorkspace=workspace)
            assign_point_rack_bodies(project)
            spec['steering']=declaration(project,[],points)
        project,frame,spec,cad=fixture('primary',use_point_axes)
        project['JointWorkspace']=workspace
        original=cad(dict(Id='steering_rack'))[1]
        def member_cad(component):
            if component['Id'] not in ('housing','slider'):return cad(component)
            factor=.6 if component['Id']=='housing' else .4
            return [],(original[0]*factor,original[1],original[2]*factor),{}
        with patch('components.read_geometry',side_effect=member_cad):graph,part,*_=generate(project,frame,spec)
        self.assertEqual(graph.steering_contract['axis_source'],'tie_rod_points')
        # Solve the exported static stiffness under symmetric road loads with
        # housing mounts fixed. A symmetric CAD rack must have zero mean axial
        # response; an arbitrary numerical actuator side must not introduce it.
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'rack.jbeam').write_text(json.dumps(dict(rack=part)))
            (root/'manifest.json').write_text(json.dumps(dict(vehicle_directory='.',main_jbeam='rack.jbeam',main_part='rack',
                steering_contract=graph.steering_contract,nodes=graph.nodes)))
            report=runpy.run_path(str(ROOT/'tools/diagnose-rack-stiffness.py'))['diagnose'](root/'manifest.json')
        for load in ('common_vertical','common_fore_aft','opposed'):
            self.assertLess(abs(report['cases'][load]['mean_axial_m']),1e-8,load)

    def test_control_direction_follows_front_and_rear_racks_and_reversed_axis(self):
        for ahead in (False,True):
            for axis_sign in (-1,1):
                with self.subTest(ahead=ahead,axis_sign=axis_sign):
                    spec=recipe('primary')
                    spec['steering']=dict(kind='translating_rack',axis=[axis_sign,0.,0.],half_travel_m=.01)
                    if ahead:
                        for corner in ('FL','FR'):
                            p=spec['hardpoints'][corner]
                            for key in ('tie_inner','tie_outer'):p[key][1]=2*p['hub'][1]-p[key][1]
                    control=control_direction(spec)
                    self.assertEqual(control['input_to_rack_sign'],axis_sign*(-1 if ahead else 1))
                    for corner in ('FL','FR'):
                        linkage=Mechanism(TemplateModel(spec),corner)
                        _,zero=linkage.solve(0,0)
                        def toe(p):
                            a=p['hub_axis']-p['hub'];a*=1 if a[0]>0 else -1
                            return np.arctan2(a[1],a[0])
                        for command in (-.7,.7):
                            _,pose=linkage.solve(0,command*.01*control['input_to_rack_sign'])
                            self.assertLess(command*(toe(pose)-toe(zero)),0.)

    def test_opposed_front_linkages_are_rejected(self):
        spec=recipe('primary');spec['steering']=dict(kind='translating_rack',axis=[1.,0,0],half_travel_m=.01)
        p=spec['hardpoints']['FR']
        for key in ('tie_inner','tie_outer'):p[key][1]=2*p['hub'][1]-p[key][1]
        with self.assertRaisesRegex(ValueError,'opposite directions'):control_direction(spec)

    def test_opposed_actuators_and_independent_rigid_members_preserve_cad_mass(self):
        def authored(spec,components,moments):
            spec['steering']=dict(kind='translating_rack',component='steering_rack',housing_member='housing',rack_member='slider',axis=[np.cos(.03),np.sin(.03),0],half_travel_m=.01)
        project,frame,spec,cad=fixture('primary',authored)
        project['JointWorkspace']=dict(Members=[dict(Id=i,ComponentId='steering_rack',Name=i,Kind=k,GeometryDirectory='fake',Selections=[],BodyIds=[i]) for i,k in [('housing','housing'),('slider','rack')]])
        original=cad(dict(Id='steering_rack'))[1]
        def member_cad(component):
            if component['Id'] not in ('housing','slider'):return cad(component)
            factor=.6 if component['Id']=='housing' else .4
            return [],(original[0]*factor,original[1],original[2]*factor),{}
        with patch('components.read_geometry',side_effect=member_cad):graph,part,*_=generate(project,frame,spec)
        self.assertEqual(len(part['hydros'][1:]),2)
        # The assembled budget may reduce both supports for this light fixture.
        # They share the former requested total, rather than doubling it.
        self.assertLessEqual(sum(row[2]['beamSpring'] for row in part['hydros'][1:]),1500000.)
        self.assertLessEqual(sum(row[2]['beamDamp'] for row in part['hydros'][1:]),60.)
        np.testing.assert_allclose([part['hydros'][1][2][k] for k in ('beamSpring','beamDamp')],
                                   [part['hydros'][2][2][k] for k in ('beamSpring','beamDamp')],rtol=1e-6)
        np.testing.assert_allclose(graph.point(part['hydros'][1][0])+graph.point(part['hydros'][2][0]),2*graph.point(part['hydros'][1][1]),atol=1e-10)
        self.assertEqual([v['rack_motion_sign'] for v in graph.steering_contract['actuators']],[1,-1])
        self.assertAlmostEqual(part['hydros'][1][2]['factor'],-part['hydros'][2][2]['factor'])
        actuator=part['hydros'][1]
        np.testing.assert_allclose(graph.point(actuator[1]),(graph.point('FL_tie_inner')+graph.point('FR_tie_inner'))/2,atol=1e-10)
        self.assertNotIn(actuator[1],('FL_tie_inner','FR_tie_inner'))
        rest=np.linalg.norm(graph.point(actuator[1])-graph.point(actuator[0]))
        for key in ('inRate','outRate','autoCenterRate'):
            self.assertAlmostEqual(actuator[2][key]*rest,.1)
        self.assertEqual(graph.steering_contract['speed_m_s'],.1)
        for command in (-.7,.7):
            displacement=command*actuator[2]['factor']*rest
            for corner in ('FL','FR'):
                _,pose=Mechanism(TemplateModel(spec),corner).solve(0,displacement)
                axis=pose['hub_axis']-pose['hub'];axis*=1 if axis[0]>0 else -1
                toe=np.arctan2(axis[1],axis[0])
                self.assertLess(command*toe,0.,'Positive BeamNG input must steer right (-yaw)')
        self.assertEqual(len(part['slidenodes'][1:]),4)
        contract=graph.steering_contract
        center=contract['actuator_nodes'][1]
        self.assertEqual(contract['rail_nodes'][contract['rail_sliders'][center]],
                         [item['nodes'][0] for item in contract['actuators']])
        self.assertLessEqual(graph.connection_budget['final_step_eigenvalue'],3.20001)
        self.assertAlmostEqual(sum(graph.mass_allocations['steering_rack'].values()),original[0],places=7)
        self.assertNotIn('FL_tie_inner',frame['cadMountPatches'])
        for corner in ('FL','FR'):
            pair={corner+'_tie_inner',corner+'_tie_outer'}
            self.assertTrue(any(isinstance(row,list) and set(row[:2])==pair for row in part['beams'][1:]))
        self.assertEqual(len(graph.moving_render['steering_rack']),2)
        self.assertTrue(set(graph.steering_contract['slider_nodes']).isdisjoint(graph.steering_contract['housing_nodes']))

    def test_joint_review_and_complete_member_partition_are_required(self):
        project=dict(Components=[dict(Id='rack',MvpRole='steering_rack')],JointWorkspace=dict(Members=[dict(Id='h',ComponentId='rack',Kind='housing'),dict(Id='s',ComponentId='rack',Kind='rack')]))
        joint=dict(Id='j',Kind='prismatic',Status='review',ParentMember='h',ChildMember='s',Axis=[1.,0,0])
        with self.assertRaisesRegex(ValueError,'Review one'):declaration(project,[joint],{})
        joint['Status']='approved';project['JointWorkspace']['Parameters']=[dict(Key='rack_half_travel_m',Value=.017)]
        self.assertEqual(declaration(project,[joint],{})['half_travel_m'],.017)
        project['JointWorkspace']['Parameters'].append(dict(Key='rack_speed_m_s',Value=.08))
        self.assertEqual(declaration(project,[joint],{})['speed_m_s'],.08)
        project['JointWorkspace']['Members'].append(dict(Id='extra',ComponentId='rack',Kind='rack'))
        with self.assertRaisesRegex(ValueError,'Classify'):declaration(project,[joint],{})

    def test_authored_point_and_mate_axes_compile_equivalent_racks(self):
        project,_=authored('primary')
        native=definition(project)
        workspace=project['JointWorkspace']
        self.assertEqual(native['steering']['axis_source'],'native_mate')
        self.assertEqual(native['joint_contract']['native_joints'],['rack_joint'])
        assign_point_rack_bodies(project)
        workspace['Joints'].clear()
        workspace['RackMotion']=dict(AxisSource='tie_rod_points')
        tie_points=definition(project)
        project['Anchors'].extend(dict(Id=key,ComponentId='steering_rack',Status='resolved',Position=position)
                                  for key,position in (('rack-a',[.2,.1,.3]),('rack-b',[-.2,.1,.3])))
        workspace['RackMotion']=dict(AxisSource='axis_points',AxisPointAId='rack-a',AxisPointBId='rack-b')
        separate_points=definition(project)
        for source,compiled in (('tie_rod_points',tie_points),('axis_points',separate_points)):
            with self.subTest(source=source):
                self.assertEqual(compiled['steering']['axis_source'],source)
                self.assertNotIn('joint_id',compiled['steering'])
                self.assertEqual(compiled['joint_contract']['native_joints'],[])
                for key in ('kind','component','housing_member','rack_member','axis','half_travel_m','speed_m_s'):
                    self.assertEqual(compiled['steering'][key],native['steering'][key])
                self.assertEqual(compiled['hardpoints'],native['hardpoints'])
                self.assertEqual(frame_mount_plan(compiled,project['Components']),frame_mount_plan(native,project['Components']))
                self.assertEqual(control_direction(compiled),control_direction(native))

    def test_separate_rack_axis_uses_its_direction_and_keeps_the_tie_rod_centres(self):
        project,_=authored('primary')
        assign_point_rack_bodies(project)
        workspace=project['JointWorkspace']
        workspace['Joints'].clear()
        workspace['RackMotion']=dict(AxisSource='tie_rod_points')
        tie_points=definition(project)
        project['Anchors'].extend(dict(Id=key,ComponentId='steering_rack',Status='resolved',Position=position)
                                  for key,position in (('rack-a',[.2,.1,.3]),('rack-b',[-.2,.12,.3])))
        workspace['RackMotion']=dict(AxisSource='axis_points',AxisPointAId='rack-a',AxisPointBId='rack-b')
        separate_points=definition(project)
        expected=np.array([.4,-.02,0.])
        np.testing.assert_allclose(separate_points['steering']['axis'],expected/np.linalg.norm(expected))
        self.assertEqual(separate_points['hardpoints'],tie_points['hardpoints'])
        self.assertEqual(frame_mount_plan(separate_points,project['Components']),frame_mount_plan(tie_points,project['Components']))
        self.assertNotEqual(control_direction(separate_points)['toe_gain_rad_per_m'],control_direction(tie_points)['toe_gain_rad_per_m'])

    def test_point_axis_requires_current_explicit_points_and_valid_direction(self):
        project=dict(Components=[dict(Id='rack',MvpRole='steering_rack',BodyIds=['a-body','b-body'])],
                     JointWorkspace=dict(Members=[dict(Id='h',ComponentId='rack',Kind='housing',BodyIds=['a-body']),
                                                  dict(Id='s',ComponentId='rack',Kind='rack',BodyIds=['b-body'])]))
        workspace=project['JointWorkspace']
        workspace['RackMotion']=dict(AxisSource='unconfigured')
        points={'FL.tie_inner':[.2,.1,.3],'FR.tie_inner':[-.2,.1,.3]}
        with self.assertRaisesRegex(ValueError,'Choose the steering rack axis source'):declaration(project,[],points)
        workspace['RackMotion']=dict(AxisSource='tie_rod_points')
        with self.assertRaisesRegex(ValueError,'right front inner'):declaration(project,[],{'FL.tie_inner':[0,0,0]})
        with self.assertRaisesRegex(ValueError,'must be distinct'):declaration(project,[],dict.fromkeys(points,[0,0,0]))
        workspace['RackMotion']=dict(AxisSource='axis_points',AxisPointAId='a',AxisPointBId='b')
        anchors=[dict(Id='a',ComponentId='rack',Status='resolved',Position=[0,0,0]),
                 dict(Id='b',ComponentId='rack',Status='resolved',Position=[1,0,0])]
        for change,message in ((dict(ComponentId='frame'),'axis point B on the steering rack group'),
                               (dict(Status='needs_repair'),'axis point B on the steering rack group'),
                               (dict(GeneratedSource='auto_connect'),'axis point B on the steering rack group'),
                               (dict(Position=[float('nan'),0,0]),'Repair steering rack axis point B'),
                               (dict(Position=[0,0,0]),'must be distinct'),
                               (dict(Position=[0,1,0]),'predominantly lateral')):
            project['Anchors']=[anchors[0],anchors[1]|change]
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,message):declaration(project,[],points)
        project['Anchors']=anchors
        with self.assertRaisesRegex(ValueError,'need separation'):
            declaration(project,[],{'FL.tie_inner':[0,1,0],'FR.tie_inner':[0,-1,0]})
        workspace['RackMotion']['AxisPointBId']='missing'
        with self.assertRaisesRegex(ValueError,'axis point B'):declaration(project,[],points)

    def test_point_axis_preserves_native_constraint_review(self):
        project,_=authored('primary')
        assign_point_rack_bodies(project)
        workspace=project['JointWorkspace']
        workspace['RackMotion']=dict(AxisSource='tie_rod_points')
        rack=workspace['Joints'][0]
        with self.assertRaisesRegex(ValueError,'Native rack:.*Positioning only'):definition(project)
        rack['Status']='review'
        with self.assertRaisesRegex(ValueError,'before generation: Native rack'):definition(project)
        rack['Status']='positioning_only'
        self.assertEqual(definition(project)['joint_contract']['native_joints'],[])
        workspace['Joints'].append(dict(Id='extra',Name='Unbound hinge',Status='approved',Kind='revolute'))
        with self.assertRaisesRegex(ValueError,'Unbound hinge:.*Unused constraints'):definition(project)

    def test_point_axis_requires_a_complete_disjoint_body_partition(self):
        project,_=authored('primary')
        assign_point_rack_bodies(project)
        workspace=project['JointWorkspace']
        workspace['Joints'].clear()
        workspace['RackMotion']=dict(AxisSource='tie_rod_points')
        housing,slider=workspace['Members']
        for invalid in ([],housing['BodyIds'],['outside-body']):
            slider['BodyIds']=invalid
            with self.subTest(invalid=invalid),self.assertRaisesRegex(ValueError,'every steering rack body exactly once'):
                definition(project)

    def test_dormant_axis_points_do_not_enter_the_build_view(self):
        rack_motion=dict(AxisSource='axis_points',AxisPointAId='rack-a',AxisPointBId='rack-b')
        anchors=[dict(Id=key,ComponentId='rack') for key in ('rack-a','rack-b','other')]
        project=dict(Components=[dict(Id='rack')],Anchors=anchors,Connections=[],
                     JointWorkspace=dict(Mode='authored',RackMotion=rack_motion))
        self.assertEqual(active_points(project)[0],anchors)
        self.assertEqual(component_mount_points(project),anchors[2:])
        rack_motion['AxisSource']='tie_rod_points'
        self.assertEqual(build_project(project)['Anchors'],anchors[2:])
        self.assertEqual(project['Anchors'],anchors)
        project['Connections']=[dict(AnchorA='other',AnchorB='rack-a')]
        project['Driveline']=dict(endpoints=[dict(axis_anchor='rack-b')])
        self.assertEqual(active_points(project)[0],anchors)
        self.assertEqual(component_mount_points(project),[anchors[0],anchors[2]])

    def test_rack_speed_requires_finite_physical_units(self):
        for speed in (0.,-.1,float('nan'),float('inf'),.501):
            with self.subTest(speed=speed),self.assertRaisesRegex(ValueError,'Rack speed'):travel_speed(speed)
        self.assertEqual(travel_speed(.005),.005)
        self.assertEqual(travel_speed(.5),.5)


if __name__=='__main__':unittest.main()
