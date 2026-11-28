import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
from vehicle_templates import cad_wheel_support_mass,wheel_options,wheel_axis_points,cad_tire_budget
from wheel_body_roles import assignments,pressure_wheel


class CadWheelMassTests(unittest.TestCase):
    def test_reviewed_roles_require_unique_owned_bodies_and_positive_native_mass(self):
        roles=[dict(BodyId='rubber',Role='tire'),dict(BodyId='alloy',Role='rim')]
        component=dict(Name='Front left wheel',BodyIds=['rubber','alloy'],WheelBodyRoles=roles)
        self.assertIsNone(assignments(dict(BodyIds=['rubber','alloy'])))
        self.assertEqual(assignments(component),dict(rubber='tire',alloy='rim'))
        for change,match in ((dict(BodyIds=['rubber','new']), 'ownership changed'),
                             (dict(WheelBodyRoles=[*roles,roles[0]]), 'one valid rotation role'),
                             (dict(WheelBodyRoles=[roles[0],dict(BodyId='alloy',Role='stationary')]), 'one valid rotation role'),
                             (dict(MassPolicy='custom'), 'CAD material mass')):
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,match):
                assignments(dict(component,**change))
        meshes=[(dict(Id=body,mass_contribution=dict(mass_kg=mass)),None) for body,mass in zip(component['BodyIds'],[5.,0.])]
        with self.assertRaisesRegex(ValueError,'positive CAD mass'):
            pressure_wheel(wheel_options(5,True,{},100),component,assignments(component),meshes,
                           (5.,np.zeros(3),np.eye(3)),np.zeros(3),[1.,0.,0.])

    def test_explicit_ignored_wheel_surface_retains_appearance_with_no_mass(self):
        component = dict(Name='Front left wheel', BodyIds=['rubber','alloy','skin'], SurfaceMassMode='ignore',
                         WheelBodyRoles=[dict(BodyId='rubber',Role='tire'),dict(BodyId='alloy',Role='rim'),
                                         dict(BodyId='skin',Role='rotor')])
        roles = assignments(component)
        skin = dict(Id='skin', BodyKind='surface',
                    mass_contribution=dict(kind='surface',mode='ignore',mass_kg=0.))
        physical = [(dict(Id='rubber',mass_contribution=dict(mass_kg=5.)),None),
                    (dict(Id='alloy',mass_contribution=dict(mass_kg=3.)),None)]
        moments = (8.,np.zeros(3),np.eye(3))
        options = wheel_options(8,True,{},100)
        result,report = pressure_wheel(options,component,roles,[*physical,(skin,None)],moments,np.zeros(3),[1.,0.,0.])
        self.assertEqual(report['bodies']['skin'],dict(role='rotor',mass_kg=0.,appearance_only=True))
        self.assertEqual(report['generated_mass_kg'],8.)
        self.assertEqual(result['nodeWeight']*2*result['numRays'],5.)
        self.assertEqual(result['hubNodeWeight']*2*result['numRays'],3.)
        for owner,geometry in ((dict(component,SurfaceMassMode='thickness'),skin),
                               (component,dict(skin,BodyKind='solid'))):
            with self.assertRaisesRegex(ValueError,'positive CAD mass'):
                pressure_wheel(options,owner,roles,[*physical,(geometry,None)],moments,np.zeros(3),[1.,0.,0.])
        with self.assertRaisesRegex(ValueError,'positive CAD mass to the tire'):
            pressure_wheel(options,component,dict(roles,rubber='rim',skin='tire'),[*physical,(skin,None)],
                           moments,np.zeros(3),[1.,0.,0.])

    def test_small_ring_budget_preserves_mass_dimensions_and_pressure(self):
        source=wheel_options(5,False,{},180)
        source.update(hubNodeWeight=.009,nodeWeight=.125)
        result,report=cad_tire_budget(source)
        for key in ('hubNodeWeight','nodeWeight','hubWidth','tireWidth','radius','hubRadius','pressurePSI','brakeTorque'):
            self.assertEqual(source[key],result[key])
        self.assertEqual(source['wheelReinfBeamDamp'],140)
        self.assertLess(result['wheelReinfBeamDamp'],1)
        self.assertGreater(result['wheelSideBeamSpring'],0)
        self.assertLess(report['hub_scale'],1)

    def test_reconstruct_mass_and_tensor_with_loaded_axles(self):
        axis=np.array([1.,2.,3.]);axis/=np.linalg.norm(axis)
        spin=.348;lateral=.0302;mass=9.06
        inertia=(spin/2+lateral)*np.eye(3)+(spin/2-lateral)*np.outer(axis,axis)
        options=wheel_options(mass,True,dict(rim_radius_m=.127,tire_radius_m=.286,tire_width_m=.183),180)
        result,added,report=cad_wheel_support_mass(options,[.01,.06],.045,(mass,np.zeros(3),inertia),axis)
        count=2*result['numRays'];hub=count*result['hubNodeWeight'];tread=count*result['nodeWeight']
        self.assertAlmostEqual(hub+tread+2*added,mass)
        self.assertAlmostEqual(hub*result['hubRadius']**2+tread*result['radius']**2,spin)
        self.assertAlmostEqual(hub*(result['hubWidth']/2)**2+tread*(result['tireWidth']/2)**2+2*added*.045**2,lateral)
        self.assertGreaterEqual(.01+added,2)
        self.assertLess(report['inertia_axisymmetry_relative_error'],1e-12)

    def test_infeasible_mass_rejected(self):
        with self.assertRaisesRegex(ValueError,'cannot supply'):
            cad_wheel_support_mass(wheel_options(5,True,{},150),[.01,.01],.045,
                (5,np.zeros(3),np.diag([.3,.17,.17])),[1,0,0])

    def test_offset_datum_keeps_native_axis(self):
        points=dict(hub=np.array([.6,.1,0]),hub_axis=np.array([.62,.1,0]))
        a,b=wheel_axis_points(points,np.array([.686,.101,0]),.045)
        np.testing.assert_allclose((a+b)/2,[.686,.1,0])
        self.assertAlmostEqual(np.linalg.norm(b-a),.09)

if __name__=='__main__':unittest.main()
