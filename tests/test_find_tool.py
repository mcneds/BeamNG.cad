from pathlib import Path
import subprocess
import sys
import unittest


FINDER = Path(__file__).resolve().parents[1] / "tools/find-tool.py"


class ToolDiscoveryTests(unittest.TestCase):
    def query(self, scenario):
        return subprocess.check_output(
            [sys.executable, "-B", str(FINDER), scenario], text=True
        ).splitlines()

    def test_scenario_routes(self):
        cases = {
            "steering load": {"tools/analyze-steering-load.py", "tools/probe-steering-load.py"},
            "tire pure slip": {"tools/mochi_campaign/characterize.py"},
            "joint workspace": {"tools/Test-JointWorkspace.ps1"},
            "which wheels crossed the obstacle": {"tools/mochi_campaign/reduce.py"},
            "compare cached tokens and context growth between two agent turns": {"tools/mochi_campaign/turn_usage.py"},
            "wait for a native recording to finish": {"tools/mochi_campaign/campaign.py"},
            "check shared appearance assets": {"tools/Test-AppearanceAsset.ps1"},
            "rear wheel travel after obstacle exit": {"tools/mochi_campaign/rear_ride_window.py"},
            "score front tire mixed slip bench force windows": {"tools/mochi_campaign/score_front_tire_bench.py"},
            "bind skid plate weld paths to tube route library": {"tools/mochi_campaign/sheet_routes.py"},
        }
        for scenario, expected in cases.items():
            with self.subTest(scenario=scenario):
                lines = self.query(scenario)
                self.assertLessEqual(len(lines), 3)
                paths = [line.split("  ", 1)[0] for line in lines]
                self.assertIn(paths[0], expected)
                self.assertTrue(expected.issubset(paths))

    def test_unmatched_scenario(self):
        self.assertEqual(self.query("xyznonexistenttool"), ["No matching tool."])
