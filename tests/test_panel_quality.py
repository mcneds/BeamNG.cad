import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
import numpy as np

from test_components import box_geometry,module
from components import covered_triangle
from panel_quality import improve


class PanelQualityTests(unittest.TestCase):
    def test_thin_generated_star_is_retriangulated_without_touching_outline(self):
        points=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.],[.5,.01]])
        faces=np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4]])
        replacement,triangles,report=improve(points,faces,set(range(4)),covered_triangle)
        np.testing.assert_array_equal(replacement,points[:4])
        self.assertEqual(report['removed_interior_samples'],1)
        self.assertEqual(report['retained_boundary_edges'],4)
        self.assertGreater(report['final_min_angle_degrees'],45.-1e-12)
        self.assertTrue(all(covered_triangle(t,replacement[triangles]) for t in points[faces]))

    def test_reused_anchor_is_immutable(self):
        points=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.],[.5,.01]])
        faces=np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4]])
        result,triangles,report=improve(points,faces,{4},covered_triangle)
        np.testing.assert_array_equal(result,points)
        np.testing.assert_array_equal(triangles,faces)
        self.assertFalse(report)

    def test_hole_perimeter_and_other_tris_are_preserved(self):
        points=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.],[.4,.4],[.6,.4],[.6,.6],[.4,.6],[.5,.01]])
        faces=np.array([[0,1,8],[1,5,8],[5,0,8],[0,5,4],[1,2,6],[1,6,5],[2,3,7],[2,7,6],[3,0,4],[3,4,7]])
        q,triangles,report=improve(points,faces,set(),covered_triangle)
        self.assertEqual(report['removed_interior_samples'],1)
        self.assertEqual(report['retained_boundary_edges'],8)
        self.assertTrue(all(covered_triangle(t,q[triangles]) for t in points[faces]))
        self.assertTrue(all(covered_triangle(t,points[faces]) for t in q[triangles]))
        self.assertFalse(covered_triangle(points[[4,5,6]],q[triangles]))

    def test_good_grid_is_unmodified(self):
        points=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.],[.5,.5]])
        faces=np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4]])
        q,triangles,report=improve(points,faces,set(),covered_triangle)
        self.assertFalse(report)
        np.testing.assert_array_equal(q,points)
        np.testing.assert_array_equal(triangles,faces)



class PanelGridFallbackTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='panel-grid-')
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        geometry=self.root/'sheet'
        box_geometry(geometry,(1.,.8,.003),mass=3.)
        self.component=dict(Id='sheet',Name='Sheet',Template='panel',GeometryDirectory=str(geometry))
        self.baseline,_=module.generate_component(self.component,[],self.root/'original')

    def _grids(self, *args):
        points,faces,_=next(self.original_grids(*args))
        yield points,faces,{'removed_interior_samples':1}
        yield points,faces,None

    def test_rejected_mass_fit_retries_and_validates_original_grid(self):
        self.original_grids=module._panel_surfaces
        fit=module.component_masses
        attempts=0
        def accept_original(*args):
            nonlocal attempts
            attempts+=1
            masses,report=fit(*args)
            return masses,report|{'accepted':attempts>1}
        with patch.object(module,'_panel_surfaces',self._grids),                 patch.object(module,'component_masses',side_effect=accept_original):
            part,report=module.generate_component(self.component,[],self.root/'result')
        self.assertEqual(attempts,2)
        self.assertEqual(part,self.baseline)
        self.assertTrue(report['mass']['accepted'])
        self.assertIn('mass/COM/inertia',report['settings']['mesh_quality']['fallback_reason'])

    def test_rejected_axial_rank_retries_without_changing_original_graph(self):
        original_grids=module._panel_surfaces
        def add_duplicate(*args):
            points,faces,_=next(original_grids(*args))
            yield np.vstack((points,points[0])),faces,{'removed_interior_samples':1}
            yield points,faces,None
        with patch.object(module,'_panel_surfaces',add_duplicate):
            part,report=module.generate_component(self.component,[],self.root/'result')
        self.assertEqual(part,self.baseline)
        self.assertEqual(report['rank'],3*report['nodes']-6)
        self.assertIn('unsupported internal mechanism',report['settings']['mesh_quality']['fallback_reason'])

    def test_repair_geometry_error_builds_original_once(self):
        # A user-specified spacing selects the original locator layout. Use it
        # as an independent reference for the final unrepaired fallback.
        meshes,moments,_=module.read_geometry(self.component)
        spacing=module.suggest(meshes[0][1],moments[0])['spacing_m']
        original,_=module.generate_component(self.component|{'Spacing':spacing},[],self.root/'original-spacing')
        with patch('panel_quality.improve',side_effect=ValueError('invalid repaired cavity')),                 patch.object(module,'component_masses',wraps=module.component_masses) as fit:
            part,report=module.generate_component(self.component,[],self.root/'result')
        self.assertEqual(fit.call_count,1)
        self.assertEqual(part,original)
        self.assertEqual(report['settings']['mesh_quality'],dict(
            original_grid_retained=True,fallback_reason='invalid repaired cavity'))

    def test_accepted_repair_only_runs_one_mechanical_fit(self):
        self.original_grids=module._panel_surfaces
        with patch.object(module,'_panel_surfaces',self._grids),                 patch.object(module,'component_masses',wraps=module.component_masses) as fit:
            _,report=module.generate_component(self.component,[],self.root/'result')
        self.assertEqual(fit.call_count,1)
        self.assertEqual(report['settings']['mesh_quality'],{'removed_interior_samples':1})

    def test_invalid_original_is_never_packaged_as_fallback(self):
        self.original_grids=module._panel_surfaces
        with patch.object(module,'_panel_surfaces',self._grids),                 patch.object(module,'component_masses',return_value=(None,{'accepted':False})):
            with self.assertRaisesRegex(ValueError,'mass/COM/inertia'):
                module.generate_component(self.component,[],self.root/'rejected')
        self.assertFalse((self.root/'rejected/component.jbeam').exists())


if __name__=='__main__':
    unittest.main()
