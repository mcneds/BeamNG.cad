import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dependencies/cad-calibration/Test Harness"))
from frame_harness import member_stiffness as member, torsion
from frame_harness.models import TestScenario
from frame_harness.reference import build_frame, cut_member_span, solve_frame


class MemberStiffnessTests(unittest.TestCase):
    def test_angular_rows_match_native_angle_gradient(self):
        points = np.vstack((.02 * member.STATION_OFFSETS, [1, .3, .1] + .018 * member.STATION_OFFSETS))
        gradients, edges, bars = member._gradients(points)
        for i in range(0, len(bars), 31):
            nodes = bars[i]
            predicted = gradients[len(edges) + i].reshape(-1, 3)[nodes]
            np.testing.assert_allclose(predicted, torsion.gradient(points[nodes]), atol=1e-5, rtol=1e-5)

    def test_cuts_release_local_span_and_preserve_intact_reference(self):
        points = {"a":[0,0,0], "b":[1,0,0], "c":[0,1,0], "d":[1,1,0]}
        sections = {a+b: dict(a=points[a], b=points[b], radius_m=.02, area_m2=.0002,
                              Iy_m4=4e-8, Iz_m4=4e-8, J_m4=8e-8)
                    for a, b in ("ab", "ac", "bd", "cd")}
        frame = build_frame(sections)
        bench = TestScenario("bend", 1, 0, ["a","b","c"], ["d"], 1, load_vectors={"d":[0,0,-1]})
        cuts = {k: dict(body_id=k, endpoints_m=[points[k[1]],points[k[0]]], fixtures=["bend"])
                for k in ("bd","cd")}
        before = solve_frame(frame, points, bench, 460e6)["compliance_m_n"]
        result = member.study_member_cuts(frame, points, cuts, {"bend":bench}, 460e6)
        for key, spec in cuts.items():
            damaged = cut_member_span(frame, key, spec["endpoints_m"])
            after = solve_frame(damaged, points, bench, 460e6)["compliance_m_n"]
            observed = result["cuts"][key]
            self.assertGreater(observed["released_rows"], 0)
            self.assertAlmostEqual(observed["fixtures"]["bend"]["stiffness_loss_fraction"],
                                   1-before/after, delta=.05)
        self.assertEqual(solve_frame(frame, points, bench, 460e6)["compliance_m_n"], before)
