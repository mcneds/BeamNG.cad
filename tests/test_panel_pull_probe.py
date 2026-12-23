import csv
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('panel_pull',ROOT/'tools/probe-panel-pull.py')
probe=importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
spec=importlib.util.spec_from_file_location('panel_trace',ROOT/'tools/analyze-panel-pull-trace.py')
trace=importlib.util.module_from_spec(spec)
spec.loader.exec_module(trace)


class SiteTests(unittest.TestCase):
    def setUp(self):
        positions=[[0,0,0],[1,0,0],[0,1,0],[.2,.2,.3],[.7,.2,.3]]
        names=list('abcde')
        self.part={
            'nodes':[['id','posX','posY','posZ']]+[[name,*xyz] for name,xyz in zip(names,positions)],
            'beams':[['id1:','id2:']]+[[a,b,{'beamSpring':1e3}] for i,a in enumerate(names) for b in names[i+1:]],
            'triangles':[['id1:','id2:','id3:'],['a','b','d'],['c','d','e'],['b','c','e']]
        }
        self.manifest={
            'mass_allocations':{'p':dict.fromkeys(names,.01)},
            'nodes':{n:{'mass_kg':.01} for n in names},
            'component_roles':{'p':'panel','frame':'frame'},
            'mounts':[{'id':str(i),'child':'p','name':f'Fastener {i}','group':f'g{i}','edges':[[n,'outside']]}
                      for i,n in enumerate('abc')]
        }

    def test_selects_real_hood_by_id_or_display_and_never_pulls_a_bolt(self):
        a=probe.select_sites(self.manifest,self.part,{'p':'Hood'},['Hood'])
        self.assertEqual(a,probe.select_sites(self.manifest,self.part,{'p':'Hood'},['p']))
        self.assertEqual(a['p']['name'],'Hood')
        self.assertIn(a['p']['node'],['d','e'])
        self.assertEqual(a['p']['clamped_bolts'],3)
        self.assertGreater(a['p']['mm_per_n'],0)
        self.assertIn(a['p']['node'],a['p']['face'])
        with self.assertRaisesRegex(ValueError,'Unknown or ambiguous'):
            probe.select_sites(self.manifest,self.part,{'p':'Hood'},['Fastener 0'])

    def test_remeshed_target_matches_position_and_normal_instead_of_node_name(self):
        original=probe.select_sites(self.manifest,self.part,{'p':'Hood'})
        baseline=original['p']|dict(node='retired-node',xyz=[.705,.2,.3],axis=[0.,0.,-1.])
        matched=probe.select_sites(self.manifest,self.part,{'p':'Renamed Hood'},matches={'p':baseline})['p']
        self.assertEqual(matched['node'],'e')
        self.assertAlmostEqual(matched['match_distance_m'],.005)
        self.assertGreater(np.dot(matched['axis'],baseline['axis']),0.)
        with self.assertRaisesRegex(ValueError,'do not include component'):
            probe.select_sites(self.manifest,self.part,{},matches={})

    def test_point_bolts_clamp_the_three_native_children_without_axial_edges(self):
        for mount in self.manifest['mounts']:
            child,parent=mount['edges'][0]
            mount.update(edges=[],representation='point_coupler',coupler_nodes=[parent+child,child],coupler_tag=mount['id'])
        site=probe.select_sites(self.manifest,self.part,{'p':'Hood'})['p']
        self.assertEqual(site['clamped_bolts'],3)
        self.assertIn(site['node'],['d','e'])

    def test_most_compliant_site_uses_clamped_load_response(self):
        site=probe.select_sites(self.manifest,self.part,{'p':'Hood'},most_compliant=True)['p']
        self.assertEqual(site['mm_per_n'],site['worst_mm_per_n'])
        with self.assertRaisesRegex(ValueError,'matched site'):
            probe.select_sites(self.manifest,self.part,{},matches={},most_compliant=True)

    def test_clamped_planar_preloaded_beams_have_transverse_stiffness(self):
        points=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[.3,.3,0.]])
        part={'beams':[['id1:','id2:']]+[[n,'d',dict(beamSpring=1000.,beamPrecompression=.9)] for n in 'abc']}
        response=probe.clamped_response(points,list('abcd'),part,[0,1,2],[3],[[0.,0.,1.]])
        self.assertAlmostEqual(response[0],1000/300)

    def test_native_grip_adds_only_three_zero_force_axes_to_private_part(self):
        self.manifest.update(expected_dry_mass_kg=.05,explicit_beams=10)
        before=json.loads(json.dumps(self.part))
        probe.stage_grip(self.part,self.manifest,node='e',distance=4.)
        self.assertEqual(self.part['nodes'][:-3],before['nodes'])
        self.assertEqual(self.part['beams'][:-3],before['beams'])
        self.assertEqual(self.part['triangles'],before['triangles'])
        offsets=[]
        for node,beam in zip(self.part['nodes'][-3:],self.part['beams'][-3:]):
            name=node[0]
            self.assertTrue(node[-1]['fixed'])
            self.assertTrue(all(not node[-1][k] for k in ('collision','selfCollision','staticCollision')))
            self.assertEqual(self.manifest['nodes'][name]['position'],node[1:4])
            self.assertEqual(beam[:2],['e',name])
            self.assertEqual((beam[-1]['beamSpring'],beam[-1]['beamDamp']),(0.,0.))
            offsets.append(np.array(node[1:4])-before['nodes'][-1][1:4])
        np.testing.assert_allclose(offsets,4*np.eye(3))
        self.assertEqual(self.manifest['explicit_beams'],13)
        self.assertAlmostEqual(self.manifest['expected_dry_mass_kg'],.08)
        with self.assertRaisesRegex(ValueError,'anchor name'):
            probe.stage_grip(self.part,self.manifest,node='e',distance=4.)


class RecordingTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path=Path(directory.name)/'panel-pull.csv'
        self.completion={'status':'completed','simulated_seconds':8.,'job_id':'job','session_id':'session'}
        self.rows=[]
        for t in np.arange(3.005,7.955,.005):
            ramp=max(0,min(1,(t-3)/.5,(5-t)/.5))
            self.rows.append([t,10*ramp*ramp*(3-2*ramp),.01,.1,.02,0,0])

    def summarize(self,rows,drag_m=None):
        with self.path.open('w',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['time_s','force_n','target_displacement_m','target_relative_speed_m_s',
                             'max_panel_beam_engineering_strain','broken_panel_beams','broken_mount_beams','commanded_travel_m'])
            writer.writerows(rows)
        return probe.summarize(self.path,self.completion,10.,drag_m)

    def test_signed_grip_must_move_load_and_release(self):
        for sign in (-1,1):
            distance=sign*.45
            rows=[]
            for row in self.rows:
                t=row[0]
                held=t < probe.START+probe.DRAG_DURATION
                travel=distance*min(1.,(t-probe.START)/probe.DRAG_RAMP) if held else 0.
                rows.append([t,2. if held else 0.,*row[2:],travel])
            result=self.summarize(rows,distance)
            self.assertTrue(result['complete'])
            self.assertEqual(result['peak_speed_first_200ms_after_release_m_s'],.1)
            rows[-1][1]=1.
            self.assertFalse(self.summarize(rows,distance)['complete'])
            rows[-1][1]=0.
            for row in rows:row[-1]=0.
            self.assertFalse(self.summarize(rows,distance)['complete'])

    def test_precompressed_beam_does_not_imply_deformed_cad_shape(self):
        self.assertTrue(self.summarize(self.rows)['complete'])
        with self.path.open(newline='') as stream:
            rows=list(csv.DictReader(stream))
        for row in rows:
            row['max_panel_beam_engineering_strain']='9'
            row['max_beam_strain_from_cad']='0.002'
        with self.path.open('w',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        result=probe.summarize(self.path,self.completion,10.)
        self.assertEqual(result['max_panel_strain'],9.)
        self.assertEqual(result['max_beam_strain_from_cad'],.002)

    def test_completed_finite_waveform_includes_release(self):
        result=self.summarize(self.rows)
        self.assertTrue(result['complete'])
        self.assertEqual(result['peak_force_n'],10.)
        self.assertAlmostEqual(result['peak_displacement_m'],.01)
        self.assertEqual(result['broken_mount_beams'],0)

    def test_shape_ignores_rigid_panel_motion_but_detects_distortion_and_inversion(self):
        rest=np.array([[0,0,0],[1,0,0],[0,2,0],[0,0,1]],float)
        moved=rest[:,[2,0,1]]+[3.,-8.,2.]
        bent=moved.copy()
        bent[0,2]+=.08
        mirror=moved.copy()
        mirror[:,2]*=-1
        def measure(*frames):
            with self.path.open('w',newline='') as stream:
                writer=csv.writer(stream)
                writer.writerow(['time_s','node_index','x_m','y_m','z_m'])
                for i,xyz in enumerate(frames):
                    writer.writerows([i+.05,j,*p] for j,p in enumerate(xyz))
            return probe.shape_response(self.path,rest)
        rotated=measure(rest,moved)
        self.assertLess(rotated['peak_vertex_deviation_m'],1e-12)
        self.assertEqual(rotated['handedness']['status'],'preserved')
        result=measure(rest,bent,moved)
        self.assertGreater(result['peak_vertex_deviation_m'],.01)
        self.assertLess(result['final_vertex_deviation_m'],1e-12)
        permanent=measure(rest,mirror)
        self.assertGreater(permanent['peak_rms_m'],.1)
        self.assertTrue(permanent['handedness']['final_mirrored'])
        self.assertAlmostEqual(permanent['handedness']['final_volume_ratio'],-1.)
        self.assertLess(permanent['handedness']['final_reflected_fit_max_m'],1e-12)
        restored=measure(rest,mirror,moved)['handedness']
        self.assertEqual(restored['status'],'mirrored')
        self.assertEqual(restored['mirrored_samples'],1)
        self.assertAlmostEqual(restored['first_mirrored_sample_s'],1.05)
        self.assertAlmostEqual(restored['last_sample_before_first_mirror_s'],.05)
        self.assertFalse(restored['final_mirrored'])
        rest[3]=[1,1,0]
        self.assertEqual(measure(rest,rest[:,[2,0,1]])['handedness']['status'],'not_observable')

    def test_truncated_gapped_nonfinite_stale_and_zero_force_data_fail(self):
        self.assertFalse(self.summarize(self.rows[:-200])['complete'])
        self.assertFalse(self.summarize(self.rows[:40]+self.rows[80:])['complete'])
        self.rows[-1][3]=float('nan')
        self.assertFalse(self.summarize(self.rows)['complete'])
        self.rows[-1][3]=0.
        self.completion['simulated_seconds']=3.
        self.assertFalse(self.summarize(self.rows)['complete'])
        self.completion['simulated_seconds']=8.
        for row in self.rows:row[1]=0
        self.assertFalse(self.summarize(self.rows)['complete'])
        self.assertTrue(probe.summarize(self.path,self.completion,0.)['complete'])

    def test_failure_before_load_retains_native_reason_with_no_telemetry(self):
        self.completion.update(status='failed',reason='Nonfinite or unstable telemetry',simulated_seconds=.5,
                               final_relative_node_speeds={'node':float('-inf')})
        row=self.summarize([])
        self.assertFalse(row['complete'])
        self.assertFalse(row['loading_started'])
        self.assertEqual(row['samples'],0)
        self.assertEqual(row['native_reason'],self.completion['reason'])
        self.assertEqual(row['reason'],self.completion['reason'])
        json.dumps(row,allow_nan=False)

    def test_report_requires_expected_native_fastener_groups_and_identity(self):
        report=dict(job_id='job',session_id='session',status='completed',samples=2,fasteners=[dict(id='bolt',total=2,broken=1)])
        mounts=[dict(id='bolt',edges=[['a','b'],['c','d']])]
        self.path.write_text(json.dumps(report))
        self.assertEqual(probe.fastener_result(self.path,self.completion,mounts,2)[0]['broken'],1)
        with self.assertRaisesRegex(ValueError,'sample count'):
            probe.fastener_result(self.path,self.completion,mounts,3)
        report['fasteners'][0]['broken']=3
        self.path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError,'fastener count'):
            probe.fastener_result(self.path,self.completion,mounts,2)

    def test_point_fastener_report_requires_native_pair_history(self):
        mount=dict(id='bolt',representation='point_coupler',coupler_tag='tag',coupler_nodes=['target','latch'],group='g',edges=[])
        row=dict(id='bolt',total=1,broken=0,attached_once=True,attached=True,detached=False,
                 coupler_tag='tag',coupler_nodes=['target','latch'],parent_cid=1,child_cid=2)
        def read(**changes):
            self.path.write_text(json.dumps(dict(job_id='job',session_id='session',status='completed',samples=2,fasteners=[dict(row,**changes)])))
            return probe.fastener_result(self.path,self.completion,[mount],2)
        self.assertEqual(read()[0]['broken'],0)
        self.assertEqual(read(broken=1,attached=False,detached=True)[0]['broken'],1)
        for invalid in (dict(total=0),dict(attached_once=False),dict(attached=False),dict(broken=1),dict(coupler_tag='other')):
            with self.assertRaisesRegex(ValueError,'Unverified'):read(**invalid)

    def test_grip_matches_native_receipts_force_ceiling_and_unloaded_release(self):
        run=self.path.parent
        identity=dict(job_id='job',session_id='session',anchors=probe.GRIP_ANCHORS,
                      beam_cids=[41,42,43],inactive_at_spawn=True)
        (run/'native-grip-identity.json').write_text(json.dumps(identity))
        release=dict(job_id='job',session_id='session',peak_n=32.,released=True,
                     active_steps=5000,zero_load_release_steps=4880,verified_release_s=2.44)
        def result(**changes):
            (run/'native-grip-release.json').write_text(json.dumps(release|changes))
            return probe.grip_result(run,self.completion,80.)
        self.assertTrue(result()['verified'])
        self.assertFalse(result(peak_n=80.1)['verified'])
        self.assertFalse(result(verified_release_s=.1)['verified'])
        self.assertFalse(result(released=False)['verified'])
        with self.assertRaisesRegex(ValueError,'identity mismatch'):
            result(session_id='old-session')

    def test_trace_gradient_matches_the_screen_and_detects_a_shortening_arm(self):
        xyz=np.array([[.2,.1,.03],[0,0,0],[.5,0,0],[.3,-.2,.04]])
        grad,initial,_=trace.hinge_geometry(xyz)
        np.testing.assert_allclose(grad,probe.gradient(xyz),atol=1e-7)
        disturbed=xyz.copy()
        disturbed[0,1:]*=.01
        new_gradient,arms,_=trace.hinge_geometry(disturbed)
        self.assertAlmostEqual(arms[0]/initial[0],.01)
        self.assertAlmostEqual(np.linalg.norm(new_gradient[0])/np.linalg.norm(grad[0]),100.)
        np.testing.assert_allclose(new_gradient.sum(axis=0),0,atol=1e-10)

    def test_trace_of_point_bolt_reports_separation_when_panel_beam_stretches(self):
        directory=self.path.parent
        nodes=[dict(name=name,mass_kg=.01,rest_xyz_m=[x,0,0],parent=name=='frame')
               for name,x in [('frame',0),('bolt',0),('corner',1)]]
        topology=dict(nodes=nodes,hinges=[],beams=[dict(nodes=['bolt','corner'],fastener=False)],
                      couplers=[dict(id='bolt1',nodes=['frame','bolt'],tag='tag1')])
        (directory/'panel-trace-topology.json').write_text(json.dumps(topology))
        with (directory/'panel-trace.csv').open('w',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['t','node','x','y','z','vx','vy','vz'])
            for t,x in [(0,[0,0,1]),(.0005,[0,.01,1.31])]:
                for index,position in enumerate(x):
                    writer.writerow([t,index,position,0,0,0,0,0])
        report=trace.analyze(directory)
        event,=report['beam_events']
        self.assertAlmostEqual(event['strain'],.3)
        self.assertIsNone(event['max_mount_strain'])
        self.assertAlmostEqual(event['max_coupler_separation_m'],.01)
        self.assertAlmostEqual(report['panel_motion']['max_shape_change_m'],.15)

    def test_trace_motion_removes_rigid_spin_and_translation_for_unequal_masses(self):
        reference=np.array([[0,0,0],[.3,0,0],[0,.2,0],[.1,0,.01]])
        rotated=reference[:,[1,2,0]]+[13.,9.,-4.]
        velocity=np.cross([6.,-4.,120.],rotated)+[-31.,44.,10.]
        masses=np.array([.01,.02,.06,.03])
        clock=np.array([0.,.0005])
        def motion():
            return trace.panel_motion(np.stack((reference,rotated)),np.stack((velocity*0,velocity)),masses,reference,clock)
        self.assertLess(motion()['max_shape_change_m'],1e-12)
        self.assertLess(motion()['max_nonrigid_speed_m_s'],1e-10)
        self.assertLess(motion()['max_step_shape_change_speed_m_s'],1e-8)
        rotated[2,0]+=.08
        velocity[2,0]+=100.
        self.assertGreater(motion()['max_shape_change_m'],.01)
        self.assertGreater(motion()['max_nonrigid_speed_m_s'],10.)
        self.assertGreater(motion()['max_step_shape_change_speed_m_s'],20.)


if __name__=='__main__':
    unittest.main()
