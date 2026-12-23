import importlib.util
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'beamng.cad/FramePipeline'))
from synthetic_vehicle import recipe
spec = importlib.util.spec_from_file_location('pickups', ROOT / 'tools/diagnose-wishbone-pickups.py')
pickups = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pickups)
from frame_harness.vehicle_motion import Predictor, angle_error, angles


class PickupSubstitutionTests(unittest.TestCase):
    def test_independent_distance_solution_agrees_on_both_sides_with_travel_and_rack_input(self):
        definition = recipe('primary')
        definition['steering'] = dict(kind='translating_rack', axis=[1., 0., 0.], half_travel_m=.02)
        predictor = Predictor(dict(template_definition=definition))
        for corner in ('FL', 'FR'):
            p = predictor.mechanisms[corner].p
            for travel, rack in ((.025, .01), (-.015, -.008)):
                anchors = np.array([p[k] for k in pickups.INBOARD])
                anchors[-1, 0] += rack
                pose = predictor.solve(corner, travel, rack)
                axis = (pose['hub_axis'] - pose['hub']) * np.sign(p['hub_axis'][0] - p['hub'][0])
                _, result = pickups.solve(p, anchors, travel, np.zeros(6))
                np.testing.assert_allclose(angle_error(result, angles(axis)), 0., atol=1e-5)
                # Translating the entire suspension with its measured hub preserves orientation.
                shift = np.array([.003, -.005, .007])
                _, moved = pickups.solve(p, anchors + shift, travel + shift[2], np.zeros(6))
                np.testing.assert_allclose(moved, result, atol=1e-5)
