import sys
import unittest
from pathlib import Path

import numpy as np
from scipy.sparse import csc_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools' / 'mochi_campaign'))
from passive_frame_coordinates import condense_unloaded


class PassiveFrameLoadTests(unittest.TestCase):
    def test_preserves_cross_work_for_loaded_passive_coordinates(self):
        coupling = np.array([[.3, -.2, .1], [.2, .4, -.5], [0., .1, .2]])
        K = np.block([[3. * np.eye(3), coupling.T], [coupling, 2. * np.eye(3)]])
        force = np.array([[0., .7], [.2, 0.], [.5, -.3], [.3, -.1], [.4, .6], [0., 0.]])
        reduced, receipt, lift = condense_unloaded(csc_matrix(K), ['rail', 'fastener'],
                                                   np.array([True, False]), return_lift=True, load_cases=force)
        effective = lift.T @ force
        offset = np.array(receipt['passive_load_work_offset'])
        self.assertGreater(np.linalg.norm(offset), 0.)
        work = effective.T @ np.linalg.solve(reduced.toarray(), effective) + offset
        np.testing.assert_allclose(work, force.T @ np.linalg.solve(K, force), atol=1.e-12)

    def test_rejects_a_load_on_an_uncoupled_null_direction(self):
        K = csc_matrix(np.diag([3., 3., 3., 2., 2., 0.]))
        force = np.zeros((6, 1))
        force[-1, 0] = 1.
        with self.assertRaisesRegex(ValueError, 'drives a discarded passive mode'):
            condense_unloaded(K, ['rail', 'fastener'], np.array([True, False]),
                              return_lift=True, load_cases=force)


if __name__ == '__main__':
    unittest.main()
