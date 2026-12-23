import copy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from test_components import box_geometry
from auto_connect import sorted_facets
from vehicle_calibration import FORMAT, apply_angular_brace_limits, apply_frame_tearing, calibrated_definition, encoded, input_seals, load, parse, validate_inputs
from frame_support_reduction import protected_edges


class VehicleCalibrationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        geometry = self.root/'geometry'
        box_geometry(geometry, (.2, .1, .04), (0, 0, .025), mass=1.)
        self.project = {'Components': [{'Id': 'hood', 'Name': 'Hood', 'GeometryDirectory': str(geometry)}]}
        self.definition = {'hardpoints': {'FL': {'hub': [1., 0., 0.]}}, 'parameters': {'rack_speed_m_s': .055}}
        self.frame = {'nodes': [['id', 'posX', 'posY', 'posZ'], ['test__n0', 0, 0, 0, {}]]}
        self.reference = {'reference_cases': ['flex']}
        self.profile = dict(format=FORMAT, version=1, name='Reviewed calibration',
                            inputs=input_seals(self.project, self.definition, self.frame, self.reference, 'test'),
                            mass=dict(loaded_kg=1.5, wheel_kg=1.5, hardpoints_kg={'upper_ball': 6.},
                                      upright='hardpoint_lumped'),
                            steering=dict(front_damping=150., rear_damping=25., rack_multiplier=1.5),
                            internal_capacity={}, rear_pickups={}, remove_frame_support_links=0)

    def test_pickup_mode_uses_local_geometry_and_requires_both_paths(self):
        from pickup_angular import apply

        offsets = [[.1, 0, 0], [0, .1, 0], [0, .1, .1]]
        mode = dict(patches=['left', 'right'], support_offsets=offsets,
                    spring_Nm_rad=800., yield_Nm=30., strength_Nm=50.)
        for width, shift, prefix in [(1., 0., 'original'), (4., 7., 'renumbered')]:
            part = dict(nodes=[['id', 'posX', 'posY', 'posZ']],
                        beams=[['id1:', 'id2:']], cadMountPatches={})
            expected = []
            for side, sign in [('left', 1), ('right', -1)]:
                origin = shift - sign * width / 2
                pivot = f'{prefix}_{side}'
                supports = [f'{pivot}_{n}' for n in range(3)]
                part['nodes'].append([pivot, origin, shift, shift])
                for name, (x, y, z) in zip(supports, offsets):
                    part['nodes'].append([name, origin + sign * width * x, shift + width*y, shift + width*z])
                path = [supports[0], pivot, supports[1], supports[2]]
                part['beams'].extend([a, b] for a, b in zip(path, path[1:]))
                part['cadMountPatches'][side] = dict(parents=[pivot], frame_supports=supports[::-1])
                expected.append(path)
            incomplete = copy.deepcopy(part)
            incomplete['beams'].pop()
            with self.assertRaisesRegex(ValueError, 'existing beam edges'):
                apply(incomplete, mode)
            self.assertNotIn('torsionbars', incomplete)
            self.assertEqual([row[:4] for row in apply(part, mode)], expected)
            with self.assertRaises(ValueError):
                apply(part, mode)
            self.assertEqual(len(part['torsionbars']), 3)

    def test_frame_fracture_path_requires_calibrated_tearing(self):
        path = dict(id='front_span', body_id='source_tube', trigger=['a', 'b'],
                    followers=[['b', 'c']], torsionbars=[])
        record = self.profile | dict(version=3, frame_tear_extension_ratio=.08,
                                     steering=self.profile['steering'] | {'front_damping_cap': 80},
                                     frame_fracture_paths=[path])
        self.assertEqual(parse(encoded(record))['frame_fracture_paths'], [path])
        with self.assertRaises(ValueError):
            parse(encoded(self.profile | dict(frame_fracture_paths=[path])))
        with self.assertRaises(ValueError):
            parse(encoded(record | dict(frame_fracture_paths=[path, path])))

    def test_reviewed_record_and_project_default(self):
        from hashlib import sha256

        self.assertEqual(load(self.project, self.root/'project.json'), (None, None, None))
        raw = encoded(self.profile)
        record = self.root/'calibration.json'
        record.write_bytes(raw)
        self.project['VehicleCalibration'] = dict(File=record.name, Sha256=sha256(raw).hexdigest())
        profile, _, _ = load(self.project, self.root/'project.json')
        tuned = calibrated_definition(self.definition, profile)
        self.assertEqual(tuned['parameters']['minimum_loaded_node_kg'], 1.5)
        self.assertEqual(tuned['parameters']['rack_speed_m_s'], .055)
        self.assertNotIn('minimum_loaded_node_kg', self.definition['parameters'])
        record.write_bytes(raw+b'\n')
        with self.assertRaisesRegex(ValueError, 'calibration changed'):
            load(self.project, self.root/'project.json')

    def test_changed_inputs_are_named_and_namespace_is_ignored(self):
        # Moving a build into a separately named selector does not change its fit inputs.
        frame = copy.deepcopy(self.frame)
        frame['nodes'][1][0] = 'separate__n0'
        validate_inputs(self.profile, self.project, self.definition, frame, self.reference, 'separate')
        self.project['Components'][0]['CustomMassKg'] = 2.
        self.definition['hardpoints']['FL']['hub'][0] += .01
        with self.assertRaisesRegex(ValueError, 'resolved joints.*Hood'):
            validate_inputs(self.profile, self.project, self.definition, frame, self.reference, 'separate')

    def test_malformed_record(self):
        self.profile['internal_capacity'] = {'n0|n1': {'beamDamp': 1}}
        with self.assertRaisesRegex(ValueError, 'capacity row'):
            parse(encoded(self.profile))

    def test_reviewed_frame_tearing_preserves_elastic_tangents_and_attachment_release(self):
        profile = self.profile | {'version': 3, 'frame_tear_extension_ratio': .08,
                                  'steering': self.profile['steering'] | {'front_damping_cap': 80}}
        self.assertEqual(parse(encoded(profile)), profile)
        for invalid in (profile | {'version': 2}, profile | {'frame_tear_extension_ratio': 0},
                        profile | {'frame_tear_extension_ratio': True}):
            with self.assertRaises(ValueError):
                parse(encoded(invalid))
        defaults = dict(beamSpring=1000., beamDamp=2., beamStrength=30., beamDeform=20.)
        rows = [['id1:', 'id2:'], defaults, ['a','b'], ['b','c',{'beamSpring': 100.}],
                ['a','panel'], ['a','c',{'beamStrength': 1e30}], ['b','d',{'breakGroup':'bolt'}]]
        frame = {n: {'position': [i, 0, 0]} for i,n in enumerate('abcd')}
        untouched = copy.deepcopy(rows[4:])
        report = apply_frame_tearing({'beams': rows}, frame, frame, .08)
        self.assertEqual(report['axial_beams'], 2)
        self.assertEqual(rows[2][2]['beamLongBound'], .08)
        self.assertEqual(rows[2][2]['deformLimitExpansion'], 1.08)
        self.assertIs(rows[2][2]['cadFrameTear'], True)
        self.assertEqual(rows[3][2]['beamLongBound'], .3)
        self.assertEqual(rows[2][2]['deformLimitStress'], 30.)
        self.assertEqual(rows[2][2]['springExpansion'], 1000.)
        self.assertEqual(rows[2][2]['dampExpansion'], 2.)
        self.assertEqual(rows[2][2]['beamStrength'], 1000.)
        self.assertEqual(rows[4:], untouched)

    def test_angular_limits_require_the_reviewed_braces(self):
        limits = dict(rows=['a|b|c|d'], yield_rotation_rad=.04, break_rotation_rad=.08)
        record = self.profile | dict(version=3, frame_tear_extension_ratio=.08, angular_brace_limits=limits,
                                     steering=self.profile['steering'] | {'front_damping_cap': 80})
        self.assertEqual(parse(encoded(record)), record)
        for invalid in (limits | {'rows': limits['rows']*2}, limits | {'break_rotation_rad': .02}):
            with self.assertRaises(ValueError):
                parse(encoded(record | {'angular_brace_limits': invalid}))
        cap = dict(spring=500., damp=3., deform=1e30, strength=1e30)
        part = dict(torsionbars=[['id1:', 'id2:', 'id3:', 'id4:'], ['test__a','b','c','d', cap],
                                 ['a','d','e','f', dict(cap)]])
        with self.assertRaisesRegex(ValueError, 'missing'):
            apply_angular_brace_limits(part, 'test', limits | {'rows': ['a|b|c|d', 'b|c|d|z']})
        self.assertEqual(cap['strength'], 1e30)
        self.assertEqual(apply_angular_brace_limits(part, 'test', limits), 1)
        self.assertEqual(cap, dict(spring=500., damp=3., deform=20., strength=40.))
        self.assertEqual(part['torsionbars'][-1][-1]['strength'], 1e30)

    def test_front_damping_cap_preserves_screened_distribution(self):
        from vehicle_calibration import finish_assembly

        steering = self.profile['steering']
        steering['front_damping_cap'] = 24.
        with self.assertRaisesRegex(ValueError, 'version 2'):
            parse(encoded(self.profile))
        self.profile['version'] = 2
        parse(encoded(self.profile))
        steering['front_damping_cap'] = 151.
        with self.assertRaisesRegex(ValueError, 'front damping cap'):
            parse(encoded(self.profile))
        steering['front_damping_cap'] = 24.
        angular = {'FL': [{'damp': 15.}, {'damp': 45.}], 'FR': [{'damp': 20.}],
                   'RL': [{'damp': 30.}], 'RR': [{'damp': 0.}]}
        budget = {'final_step_eigenvalue': 3.1}
        report = finish_assembly({'beams': []}, (angular, [], []), steering, budget)
        self.assertEqual(report['front_damping_before_cap'], {'FL': 60., 'FR': 20.})
        self.assertEqual(angular['FL'], [{'damp': 6.}, {'damp': 18.}])
        self.assertEqual(report['damping'], {'FL': 24., 'FR': 20., 'RL': 30., 'RR': 0.})
        self.assertTrue(budget['final_step_eigenvalue_is_upper_bound'])

    def test_front_pivot_release_preserves_each_screened_weight(self):
        from vehicle_calibration import finish_assembly

        release = dict(spring_nm_per_rad=.001, break_rotation_rad=.8)
        steering = self.profile['steering'] | dict(front_damping_cap=24., front_damper_release=release)
        profile = self.profile | dict(version=4, steering=steering, frame_tear_extension_ratio=.08)
        self.assertEqual(parse(encoded(profile)), profile)
        with self.assertRaisesRegex(ValueError, 'version 4'):
            parse(encoded(profile | {'version': 3}))
        for invalid in (0, -1, 4):
            settings = steering | dict(front_damper_release=release | dict(break_rotation_rad=invalid))
            with self.assertRaises(ValueError):
                parse(encoded(profile | dict(steering=settings)))
        dt = .0005
        original = dict(spring=0., damp=2., deform=1e30, strength=1e30)
        rows = {corner: [dict(original)] for corner in ('FL', 'FR', 'RL', 'RR')}
        report = finish_assembly({'beams': []}, (rows, [], []), steering, dict(step_seconds=dt))
        self.assertEqual(report['front_damper_release']['rows'], 2)
        for corner in ('FL', 'FR'):
            option = rows[corner][0]
            self.assertAlmostEqual(dt**2*option['spring']+2*dt*option['damp'], 2*dt*original['damp'], places=15)
            self.assertAlmostEqual(option['strength']/option['spring'], .8)
            self.assertEqual(option['deform'], original['deform'])
        self.assertEqual(rows['RL'], [original])
        self.assertEqual(rows['RR'], [original])
        rows = {corner: [dict(original)] for corner in ('FL', 'FR', 'RL', 'RR')}
        rows['FR'][0]['damp'] = 0
        with self.assertRaisesRegex(ValueError, 'budget'):
            finish_assembly({'beams': []}, (rows, [], []), steering, dict(step_seconds=dt))
        self.assertEqual(rows['FL'], [original])

    def test_native_inertia_roundoff_with_versioned_precision(self):
        path = self.root/'geometry'/'geometry.json'
        geometry = json.loads(path.read_text())
        native = [.1, .2, .3, .01, .1, .01, 2e-5, 3e-5, 4e-5, 1e-21, -2e-21, 3e-10]
        geometry['Meshes'][0]['NativeUnitDensityProperties'] = native
        path.write_bytes(encoded(geometry))
        inputs = (self.project, self.definition, self.frame, self.reference, 'test')
        legacy = self.profile | {'inputs': input_seals(*inputs)}
        current = self.profile | {'input_precision_version': 2, 'inputs': input_seals(*inputs, precision_version=2)}

        native[9] = -4e-21
        path.write_bytes(encoded(geometry))
        validate_inputs(parse(encoded(current)), *inputs)
        with self.assertRaisesRegex(ValueError, 'Hood'):
            validate_inputs(legacy, *inputs)

        native[9] = 1e-8
        path.write_bytes(encoded(geometry))
        with self.assertRaisesRegex(ValueError, 'Hood'):
            validate_inputs(current, *inputs)

    def test_equivalent_upstream_frame_capacity_is_reusable(self):
        self.frame['beams'] = [['id1:', 'id2:'], ['test__a', 'test__b',
                                {'beamSpring': 60, 'beamDamp': 2., 'beamDeform': 20, 'beamStrength': 40}]]
        floor = {'a|b': {'beamDeform': 50, 'beamStrength': 100}}
        self.profile.update(internal_capacity=floor, inputs=input_seals(
            self.project, self.definition, self.frame, self.reference, 'test', floor))
        options = self.frame['beams'][1][-1]
        options.update(beamDamp=2.+1e-14, beamDeform=50.+1e-10, beamStrength=100.+1e-10)
        validate_inputs(self.profile, self.project, self.definition, self.frame, self.reference, 'test')
        options['beamStrength'] = 101
        with self.assertRaisesRegex(ValueError, 'calibrated frame physics'):
            validate_inputs(self.profile, self.project, self.definition, self.frame, self.reference, 'test')

    def test_support_reduction_protects_connection_and_render_edges(self):
        part = dict(controller=[['fileName'], ['cadSkin', {'regions': [{'nodes': ['a','b','c','d']}]}]],
                    triangles=[['id1','id2','id3'], ['e','f','g', {}]],
                    torsionbars=[['id1','id2','id3','id4'], ['h','i','j','k', {}]],
                    cadConstraintGroups={'suspension': {'beams': [['p','q']]}})
        protected = protected_edges(part, [{'edges': [['z','y']]}])
        self.assertTrue({('a','d'), ('e','g'), ('i','j'), ('p','q'), ('y','z')} <= protected)
        self.assertNotIn(('h','k'), protected)

    def test_frame_facet_order_ignores_cyclic_rotation_and_preserves_winding(self):
        triangles = np.array([[[0,0,0],[1,0,0],[0,1,0]], [[0,0,1],[1,0,1],[0,1,1]]])
        reordered = triangles[::-1, [1,2,0]]
        self.assertTrue(np.array_equal(sorted_facets(triangles,preserve_winding=True),
                                       sorted_facets(reordered,preserve_winding=True)))
        self.assertFalse(np.array_equal(sorted_facets(triangles,preserve_winding=True),
                                        sorted_facets(reordered[:, ::-1],preserve_winding=True)))
