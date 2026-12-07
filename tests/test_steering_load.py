import importlib.util
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('load_analysis', ROOT/'tools/analyze-steering-load.py')
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)
sys.path.insert(0, str(ROOT/'beamng.cad/FramePipeline'))
from synthetic_vehicle import recipe


class SteeringLoadTests(unittest.TestCase):
    def test_sweep_pairs_and_force_point_match_the_fixture_geometry(self):
        spec = importlib.util.spec_from_file_location('load_probe', ROOT/'tools/probe-steering-load.py')
        probe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(probe)
        supports = ['FL', 'FR', 'RL', 'RR']
        positions = [(1,0,0),(-1,0,0),(1,2,0),(-1,2,0)]
        nodes = {k:{'position':xyz} for k,xyz in zip(supports, positions)}
        wheels, hardpoints = {}, {}
        for name, xyz in zip(supports, positions):
            a, b = name+'_a', name+'_b'
            nodes[a] = {'position':xyz}
            nodes[b] = {'position':(xyz[0]+.2,xyz[1],xyz[2])}
            wheels[name] = {'nodes':{'axis_in':a,'axis_out':b}}
            hardpoints[name] = {'hub':[xyz[0]+.05,xyz[1],xyz[2]]}
        manifest = dict(chassis_nodes=supports, nodes=nodes, wheels=wheels, expected_dry_mass_kg=200.,
                        steering_contract={'kind':'translating_rack'}, template_definition={
                            'templates':{'front_suspension':'double_wishbone'},'hardpoints':hardpoints})
        settings = probe.settings(manifest, 'FR', 1, supports, False, False)
        self.assertAlmostEqual(settings['fractions']['FR'], .25)
        self.assertTrue(all(f*t == 0 for f,t in settings['levels']))
        reversed_settings = probe.settings(manifest, 'FR', 1, supports, True, False)
        np.testing.assert_array_equal(reversed_settings['levels'], -np.asarray(settings['levels']))
        combined = probe.settings(manifest, 'FR', 1, supports, False, False, combined=True)
        self.assertEqual({(f,t) for f,t in combined['levels'] if abs(f)==500},
                         {(-500,-40),(-500,40),(500,-40),(500,40)})
        self.assertTrue(all(f==t==0 for f,t in probe.settings(manifest,'FR',1,supports,False,True)['levels']))
        with self.assertRaises(ValueError):
            probe.settings(manifest, 'FR', 1, [supports[i] for i in (1,0,2,3)], False, False)

    def test_kingpin_equilibrium_and_cambered_axle_couple(self):
        pose = dict(lower_ball=[0.,0.,0.], upper_ball=[0.,0.,.3], tie_outer=[.1,0.,0.],
                    tie_inner=[.1,.5,0.], hub=[0.,.2,0.])
        self.assertAlmostEqual(analysis.tension_gain(pose,[100.,0.,0.],[0.,0.,10.]),100.)
        axis = np.array([.8,.4,.1])
        moment = analysis.yaw_couple(axis)
        self.assertAlmostEqual(moment @ axis,0.)
        self.assertAlmostEqual(moment[2],1.)

    def test_measured_tie_extension_matches_template_actuator_length_change(self):
        model = recipe('primary')
        predictor = analysis.Predictor(dict(template_definition=model))
        for corner in ('FL','FR'):
            mech = predictor.mechanisms[corner]
            self.assertFalse(mech.translating_rack)
            anchors = np.array([mech.p[k] for k in analysis.pickups.INBOARD])
            for extension in (-.001,.001):
                _, pose = mech.solve(.015, extension)
                target = (pose['hub_axis']-pose['hub'])*np.sign(mech.p['hub_axis'][0]-mech.p['hub'][0])
                _, angles = analysis.pickups.solve(mech.p, anchors, .015, np.zeros(6), tie_extension_m=extension)
                np.testing.assert_allclose(angles,analysis.angles(target),atol=1e-5)

    def test_virtual_work_matches_finite_perturbation_on_both_front_corners(self):
        model = recipe('primary')
        predictor = analysis.Predictor(dict(template_definition=model))
        for mech in (predictor.mechanisms['FL'], predictor.mechanisms['FR']):
            step = 1e-5
            zero, base = mech.solve(.015, 0.)
            _, minus = mech.solve(.015, -step, zero.copy())
            _, plus = mech.solve(.015, step, zero.copy())
            result = analysis.fixed_height_template(base, 1e6)
            lateral = (plus['hub'][0]-minus['hub'][0]) / (2*step)
            self.assertAlmostEqual(result['tension_n_per_lateral_n'], lateral, places=5)
            axis = base['hub_axis']-base['hub']
            azimuth = lambda p: analysis.angles((p['hub_axis']-p['hub'])*np.sign(axis[0]))[1]
            self.assertAlmostEqual(result['toe_deg_per_tie_m'], (azimuth(plus)-azimuth(minus))/(2*step), places=3)
            markers = ['lower_ball','upper_ball','tie_outer']
            rot,_ = analysis.rigid_fit([minus[k] for k in markers], [plus[k] for k in markers])
            omega = analysis.pickups.Rotation.from_matrix(rot.T).as_rotvec()/(2*step)
            self.assertAlmostEqual(result['tension_n_per_yaw_nm'], analysis.yaw_couple(axis) @ omega, places=5)
