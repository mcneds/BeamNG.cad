import copy
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
from wheel_visuals import render, render_component


class WheelVisualTests(unittest.TestCase):
    def fixture(self):
        # An oblique axle and translated geometry prevent a hidden world-X assumption.
        axis=np.array([1.,2.,3.]);axis/=np.linalg.norm(axis)
        u=np.cross(axis,[0.,0.,1.]);u/=np.linalg.norm(u);v=np.cross(axis,u)
        center=np.array([3.,-2.,1.])
        part=dict(nodes=[['id','posX','posY','posZ'],['a',*(center-.1*axis)],['b',*(center+.1*axis)]],
                  pressureWheels=[['name','hubGroup','group','node1:','node2:'],
                                  ['RL','rim_RL','tire_RL','a','b',dict(radius=.3,hubRadius=.13)]])
        def body(name,low,high):
            return dict(Id=name),np.array([[center+low*u,center+high*u,center+high*v]])
        return part,body

    def test_metal_follows_rim_and_rubber_follows_tire_without_physics_changes(self):
        part,body=self.fixture();before=copy.deepcopy(part)
        meshes=[body('hub',.01,.09),body('rim',.07,.15),body('tire',.14,.3)]
        rows,report=render(part,'RL',meshes,['h','r','t'])
        self.assertEqual([r[1] for r in rows],[['rim_RL'],['rim_RL'],['tire_RL']])
        self.assertEqual(part,before)
        self.assertAlmostEqual(report['bodies']['tire']['radial_range_m'][1],.3)

    def test_mixed_or_ambiguous_body_requires_explicit_role(self):
        part,body=self.fixture()
        for mesh in (body('mixed',.01,.3),body('unclear',.15,.2)):
            with self.assertRaisesRegex(ValueError,'Ambiguous'):render(part,'RL',[mesh],['x'])
            rows,_=render(part,'RL',[mesh],['x'],{mesh[0]['Id']:'rim'})
            self.assertEqual(rows[0][1],['rim_RL'])

    def test_reviewed_rotor_uses_rim_nodes_even_with_ambiguous_radius(self):
        part,body=self.fixture()
        meshes=[body('rotor',.02,.23),body('rubber',.14,.3)]
        rows,report=render(part,'RL',meshes,['rotor','rubber'],assigned={'rotor':'rotor','rubber':'tire'})
        self.assertEqual([row[1] for row in rows],[['rim_RL'],['tire_RL']])
        self.assertEqual(report['bodies']['rotor']['role'],'rotor')

    def test_stale_or_invalid_overrides_rejected(self):
        part,body=self.fixture()
        for override in ({'missing':'rim'},{'hub':'rigid'}):
            with self.assertRaises(ValueError):render(part,'RL',[body('hub',.01,.09)],['h'],override)

    def test_only_selected_tire_mesh_aligns_to_the_oblique_axle(self):
        part, body = self.fixture()
        axle = np.array([1., 2., 3.]); axle /= np.linalg.norm(axle)
        origin = np.array([3., -2., 1.])
        spin = axle + np.array([.12, 0., 0.]); spin /= np.linalg.norm(spin)
        u = np.cross(spin, [0., 0., 1.]); u /= np.linalg.norm(u)
        v = np.cross(spin, u)
        center = origin + .03 * axle + .004 * u
        vertices = center + .27 * np.array([u, v, -u, -v])
        triangles = vertices[[0, 1, 2, 2, 3, 0]].reshape(2, 3, 3)
        sw = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
        inertia = sw.T @ (np.eye(3) + .75 * np.outer(spin, spin)) @ sw
        record = dict(Id='t', Body='rubber', BodyKind='solid', NativeAxesAssembly=np.eye(3),
                      NativeCenterAssembly=sw.T @ center, NativeUnitDensityProperties=[
                          *(sw.T @ center), 1, 1, 1, *inertia.diagonal(), -inertia[0, 1], -inertia[0, 2], -inertia[1, 2]])
        meshes = [body('r', .04, .12), (record, triangles)]
        roles = {'r': 'rim', 't': 'tire'}
        comp = {'Name': 'RL', 'WheelBodyRoles': [{'BodyId': 't', 'Role': 'tire'}]}
        with self.assertWarnsRegex(UserWarning, 'rubber.*off the wheel axle'):
            original, _, report = render_component(part, 'RL', meshes, ['r', 't'], comp, None, roles)
        self.assertIs(original[1][1], triangles)
        self.assertFalse(report['bodies']['t']['native_tire_alignment']['applied'])
        comp['WheelBodyRoles'][0]['AlignTireMeshToAxle'] = True
        corrected, _, report = render_component(part, 'RL', meshes, ['r', 't'], comp, None, roles)
        result = corrected[1][1]
        self.assertIs(corrected[0], meshes[0])
        self.assertTrue(report['bodies']['t']['native_tire_alignment']['applied'])
        np.testing.assert_allclose((result - origin) @ axle, (center - origin) @ axle, atol=1e-12)
        np.testing.assert_allclose((result[0,0] + result[0,2]) / 2, origin + ((center-origin) @ axle)*axle, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(result[:,1]-result[:,0], axis=1),
                                   np.linalg.norm(triangles[:,1]-triangles[:,0], axis=1))
        self.assertFalse(np.shares_memory(result, triangles))
        comp['AppearanceTransform'] = (np.eye(4) + np.diag([.1, 0, 0, 0])).ravel().tolist()
        with self.assertRaisesRegex(ValueError, 'reviewed wheel CAD geometry'):
            render_component(part, 'RL', meshes, ['r', 't'], comp, None, roles)
        del comp['AppearanceTransform']
        record['NativeUnitDensityProperties'][6:] = [1, 1, 1, 0, 0, 0]
        with self.assertRaisesRegex(ValueError, 'rubber.*distinct'):
            render_component(part, 'RL', meshes, ['r', 't'], comp, None, roles)


if __name__=='__main__':unittest.main()
