"""Exercise the complete offline workflow through the real stdio MCP transport."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OfflineClientTests(unittest.TestCase):
    def test_real_mcp_import_compare_replay_and_sweep(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "run"
            run = subprocess.run([sys.executable, "-B", ROOT / "tools/api_campaign/offline_example.py",
                                  "--output", output, "--mcp"], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            result = json.loads(run.stdout)
            self.assertAlmostEqual(result["alignedBiasMps"], .2)
            self.assertAlmostEqual(result["alignedRmsMps"], .2)
            self.assertAlmostEqual(result["unalignedBiasMps"], -.8)
            self.assertEqual(result["csvMcapRmsMps"], 0)
            self.assertEqual(result["sweepValues"], [6, 7, 8])
            self.assertEqual(result["replaySamples"], 5)
            self.assertFalse(result["submittedJobs"])
            self.assertEqual(result["physicalValidation"], "not_assessed")
            self.assertEqual(list(output.rglob("jobs.sqlite3")), [])
            replay = json.loads((output / "replay/replay.json").read_bytes())
            self.assertEqual(replay["nativeReplay"]["status"], "unsupported")
            self.assertEqual(replay["coordinates"]["steer"], "right")
            self.assertAlmostEqual(replay["samples"][-1][1], .4)

    def test_offline_server_rejects_execution_settings(self):
        run = subprocess.run([sys.executable, ROOT / "tools/api_campaign/harness_mcp.py", "--offline",
                              "--executor-python", sys.executable], capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, 2)
        self.assertIn("--offline does not accept execution settings", run.stderr)

    def test_benchmark_example_requires_capture_and_package_together(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "run"
            run = subprocess.run([sys.executable, ROOT / "tools/api_campaign/offline_example.py",
                                  "--output", output, "--capture", Path(temp) / "capture.json"],
                                 capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 2)
            self.assertIn("Select both --capture and --package", run.stderr)
            self.assertFalse(output.exists())

    def test_catalog_lists_all_offline_operations_without_native_requirements(self):
        rows = json.loads((ROOT / "beamng.cad/FramePipeline/api_operations.json").read_bytes())["operations"]
        for operation in ("recording.importTelemetry", "recording.compare", "experiment.prepare", "recording.prepareReplay"):
            matches = [row for row in rows if row["id"] == operation]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["liveContext"], [])
            self.assertEqual(matches[0]["host"], "standalone")
            self.assertEqual(matches[0]["location"], "repository")


if __name__ == "__main__":
    unittest.main()
