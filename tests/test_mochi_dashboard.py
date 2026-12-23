import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/mochi_campaign/dashboard"))
import publish
import knowledge
import accuracy


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def put(self, rel, value, timestamp):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
        os.utime(path, (timestamp, timestamp))
        return path

    def test_scored_trial_supersedes_stale_job_and_preserves_new_activity(self):
        result = self.put("tie-rod-20261201/isolated-driving-decision.json", {
            "passes_listed_checks": False, "verified_completed_recordings": 20,
            "path": {"step_left_6": {"cad": {"conservative_gain_m": 0.015615}}},
            "failed_checks": [["steering", "RR_normal_load_N", 586.28, 200]],
            "archive": "H:/private/cad"}, 200)
        self.put("active/checkpoint.json", {"status": "Scoring pending", "active_jobs": [{
            "root": str(self.root / "private"), "output": "../tie-rod-20261201/" + result.name}],
            "next_action": "Read H:/private/cad"}, 300)
        snapshot = publish.build(self.root)
        self.assertEqual(snapshot["activity"]["stage"], "Scored")
        self.assertEqual(snapshot["activity"]["recorded"], 20)
        self.assertEqual(snapshot["trials"][0]["gains"]["left"], 15.62)
        self.assertNotIn("private", json.dumps(snapshot))
        self.put("later-20261201/freeze.json", {}, 400)
        self.assertEqual(publish.build(self.root)["activity"]["title"], "Later")

    def test_recording_uses_verified_receipts_and_explicit_plan(self):
        run = self.root / "run"
        self.put("run/reserve-plan.json", {"cases": ["left", "right"], "repeats": 2,
                 "trial_protocol": "trial", "control_protocol": "control"}, 100)
        for name, sid in [("left-1", "same"), ("left-2", "other")]:
            folder = "run/control/" + name + "/"
            self.put(folder + "parameters.json", {"id":name}, 100)
            self.put(folder + "session.json", {"session_id":"same"}, 100)
            self.put(folder + "completion.json", {"session_id":sid, "job_id":name,"status":"completed"}, 100)
        self.put("active/isolated-location.json", {"root":str(run)}, 200)
        a = publish.build(self.root)["activity"]
        self.assertEqual((a["recorded"], a["planned"], a["stage"]), (1, 8, "Recording needs review"))

    def test_recorded_elastic_tie_rod_when_available(self):
        f = publish.ROOT / "tie-rod-elastic-20261201/isolated-driving-decision.json"
        if not f.exists():
            self.skipTest("Local campaign evidence unavailable")
        trial = publish.score(f)
        self.assertEqual((trial["passed"], trial["recordings"], len(trial["failures"])), (False, 20, 4))
        self.assertAlmostEqual(trial["gains"]["right"], 23.12, places=2)
        self.assertAlmostEqual(max(r["observed"] for r in trial["failures"]), 586.28, places=2)

    def test_accuracy_counts_both_repeats_of_the_qualified_build(self):
        self.assertIsNone(accuracy.project(self.root))
        if not (publish.ROOT / "sealed-angular-20261201/decision.json").is_file():
            self.skipTest("Local qualification evidence unavailable")
        report = accuracy.project(publish.ROOT)
        self.assertEqual(report["references"]["matched"]["ride"], {"within": 28, "total": 44})
        self.assertEqual(report["references"]["cad"]["ride"], {"within": 11, "total": 44})
        self.assertAlmostEqual(report["leftPath"]["matched"][0], 2.49017, places=5)

    def test_findings_replace_in_place_and_problem_resolution_survives_old_score(self):
        source = self.root / "key-insights.md"
        register = self.root / "questions.json"
        decision = self.put("tie/isolated-driving-decision.json", {}, 200)
        history = {decision.resolve(): {"passed": False}}
        source.write_text("## Steering\n- Both gains were 16/23 mm. Wheel loads exceeded 200 N. [Score](tie/report.md) · [Notes][notes]\n"
                          "[notes]: https://example.com/sensitive\n", encoding="utf-8")
        problem = dict(id="path", system="Steering", status="active", updated="2026-12-01",
                       question="Is the gate met?", finding="Both gains improved.", next="Score the holdout.",
                       closure="Pass both gates.", evidence=[["Paired trial", "tie/report.md"]])
        other = dict(problem, id="tire", status="open", system="Tires", question="Does the tire law transfer?")
        def report():
            register.write_text(json.dumps([problem, other]))
            return knowledge.project(self.root, history, source, register)
        first = report()
        finding, = first["learnings"]["Steering"]
        self.assertEqual(finding["text"], "Both gains were 16/23 mm. Wheel loads exceeded 200 N.")
        self.assertTrue(finding["relevant"])
        self.assertEqual(finding["sources"], [{"label":"Score","trial":history[decision.resolve()]["id"]},
                                               {"label":"Notes"}])
        problem.update(status="resolved", closure="A subsequent paired trial passed.")
        source.write_text(source.read_text(encoding="utf-8").replace("16/23", "18/25"), encoding="utf-8")
        second = report()
        self.assertEqual([p["status"] for p in second["problems"]], ["resolved", "open"])
        self.assertEqual([v["text"] for v in second["learnings"]["Steering"]],
                         ["Both gains were 18/25 mm. Wheel loads exceeded 200 N."])
        for token in ("report.md", "sensitive", "https:", "16/23"):
            self.assertNotIn(token, json.dumps(second))

    def test_checkpoint_ratios_do_not_hide_activity_or_leak_paths(self):
        text = "5/13 complete. Compare wheel/upright inertia with upper/lower trajectories."
        self.assertEqual(publish.prose(text), text)
        for value in ["K:/private/1", "docs/notes", "source/data", "https://example.com",
                      "file.txt\nnext", "5/13 in ../private", "a" * 64]:
            self.assertEqual(publish.prose(value), "")

    def test_large_report_preserves_active_evidence_and_marks_omissions(self):
        current = {"text": "Active finding", "sources": [{"label": "Evidence"}], "relevant": True}
        background = [{"text": str(i) + "é" * 180, "sources": []} for i in range(10)]
        data = {"learnings": {"Test": [current, *background]}, "trials": [{"id": "trial-1"}]}
        with patch.object(publish, "REPORT_LIMIT", 1500):
            publish.fit_report(data, "now")
        wire = publish.wire_json(dict(snapshot=data, observed="now", digest="0" * 64))
        self.assertLessEqual(len(wire.encode()), 1500)
        self.assertIn(current, data["learnings"]["Test"])
        self.assertIn(background[-1], data["learnings"]["Test"])
        self.assertIn("background findings omitted", wire)
        self.assertEqual(data["trials"], [{"id": "trial-1"}])

    def test_once_reports_work_failure_and_still_sends_driving(self):
        with patch.object(sys, "argv", ["publish", "--once"]), \
                patch.dict(os.environ, {"MOCHI_PUBLISH_TOKEN": "fixture"}), \
                patch.object(publish, "publish_campaign_work", side_effect=ValueError), \
                patch.object(publish, "build", return_value={"trials": []}), \
                patch.object(publish, "send") as send, self.assertRaises(SystemExit) as failure:
            publish.main()
        self.assertEqual(failure.exception.code, 1)
        send.assert_called_once()

    def test_reviewed_sources_and_report_size(self):
        root = publish.ROOT if publish.ROOT.is_dir() else self.root
        data = publish.build(root)
        rows = [r for topic in data["learnings"].values() for r in topic]
        source = (knowledge.CAMPAIGN / "key-insights.md").read_text(encoding="utf-8")
        self.assertEqual(len(rows), sum(line.startswith("- ") for line in source.splitlines()))
        self.assertTrue(all(r["sources"] for r in rows))
        payload = publish.wire_json({"snapshot":data, "observed":"2026-12-01T00:00:00.000+00:00","digest":"f"*64})
        self.assertLessEqual(len(payload.encode()), 96000)
        for token in ("artifacts/", "BeamNGCadData", "://", "](../../"):
            self.assertNotIn(token, payload)
