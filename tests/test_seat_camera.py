from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'beamng.cad/FramePipeline'))
import seat_camera


class SeatCameraTests(unittest.TestCase):
    def setUp(self):
        self.part = {'refNodes': [['back:', 'up:', 'ref:'], ['b', 'u', 'r']]}
        self.nodes = {'r': {'position': [1, 2, 3]}, 'b': {'position': [1, 3, 4]},
                      'u': {'position': [1, 1, 4]}}

    def test_tuning_height_is_vertical_in_vehicle_coordinates(self):
        bodies = [({}, [[[-1, 3, 1], [1, 5, 1], [1, 4, 1]]]),
                  ({}, [[[2, 4, 2], [3, 5, 3], [3, 5, 2]]])]
        center = seat_camera.bounds_center(bodies)
        np.testing.assert_allclose(center, [1, 4, 2])
        seat_camera.attach(self.part, self.nodes, center, 0.725)
        variables, camera = self.part['variables'], self.part['camerasInternal']
        self.assertEqual(variables[1][variables[0].index('default')], 0.725)
        self.assertEqual(camera[1][:5], ['Seat', 'r', 'r', 'b', 'u'])
        # Reconstruct the view as BeamNG's onboard mode does, using a tilted frame.
        basis = np.array([[0, -1, -1], [1, 0, 0], [0, -1, 1]], dtype=float)
        basis /= np.linalg.norm(basis, axis=1)[:, None]
        for height in (0, .725, 1.2, 3):
            local = []
            for value in camera[1][-1]['offset'].values():
                if isinstance(value, str):
                    base, factor = value.removeprefix('$=').split(' + $cadSeatHeight * ')
                    value = float(base) + height * float(factor)
                local.append(value)
            np.testing.assert_allclose(self.nodes['r']['position'] + local @ basis, center + [0, 0, height])

    def test_rejects_invalid_height_and_reference_frame(self):
        for value in (None, False, -1, 3.01, float('nan')):
            with self.assertRaisesRegex(ValueError, 'height'):
                seat_camera.attach(self.part, self.nodes, np.zeros(3), value)
        self.nodes['u'] = self.nodes['b']
        with self.assertRaisesRegex(ValueError, 'non-collinear'):
            seat_camera.attach(self.part, self.nodes, np.zeros(3), .65)
