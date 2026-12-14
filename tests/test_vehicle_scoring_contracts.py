"""Independently authored clients exercise production scoring and qualification admission."""
import json
from contextlib import closing
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class VehicleScoringContracts(unittest.TestCase):
    def test_live_adapter_and_recovery_share_a_passing_offline_score(self):
        sys.path.insert(0, str(ROOT / 'beamng.cad/FramePipeline'))
        self.addCleanup(sys.path.pop, 0)
        import harness_jobs as jobs
        from frame_harness.vehicle import analyze
        fixture = runpy.run_path(str(ROOT / 'tests/fixtures/architecture/vehicle_score_refusal.py'))
        with patch.object(sys, 'path', sys.path.copy()):
            image = runpy.run_path(str(ROOT / 'tests/test_vehicle_verification.py'))['fixture_capture']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, variant = fixture['package'](root / 'package')
            verified = jobs.VerifiedVehiclePlan(manifest.parent, variant['revision'], 'settle', 1,
                                                requested_score='scenario')

            def synthetic_recording(staged, scenario, **options):
                folder = options['evidence_root'] / 'scored-attempt'
                package = json.loads(staged.read_bytes())
                fixture['recording'](folder, verified.as_dict(), package, options['attempt_id'])
                trace = folder / 'vehicle.csv'
                trace.write_bytes(trace.read_bytes().replace(b'0.3', b'0.0'))
                image(folder / 'final.png')
                completion = json.loads((folder / 'completion.json').read_bytes())
                result = analyze(folder, package, scenario, completion)
                fixture['write'](folder / 'result.json', result)
                return result

            with closing(jobs.connect(root)) as db, patch('frame_harness.vehicle.run_vehicle', side_effect=synthetic_recording):
                job = jobs.submit_vehicle(db, 'offline', verified, game=root / 'unused', profile=root / 'profile')
                state = jobs.execute(db, root, job)
                self.assertEqual(state['recordedRepeats'], 1, state['reason'])
                with patch('frame_harness.vehicle.analyze', side_effect=AssertionError('Unexpected rescore')):
                    result = jobs.read_job(root, job, evidence=True)['repeats'][0]
                self.assertEqual(result['score'], 'passed')
                self.assertEqual(result['receipt']['qualificationStatus'], 'scenario_verified')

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
        self.assertEqual(len(report["refusals"]), 24)
        for case, row in report["refusals"].items():
            if case.startswith("wrong-job-") or case in ("changed-manifests", "wrong-build-manifest"):
                self.assertIn("replay", row["reason"], case)
        for case in ("matched-false-score", "changed-spawn", "changed-completion", "changed-completed-vehicle"):
            self.assertIn("replay", report["refusals"][case]["reason"])
        self.assertEqual(report["recording"]["score"], "failed")
        self.assertTrue(report["buildUnchanged"])
        self.assertEqual(report["nativeLaunches"], 0)


if __name__ == "__main__":
    unittest.main()
