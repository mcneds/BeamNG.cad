import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PIPELINE = Path(__file__).resolve().parents[1] / "beamng.cad/FramePipeline"
sys.path.insert(0, str(PIPELINE))
import scenario_suite
from calibration_worker import HARNESS
from frame_harness import vehicle
from frame_harness.models import HarnessProject


class ScenarioSuiteTests(unittest.TestCase):
    def test_completed_score_binds_job_session_vehicle_and_signed_ratio(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = root / "repeat"
            run.mkdir()
            marker = dict(revision="A", deviceId="axle", runtimeDevice="rear", effectiveRatio=-7)
            manifest = dict(model="fixture", api_variant=marker)
            spawn = dict(job_id="job", session_id="session", vehicleId=5, model="fixture")
            completion = dict(spawn, status="completed", api_observed=dict(marker, vehicleId=5))
            for name, data in [("spawn", spawn), ("job", dict(id="job", session_id="session", scenario="settle")),
                               ("completion", completion)]:
                (run/(name+".json")).write_text(json.dumps(data))
            (run/"vehicle.csv").write_bytes(b"trace")
            recorded = dict(status="failed", directory=str(run), scenario="settle", recording_status="completed",
                            checks=dict(settled=True, stays_upright=True, low_drift=False))
            recorded["telemetry_sha256"] = scenario_suite.digest(run/"vehicle.csv")
            (run/"result.json").write_text(json.dumps(recorded))
            row = scenario_suite.attempt(recorded, root, manifest)
            self.assertEqual((row["recordingStatus"], row["numericalAcceptance"]), ("completed", "failed"))
            self.assertEqual(row["limits"]["settled"]["unit"], "m/s")
            for changed in (dict(recorded, metrics={"wrong": 12}), dict(recorded, checks={"settled": "false"})):
                with self.assertRaisesRegex(ValueError, "original scored recording"):
                    scenario_suite.attempt(changed, root, manifest)
            truncated = dict(recorded, status="passed", checks={"capture_saved": True})
            (run/"result.json").write_text(json.dumps(truncated))
            with self.assertRaisesRegex(ValueError, "omitted named protocol checks"):
                scenario_suite.attempt(truncated, root, manifest)
            (run/"result.json").write_text(json.dumps(recorded))
            for key, wrong in (("revision", "B"), ("effectiveRatio", 7), ("vehicleId", 6)):
                (run/"completion.json").write_text(json.dumps(dict(completion, api_observed=dict(completion["api_observed"], **{key:wrong}))))
                with self.assertRaisesRegex(ValueError, "wrong_instance"):
                    scenario_suite.attempt(recorded, root, manifest)

    def test_complete_suite_requires_24_distinct_recordings_in_protocol_order(self):
        schedule = list(vehicle.SCENARIOS) * 3
        self.assertEqual(len(schedule), 24)
        rows = [dict(scenario=name, jobId=str(i), directory=str(i), recordingStatus="completed", scenarioVerdict="passed")
                for i, name in enumerate(schedule)]
        result = dict(status="passed", verifier_unchanged=True)
        scenario_suite.validate_attempts(result, rows, schedule)
        for incomplete in (rows[:-1], [rows[1], rows[0], *rows[2:]],
                           [*rows[:-1], dict(rows[-1], jobId=rows[0]["jobId"])]):
            with self.assertRaisesRegex(ValueError, "invalid_evidence"):
                scenario_suite.validate_attempts(result, incomplete, schedule)

    def test_cancel_between_attempts_preserves_completed_score(self):
        import threading
        from contextlib import nullcontext
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root/"manifest.json"
            manifest.write_bytes(b"{}")
            cancel = threading.Event()
            run = root/"suite"/"first"
            def finished(path, scenario, **kwargs):
                run.mkdir(parents=True)
                cancel.set()
                return dict(directory=str(run), scenario=scenario, status="passed", recording_status="completed",metrics={})
            with patch("frame_harness.session.DriveSession", return_value=nullcontext()), \
                 patch.object(vehicle, "run_vehicle", side_effect=finished) as runner, \
                 patch.object(vehicle, "intake"):
                project = HarnessProject(userpath=root / "profile", runs=root / "runs")
                record = vehicle.run_acceptance(manifest, project=project, evidence_root=run.parent, cancel=cancel)
            self.assertEqual(record["recording_status"], "cancelled")
            self.assertEqual(record["runs"][0]["status"], "passed")
            self.assertEqual(runner.call_count, 1)
            self.assertTrue((run.parent/"acceptance.json").is_file())


if __name__ == "__main__":
    unittest.main()
