"""Independently authored clients exercise production scoring and qualification admission."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class VehicleScoringContracts(unittest.TestCase):
    def test_runtime_adapter_binds_the_trace_scored_before_publishing(self):
        sys.path.insert(0, str(ROOT / 'beamng.cad/FramePipeline'))
        self.addCleanup(sys.path.pop, 0)
        import harness_jobs as jobs
        import runtime_record
        fixture = runpy.run_path(str(ROOT / 'tests/fixtures/architecture/vehicle_score_refusal.py'))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, variant = fixture['package'](root / 'package')
            plan = jobs.plan(manifest.parent, variant['revision'], 'settle')
            replaced = False
            def synthetic_recording(staged, scenario, **options):
                folder = options['evidence_root'] / 'scored-attempt'
                fixture['recording'](folder, plan, json.loads(staged.read_bytes()), options['attempt_id'])
                result = json.loads((folder / 'result.json').read_bytes())
                if replaced:
                    (folder / 'vehicle.csv').write_bytes(b'replaced after scoring')
                return result
            with patch('frame_harness.vehicle.run_vehicle', side_effect=synthetic_recording):
                args = (manifest.parent, variant['revision'], 'settle', root / 'game', root / 'profile')
                receipt = runtime_record.record(*args, root / 'valid', attempt_id='ab' * 16)
                self.assertTrue(receipt['recordingCompleted'])
                self.assertEqual(receipt['numericalAcceptance']['status'], 'failed')
                self.assertEqual(receipt['qualificationStatus'], 'not_qualified')
                verified = jobs.VerifiedVehicleRecording(root / 'valid/run-receipt.json', plan, 'ab' * 16)
                self.assertEqual(verified.sha256, jobs.digest(root / 'valid/run-receipt.json'))
                replaced = True
                with self.assertRaisesRegex(ValueError, 'trace scored'):
                    runtime_record.record(*args, root / 'replaced', attempt_id='cd' * 16)
                self.assertFalse((root / 'replaced/run-receipt.json').exists())

    def test_independent_client_cannot_credit_or_qualify_rejected_evidence(self):
        fixture = ROOT / "tests/fixtures/architecture/vehicle_score_refusal.py"
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run([sys.executable, "-B", str(fixture), temporary],
                                    capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["refusals"]), 10)
        self.assertEqual(report["recording"]["score"], "failed")
        self.assertTrue(report["buildUnchanged"])
        self.assertEqual(report["nativeLaunches"], 0)


if __name__ == "__main__":
    unittest.main()
