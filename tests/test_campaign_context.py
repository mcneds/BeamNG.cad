import hashlib
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/mochi_campaign"))
import campaign
import turn_usage


class CampaignContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_resume_verifies_only_final_checkpoint_receipt(self):
        score = self.write("scores/turn.json", {"pitch": 2.4})
        receipt = {"archive": "scores", "path": "turn.json", "measurements": {"pitch_deg": ["pitch"]}}
        digest = hashlib.sha256(score.read_bytes()).hexdigest()
        start = self.write("old.json", {"continuation": "final.json", "resume_receipt": {}})
        record = {"next_check": "compare pitch", "resume_receipt": receipt, "evidence": {"turn.json": digest}}
        self.write("final.json", record)
        measured = campaign.resume(start, None, score.parent)["verified_receipt"]
        self.assertEqual(measured["measurements"], {"pitch_deg": 2.4})
        receipt["measurements"]["pitch_deg"] = ["missing"]
        self.write("final.json", record)
        with self.assertRaisesRegex(ValueError, "Missing measurement.*turn.json.*pitch_deg"):
            campaign.resume(start, None, score.parent)

    def test_opted_in_stop_checks_only_new_work_in_report_directory(self):
        source = Path(__file__).resolve().parents[1] / ".codex/mochi-stop.py"
        handle = runpy.run_path(str(source))["handle"]
        archive = self.root / "artifacts/mochi-driving-campaign"
        relative = "artifacts/mochi-driving-campaign/case/report.json"
        event = {"session_id": "test", "turn_id": "turn", "prompt": "Mochi verification report: " + relative}
        self.write("artifacts/mochi-driving-campaign/case/old.py", {})
        with patch.dict(handle.__globals__, ROOT=self.root, CAMPAIGN=archive):
            handle(dict(event, hook_event_name="UserPromptSubmit"))
            self.write(relative, {"status": "recorded"})
            self.write("artifacts/mochi-driving-campaign/other/run.log", {})
            self.assertEqual(handle(dict(event, hook_event_name="Stop")), {})
            event["prompt"] = event["prompt"].replace("report.json", "second.json")
            handle(dict(event, hook_event_name="UserPromptSubmit"))
            self.write(relative.replace("report.json", "second.json"), {"status": "recorded"})
            self.write("artifacts/mochi-driving-campaign/case/new.py", {})
            blocked = handle(dict(event, hook_event_name="Stop"))
            self.assertEqual(blocked["decision"], "block")
            self.assertIn("case/new.py", blocked["reason"])
            self.assertNotIn("old.py", blocked["reason"])
            self.assertEqual(handle(dict(event, hook_event_name="Stop")), {})

    def test_continuation_replaces_superseded_decision(self):
        old = self.write("old/checkpoint.json", {"status": "superseded", "continuation": "../new.json"})
        self.write("new.json", {"next_action": "score", "active_jobs": ["native"]})
        self.assertEqual(campaign.resume(old, None)["next_action"], "score")
        self.write("new.json", {"continuation": "old/checkpoint.json"})
        with self.assertRaisesRegex(ValueError, "cycle"):
            campaign.resume(old, None)

    def test_wait_observes_new_receipt_and_rejects_another_session(self):
        self.write("flat-1/parameters.json", {"id": "job"})
        self.write("flat-1/session.json", {"session_id": "current"})
        receipt = {"job_id": "job", "session_id": "current", "status": "completed"}
        with patch.object(campaign.time, "sleep", side_effect=lambda _: self.write("flat-1/completion.json", receipt)) as wait:
            result = campaign.watch(self.root, 10)
        wait.assert_called_once()
        self.assertEqual(result["cases"], {"recorded": 1})
        self.write("flat-1/completion.json", dict(receipt, session_id="old"))
        self.assertEqual(campaign.watch(self.root, 10)["cases"], {"identity_mismatch": 1})

    def test_exit_even_without_recording(self):
        receipt = self.write("process/exit.json", {"exit_code": 1})
        result = campaign.watch(self.root, 20, receipt)
        self.assertEqual((result["cases"], result["exit_code"]), ({}, 1))

    def test_wait_for_planned_recordings_ignores_intermediate_and_unplanned_cases(self):
        self.write("reserve-plan.json", {"cases": {"flat": {}}, "repeats": 1})

        def finish(case):
            self.write(f"{case}/parameters.json", {"id": case})
            self.write(f"{case}/session.json", {"session_id": "s"})
            self.write(f"{case}/completion.json", {"job_id": case, "session_id": "s", "status": "completed"})

        finish("extra/flat-1")
        pending = iter(["trial/flat-1", "control/flat-1"])
        with patch.object(campaign.time, "sleep", side_effect=lambda _: finish(next(pending))) as wait:
            result = campaign.watch(self.root, 20, until_plan=True)
        self.assertEqual(wait.call_count, 2)
        self.assertEqual((result["cases"], result["expected_recordings"]), ({"recorded": 2}, 2))
        self.assertNotIn("timed_out", result)

    def test_incomplete_plan_times_out_and_stale_receipt_stops_early(self):
        self.write("reserve-plan.json", {"cases": {"flat": {}}, "repeats": 1})
        self.assertTrue(campaign.watch(self.root, 0, until_plan=True)["timed_out"])
        self.write("control/flat-1/parameters.json", {"id": "j"})
        self.write("control/flat-1/session.json", {"session_id": "s"})
        self.write("control/flat-1/completion.json", {"job_id": "old", "session_id": "s", "status": "completed"})
        result = campaign.watch(self.root, 20, until_plan=True)
        self.assertEqual(result["cases"], {"identity_mismatch": 1})
        self.assertNotIn("timed_out", result)

    def test_cli_wakes_on_live_recorder_failure(self):
        case = self.root / "trial/flat-1"
        self.write("trial/flat-1/parameters.json", {"id": "j"})
        self.write("trial/flat-1/session.json", {"session_id": "s", "argv": ["Drive", "-userpath", str(self.root)]})
        receipt = {"job_id": "j", "session_id": "s", "status": "failed", "reason": "structural damage"}
        destination = "current/settings/vehicle_harness/results/j/completion.json"
        writer = threading.Timer(0.5, self.write, args=(destination, receipt))
        writer.start()
        try:
            proc = subprocess.run([sys.executable, "-B", campaign.__file__, "watch-run", str(case),
                                   "--wait", "10"], capture_output=True, timeout=15, check=True)
        finally:
            writer.join()
        result = json.loads(proc.stdout)
        self.assertEqual(result["case"]["flat-1"]["reason"], "structural damage")
        self.assertEqual(result["cases"], {"failed": 1})

    def test_preserves_native_score_and_missing_score(self):
        path = self.root / "score.json"
        self.assertEqual(campaign.summarize(path, "flat", "speed")["scoring"], "score unavailable")
        row = dict(original_limit=1, sealed_repeat_peak=3, pairwise_peaks=[2, 2], repeatable_regression=False)
        self.write("score.json", {"cases": {"flat": {"native_pairwise": {"speed": row}}}})
        result = campaign.summarize(path, "flat", "speed")
        self.assertIs(result["repeatable_regression"], False)

    def test_usage_excludes_repeated_counter_and_other_turns(self):
        def usage(total, size):
            return {"type": "token_count", "info": {"total_token_usage": {"input_tokens": total},
                    "last_token_usage": {"input_tokens": size, "cached_input_tokens": 2, "output_tokens": 3}}}
        events = [usage(100, 100), {"type": "task_started", "turn_id": "a"}, usage(100, 100),
                  usage(108, 8), usage(108, 8), usage(119, 11),
                  {"type": "task_complete", "turn_id": "a", "duration_ms": 100}]
        path = self.root / "events.jsonl"
        path.write_text("\n".join(json.dumps({"type": "event_msg", "payload": e}) for e in events))
        result = turn_usage.measure(path, "a")
        self.assertEqual((result["requests"], result["input_tokens"], result["growth_to_peak"]), (2, 19, 3))
