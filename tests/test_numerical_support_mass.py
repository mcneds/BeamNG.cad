import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import numpy as np

spec = importlib.util.spec_from_file_location('numerical_mass',
    Path(__file__).resolve().parents[1]/'tools/audit-numerical-support-mass.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
from vehicle_revisions import physical_snapshot


class NumericalSupportMassTests(unittest.TestCase):
    def test_point_moments_and_parallel_axis(self):
        value = module.moments({'a':[-1,0,0], 'b':[2,0,0]}, {'a':2., 'b':1.})
        self.assertEqual(value['mass_kg'], 3.)
        np.testing.assert_allclose(value['center_m'], [0,0,0])
        np.testing.assert_allclose(value['inertia_com_kg_m2'], np.diag([0,6,6]))
        shifted = module.moments({'a':[3,-2,1], 'b':[6,-2,1]}, {'a':2., 'b':1.})
        np.testing.assert_allclose(shifted['inertia_com_kg_m2'], np.diag([0,6,6]))
        np.testing.assert_allclose(shifted['inertia_origin_kg_m2'],
            np.diag([0,6,6]) + 3*(21*np.eye(3)-np.outer([4,-2,1],[4,-2,1])))

    def test_body_tensor_addition_and_zero_mass_appearance(self):
        body = dict(mass_kg=3., center_m=[1,2,3], inertia_kg_m2=np.diag([2.,3.,4.]).tolist())
        result = module.moments({}, {}, [body])
        np.testing.assert_allclose(result['inertia_com_kg_m2'], body['inertia_kg_m2'])
        empty = dict(mass_kg=0., center_m=[20,10,5], inertia_kg_m2=np.zeros((3,3)).tolist())
        self.assertEqual(result, module.moments({}, {}, [body, empty]))
        empty['inertia_kg_m2'][0][0] = 1.
        with self.assertRaisesRegex(ValueError, 'Massless'):
            module.moments({}, {}, [empty])

    def wheel(self):
        return (['FL','hub','tire','a','b',9999,'arm',1],
            dict(numRays=24,nodeWeight=.2,hubNodeWeight=.15,radius=.3,
                 hubRadius=.16,tireWidth=.18,hubWidth=.14),
            {'a':[-.1,1,2], 'b':[.1,1,2]})

    def test_wheel_tensor_matches_independent_point_ring_sum(self):
        row, options, positions = self.wheel()
        analytic = module.ring_body(row, options, positions)
        points, weights = {}, {}
        for material, radius, width, mass in [('tire',.3,.18,.2), ('hub',.16,.14,.15)]:
            for side in (-1,1):
                for i, angle in enumerate(np.arange(24)*2*np.pi/24):
                    key = f'{material}/{side}/{i}'
                    points[key] = [side*width/2,1+radius*np.cos(angle),2+radius*np.sin(angle)]
                    weights[key] = mass
        direct = module.moments(points, weights)
        self.assertAlmostEqual(direct['mass_kg'], analytic['mass_kg'])
        np.testing.assert_allclose(direct['center_m'], analytic['center_m'], atol=1e-12)
        np.testing.assert_allclose(direct['inertia_com_kg_m2'], analytic['inertia_kg_m2'], atol=1e-12)
        options['numRays'] = 12
        options['nodeWeight'] *= 2
        options['hubNodeWeight'] *= 2
        coarse = module.ring_body(row, options, positions)
        np.testing.assert_allclose(coarse['inertia_kg_m2'], analytic['inertia_kg_m2'])

    def test_wheel_assumptions_fail_closed(self):
        for change in ({'hubOffset':.01}, {'enableHubcaps':True}, {'hasTire':False},
                       {'numRays':2}, {'numRays':24.5}, {'hubNodeWeight':float('nan')}):
            row, options, positions = self.wheel()
            with self.subTest(change=change), self.assertRaises(ValueError):
                module.ring_body(row, options|change, positions)

    def test_two_node_tangent_matches_closed_form_and_preserves_input(self):
        part = dict(beams=[['id1:','id2:'], {'beamSpring':12000.,'beamDamp':3.}, ['a','b']])
        positions = {'a':[0,0,0], 'b':[1,0,0]}
        saved = copy.deepcopy(part)
        value = module.fixed_coefficient_screen(part, positions, {'a':2., 'b':3.})
        expected = (.0005**2*12000+2*.0005*3)*(1/2+1/3)
        self.assertAlmostEqual(value['step_eigenvalue'], expected, places=12)
        self.assertEqual(part, saved)
        lighter = module.fixed_coefficient_screen(part, positions, {'a':1.,'b':1.5})
        self.assertAlmostEqual(lighter['step_eigenvalue'], 2*expected, places=12)
        self.assertEqual(lighter['native_stability'], 'unqualified')

    def test_unsupported_tangents_are_rejected(self):
        for options in ({'beamType':'|LBEAM'}, {'beamPrecompressionTime':1.}, {'dampCutoffHz':100.}, {'beamPrecompression':1.1}):
            part = dict(beams=[['id1:','id2:'], ['a','b',dict(beamSpring=100.,beamDamp=1.)|options]])
            with self.subTest(options=options), self.assertRaises(ValueError):
                module.fixed_coefficient_screen(part, {'a':[0,0,0],'b':[1,0,0]}, {'a':1.,'b':1.})

    def test_negative_or_nonfinite_angular_and_rail_coefficients_are_rejected(self):
        positions={'a':[0,1,0],'b':[0,0,0],'c':[1,0,0],'d':[1,1,0]}
        for key in ('spring','damp'):
            for value in (-1.,float('nan'),float('inf')):
                part={'torsionbars':[['id1:','id2:','id3:','id4:'],['a','b','c','d',{'spring':1.,'damp':1.,key:value}]]}
                with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                    module.fixed_coefficient_screen(part,positions,{n:1. for n in positions})
        for value in (-1.,float('nan'),float('inf')):
            part={'slidenodes':[['id:','railName'],['a','rail',{'spring':value}]]}
            with self.subTest(spring=value),self.assertRaises(ValueError):
                module.fixed_coefficient_screen(part,positions,{n:1. for n in positions})

    def test_subsystem_follows_current_production_driveline_roles(self):
        for role in ('drive_shaft','shaft_carrier','rear_diff','front_diff','engine','fl_halfshaft'):
            self.assertEqual(module.subsystem(role),'powertrain')

    def test_axle_statics_preserve_total_force_and_pitch_moment(self):
        result = module.axle_loads(dict(mass_kg=100.,center_m=[.4,.8,.6]), 0, 2.)
        self.assertAlmostEqual(result['front_fraction'], .6)
        self.assertAlmostEqual(result['front_n']+result['rear_n'], 980.665)
        self.assertAlmostEqual(result['rear_n']*2, 100*9.80665*.8)

    def test_exclusive_category_keeps_shared_causes_from_double_counting(self):
        self.assertEqual(module.category(['FL:axis_in','shaft endpoint','loaded spherical support: joint']), 'wheel_axis')
        self.assertEqual(module.category(['FL:tie_outer','FL:nodeArm']), 'suspension_hardpoint')
        self.assertEqual(module.category(['shaft endpoint','loaded spherical support: joint']), 'shaft_endpoint')
        self.assertEqual(module.category(['loaded spherical support: joint']), 'spherical_parent_support')

    def test_archive_must_match_manifest_mass_and_position(self):
        manifest = dict(vehicle_directory='vehicles/test',main_jbeam='main.jbeam',main_part='test',
                        nodes={'a':dict(position=[0,0,0],mass_kg=2.)})
        part = {'test':{'nodes':[['id','posX','posY','posZ'],['a',0,0,0,{'nodeWeight':2.}]]}}
        manifest['physics_sha256']=physical_snapshot({'vehicles/test/main.jbeam':json.dumps(part).encode()},manifest)['sha256']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'vehicle.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('vehicles/test/main.jbeam', json.dumps(part))
            module.load_part(manifest, path)
            for field, value in (('mass_kg',2.1), ('position',[.01,0,0])):
                altered = copy.deepcopy(manifest)
                altered['nodes']['a'][field] = value
                with self.subTest(field=field), self.assertRaises(ValueError):
                    module.load_part(altered, path)

    def test_report_does_not_overwrite_prior_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'existing'
            path.mkdir()
            with self.assertRaises(FileExistsError):
                module.write_report({}, path)

    def test_complete_audit_uses_wheel_roles_with_arbitrary_component_ids(self):
        nodes, allocations, roles, wheels = {}, {'chassis-object':{}}, {'chassis-object':'frame'}, {}
        part = dict(nodes=[['id','posX','posY','posZ']],beams=[['id1:','id2:']],
            pressureWheels=[['name','hubGroup','group','node1:','node2:','nodeS','nodeArm:','wheelDir']])
        options = dict(numRays=12,nodeWeight=.2,hubNodeWeight=.15,radius=.3,hubRadius=.16,tireWidth=.18,hubWidth=.14)
        for i,(corner,x,y) in enumerate([('FL',1,0),('FR',-1,0),('RL',1,2),('RR',-1,2)]):
            owner=f'cad-object-{i:03d}'
            allocations[owner]={};roles[owner]=corner.lower()+'_wheel'
            a,b=corner+'a',corner+'b'
            for name,xx in ((a,x-.1),(b,x+.1)):
                nodes[name]=dict(position=[xx,y,.3],mass_kg=2.)
                allocations['chassis-object'][name]=2.
                part['nodes'].append([name,xx,y,.3,{'nodeWeight':2.}])
            part['pressureWheels'].append([corner,'hub','tire',a,b,9999,a,1,dict(options)])
            wheels[corner]=dict(wheel_mass_kg=8.4,cad_wheel_mass_kg=8.4,
                mass_allocation=dict(support_mass_source='separate_reported_ballast',added_per_axle_node_kg=0.))
        ledger=dict(policy='reported_ballast',target_kg=2.,added_mass_kg=0.,added_by_component_kg={},nodes={})
        manifest=dict(vehicle_directory='vehicles/test',main_jbeam='main.jbeam',main_part='test',
            nodes=nodes,mass_allocations=allocations,component_roles=roles,wheels=wheels,numerical_mass=ledger,
            cad_dry_mass_kg=49.6,expected_dry_mass_kg=49.6,connection_budget={'final_step_eigenvalue':0.})
        manifest['physics_sha256']=physical_snapshot({'vehicles/test/main.jbeam':json.dumps({'test':part}).encode()},manifest)['sha256']
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder)
            source=folder/'manifest.json';source.write_text(json.dumps(manifest))
            archive=folder/'vehicle.zip'
            with zipfile.ZipFile(archive,'w') as stream:
                stream.writestr('vehicles/test/main.jbeam',json.dumps({'test':part}))
            result=module.audit(source,archive,floors=[2.])
            entries={r['owner']:r for r in result['components']}
            for i in range(4):
                entry=entries[f'cad-object-{i:03d}']
                self.assertAlmostEqual(entry['ring_mass_kg'],8.4)
                self.assertAlmostEqual(entry['source_discrete_moments']['mass_kg'],8.4)
                self.assertGreater(entry['source_discrete_moments']['inertia_com_kg_m2'][0][0],0)
            self.assertAlmostEqual(sum(r['source_discrete_moments']['mass_kg'] for r in entries.values()),49.6)
            # Ring geometry leaves explicit masses/tangents unchanged, but is
            # still part of the production physics seal.
            part['pressureWheels'][1][-1]['radius'] += .01
            with zipfile.ZipFile(archive,'w') as stream:
                stream.writestr('vehicles/test/main.jbeam',json.dumps({'test':part}))
            with self.assertRaisesRegex(ValueError,'physics seal'):
                module.audit(source,archive,floors=[2.])


if __name__ == '__main__':
    unittest.main()
