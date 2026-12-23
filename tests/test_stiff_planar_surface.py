import unittest

import numpy as np

from test_components import module
from stiff_panel_planar import surface


def fixture(squares):
    triangles = []
    for x, y in squares:
        corners = np.array([[x, y, 0.], [x + 1, y, 0.], [x + 1, y + 1, 0.], [x, y + 1, 0.]])
        triangles.extend(corners[[[0, 1, 2], [0, 2, 3]]])
    return np.asarray(triangles)


class StiffPlanarSurfaceTests(unittest.TestCase):
    def build(self, triangles, anchors=(), tolerance=.001):
        moments = module.sheet_moments(triangles, .002, 1570)[:3]
        return surface(triangles, anchors, moments, tolerance)

    def test_source_mass_and_attachment_at_boundary(self):
        triangles = fixture([(0, 0)])
        bolt = np.array([.5, 1., 0.])
        points, faces, mounts, masses, fit, review = self.build(triangles, [dict(Position=bolt)])
        self.assertEqual(len(mounts), 1)
        np.testing.assert_array_equal(points[mounts[0]], bolt)
        self.assertIn(mounts[0], faces)
        self.assertAlmostEqual(sum(masses), 3.14, places=10)
        self.assertLess(fit['center_error_m'], 1e-10)
        self.assertLess(fit['inertia_relative_error'], .00001)
        self.assertGreater(min(masses), 0)
        self.assertEqual(review['boundary_loops'], 1)
        self.assertEqual(review['max_outline_error_m'], 0.)

    def test_preview_without_bolts_and_reject_a_fold(self):
        triangles = fixture([(0, 0)])
        p, f, mounts, mass, fit, report = self.build(triangles)
        self.assertEqual(mounts, [])
        self.assertTrue(np.all(mass > 0))
        triangles[-1, 2, 2] = .02
        with self.assertRaisesRegex(ValueError, 'formed'):
            self.build(triangles)

    def test_no_collider_over_opening_or_gap_between_islands(self):
        triangles = fixture([(x, y) for x in range(3) for y in range(3) if (x, y) != (1, 1)] + [(5, 0)])
        points, faces, _, _, fit, review = self.build(triangles)
        self.assertEqual(review['boundary_loops'], 3)
        self.assertLess(fit['inertia_relative_error'], .01)
        src = triangles[:, :, :2]
        actual = points[faces][:, :, :2]
        self.assertTrue(all(module.covered_triangle(f, src) for f in actual))
        self.assertTrue(all(module.covered_triangle(f, actual) for f in src))

    def test_mount_in_hole_and_duplicate_mounts_are_rejected(self):
        triangles = fixture([(x, y) for x in range(3) for y in range(3) if (x, y) != (1, 1)])
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.build(triangles, [[1.5, 1.5, 0.]])
        with self.assertRaisesRegex(ValueError, 'same'):
            self.build(triangles, [[.2, .3, 0.]] * 2)

    def test_disjoint_cad_patches_keep_their_contact_orientation(self):
        a, b = fixture([(0, 0)]), fixture([(1, 1)])
        triangles = np.concatenate([a, b[:, ::-1]])
        points, faces, _, _, _, review = self.build(triangles)
        self.assertEqual(review['boundary_loops'], 2)
        xyz = points[faces]
        normals = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])[:, 2]
        first = xyz.mean(axis=1)[:, 0] < 1.
        self.assertTrue(np.all(normals[first] > 0))
        self.assertTrue(np.all(normals[~first] < 0))

    def test_thin_arc_reduction_respects_original_vertices_and_full_area(self):
        for edge in (.9995, 1.0005):
            with self.subTest(edge=edge):
                polygon = np.array([[0.,0.,0.],[1.,0.,0.],[edge,.45,0.],[1.,1.,0.],[0.,1.,0.]])
                triangles = polygon[[[0,1,2],[0,2,3],[0,3,4]]]
                points, faces, _, _, _, review = self.build(triangles)
                self.assertAlmostEqual(review['max_outline_error_m'], .0005)
                self.assertLessEqual(review['max_outline_error_m'], review['max_outline_tolerance_m'])
                q = points[faces]
                area = np.linalg.norm(np.cross(q[:,1] - q[:,0], q[:,2] - q[:,0]), axis=1).sum()/2
                self.assertAlmostEqual(area, 1.)


if __name__ == '__main__':
    unittest.main()
