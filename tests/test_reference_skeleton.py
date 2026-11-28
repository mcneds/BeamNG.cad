"""Published UI references must preserve the tested geometry and point semantics."""
import importlib.util
import json
import math
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('publish_reference',ROOT/'tools/publish-reference-skeleton.py')
publisher=importlib.util.module_from_spec(spec);spec.loader.exec_module(publisher)


class ReferenceSkeletonTests(unittest.TestCase):
    def test_sides_are_named_while_facing_forward(self):
        for name in ('primary','alternate'):
            data=json.loads((ROOT/f'beamng.cad/FramePipeline/reference/{name}.json').read_text())
            for role,part in data['roles'].items():
                if not role.startswith(('fl_','fr_','rl_','rr_')) or not part['vertices']:continue
                mean_x=sum(p[0] for p in part['vertices'])/len(part['vertices'])
                self.assertGreater(mean_x*(1 if role[1]=='l' else -1),0,role)
    def test_packaged_assets_have_valid_meshes_and_catalog_requests(self):
        for name in ('primary','alternate'):
            data=json.loads((ROOT/f'beamng.cad/FramePipeline/reference/{name}.json').read_text())
            self.assertEqual(64,len(data['provenance']['manifest_sha256']))
            self.assertTrue(data['provenance']['files'])
            for role,part in data['roles'].items():
                self.assertEqual(publisher.CATALOG[role]['hardpoints'],[m['id'] for m in part['markers']])
                for edge in part['edges']:
                    self.assertTrue(all(0<=i<len(part['vertices']) for i in edge))
                for point in part['vertices']+[p for m in part['markers'] for p in m['positions']]:
                    self.assertEqual(3,len(point));self.assertTrue(all(math.isfinite(v) for v in point))
                for marker in part['markers']:
                    self.assertTrue(marker['source'] if marker['positions'] else marker['note'])

    def test_axis_is_two_declared_points_not_a_direction_vector(self):
        definition=dict(hardpoints={'FL':dict(hub=[.75,0,.29],hub_axis=[.85,0,.29])},fixed_mounts={},halfshafts={},shafts={})
        axis=next(m for m in publisher.markers('fl_wheel',definition) if m['id']=='wheel_axis')
        self.assertEqual([[.75,0,.29],[.85,0,.29]],axis['positions'])

    def test_coplanar_diagonals_are_not_physical_members(self):
        # Checked-in panel meshes are two triangles, but show the four boundary edges.
        data=json.loads((ROOT/'beamng.cad/FramePipeline/reference/primary.json').read_text())
        self.assertEqual(8,len(data['roles']['panel']['edges']))  # floor and nose

    def test_layouts_keep_distinct_rear_parts_and_missing_axes_explicit(self):
        primary=json.loads((ROOT/'beamng.cad/FramePipeline/reference/primary.json').read_text())
        alternate=json.loads((ROOT/'beamng.cad/FramePipeline/reference/alternate.json').read_text())
        self.assertIn('rl_trailing_arm',primary['roles']);self.assertNotIn('rl_upper_wishbone',primary['roles'])
        self.assertIn('rl_upper_wishbone',alternate['roles']);self.assertNotIn('rl_trailing_arm',alternate['roles'])
        markers={m['id']:m for m in primary['roles']['rl_trailing_arm']['markers']}
        self.assertEqual([[.4,1.33,.29]],markers['pivot_axis_a']['positions'])
        self.assertEqual(markers['spring_mount']['positions'],markers['damper_mount']['positions'])
        output=next(m for m in primary['roles']['engine']['markers'] if m['id']=='output_axis')
        self.assertEqual([],output['positions']);self.assertIn('Not explicitly located',output['note'])

    def test_chassis_ball_reference_contains_declared_native_layout(self):
        data=json.loads((ROOT/'beamng.cad/FramePipeline/reference/ball-radius-toe.json').read_text())
        self.assertEqual('trailing_ball_radius_toe',data['templates']['rear_suspension'])
        self.assertEqual('synthetic native CAD export',data['provenance']['kind'])
        self.assertTrue(data['provenance']['files'])
        for corner in ('rl','rr'):
            arm=data['roles'][corner+'_trailing_arm']
            upright=data['roles'][corner+'_upright']
            for part in (arm,upright):
                self.assertTrue(part['vertices'] and part['edges'])
                self.assertTrue(all(0 <= index < len(part['vertices']) for edge in part['edges'] for index in edge))
            markers={m['id']:m for m in arm['markers']}
            self.assertEqual('hardpoints.'+corner.upper()+'.trailing_ball',markers['chassis_ball']['source'])
            self.assertEqual(1,len(markers['chassis_ball']['positions']))
            self.assertNotIn('pivot_axis_a',markers)
            for name in ('carrier_axis_a','carrier_axis_b'):
                other=next(m for m in upright['markers'] if m['id']==name)
                self.assertEqual(1,len(other['positions']))
                self.assertEqual(markers[name]['positions'],other['positions'])
            for link in ('upper','lower'):
                role=corner+'_'+link+'_radius_rod'
                declared='radius_'+link+'_outer'
                arm_marker=markers[link+'_radius_joint']
                rod_marker=next(m for m in data['roles'][role]['markers'] if m['id']=='arm_joint')
                self.assertEqual('hardpoints.'+corner.upper()+'.'+declared,rod_marker['source'])
                self.assertEqual(1,len(rod_marker['positions']))
                self.assertEqual(rod_marker['source'],arm_marker['source'])
                self.assertEqual(rod_marker['positions'],arm_marker['positions'])

    def test_radius_rod_outer_marker_follows_the_layout_attachment(self):
        point=[.62,1.98,.4]
        for template,marker in (('trailing_ball_radius_toe','arm_joint'),('trailing_radius_toe','upright_joint')):
            definition=dict(templates={'rear_suspension':template},hardpoints={'RL':{'radius_upper_outer':point}})
            markers={m['id']:m for m in publisher.markers('rl_upper_radius_rod',definition)}
            self.assertEqual({'chassis_joint',marker},set(markers))
            self.assertEqual([point],markers[marker]['positions'])

    def test_native_shaft_markers_use_declared_tube_endpoints(self):
        fixture=dict(kind='synthetic_native_vehicle',hardpoints={},components=[
            dict(role='front_propshaft',primitives=[dict(kind='tube',a=[0,.12,.34],b=[0,1.78,.34])]),
        ])
        markers={m['id']:m for m in publisher.markers('front_propshaft',fixture)}
        self.assertEqual([[0,.12,.34]],markers['front_joint']['positions'])
        self.assertEqual([[0,1.78,.34]],markers['rear_joint']['positions'])
        self.assertEqual('components[0].primitives[0].b',markers['rear_joint']['source'])
        data=json.loads((ROOT/'beamng.cad/FramePipeline/reference/ball-radius-toe.json').read_text())
        for role in ('fl_halfshaft','fr_halfshaft','rl_halfshaft','rr_halfshaft','front_propshaft','cvt_output_shaft'):
            markers=data['roles'][role]['markers']
            self.assertEqual(2,len(markers),role)
            self.assertTrue(all(len(m['positions'])==1 and m['source'].startswith('components[') for m in markers),role)

if __name__=='__main__':unittest.main()
