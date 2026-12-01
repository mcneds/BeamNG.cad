import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/mochi_campaign/campaign.py"


class ReserveDecisionTests(unittest.TestCase):
    def write(self, name, obj):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(obj).encode()
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        case = {"id": "launch", "family": "propulsion"}
        self.plan = {"cases": {"launch": case}, "repeats": 2}
        limits = {"speed_m_s": 1, "pitch_deg": 2}
        rows = {k: {"original_limit": limit, "sealed_repeat_peak": 1.5, "pairwise_peaks": [1.5]*4,
                    "repeatable_regression": False} for k, limit in limits.items()}
        hashes = {}
        self.case = {"native_pairwise": rows, "recording_hashes": hashes}
        for arm, label in (("control", "sealed"), ("trial", "candidate")):
            policy = self.write(arm + "/protocol.json", {"cases": [case], "tolerances": limits})
            self.plan[arm + "_protocol_sha256"] = policy
            for key in ("archive_sha256", "manifest_sha256", "recorder_sha256"):
                self.plan[arm+"_"+key] = hashlib.sha256((arm+key).encode()).hexdigest()
            self.write(arm+"/reference.json", {k: self.plan[arm+"_"+k] for k in
                       ("archive_sha256","protocol_sha256","manifest_sha256","recorder_sha256")})
            hashes[label] = []
            for repeat in (1, 2):
                folder = f"{arm}/launch-{repeat}/"
                job = arm + str(repeat)
                self.write(folder+"parameters.json", {"id": job, "case": case})
                self.write(folder+"session.json", {"session_id": arm})
                self.write(folder+"completion.json", {"job_id": job, "session_id": arm, "status": "completed",
                                                       "damage": {"beams": 0, "bars": 0}})
                hashes[label].append(self.write(folder+"drive.json", {"id": job, "session": arm}))
        self.score = {"native_root": str(self.root), "input_plan_sha256": self.write("reserve-plan.json", self.plan),
                      "cases": {"launch": self.case}}

    def verdict(self, status, code):
        self.write("score.json", self.score)
        result = subprocess.run([sys.executable, "-B", str(CLI), "reserve-decision", str(self.root),
                                 str(self.root/"score.json")], capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        obj = json.loads(result.stdout)
        self.assertEqual(obj["status"], status)
        return obj

    def test_pass_threshold_and_scored_regression(self):
        self.verdict("passed", 0)
        row = self.case["native_pairwise"]["speed_m_s"]
        row.update(repeatable_regression=True, pairwise_peaks=[1.6]*4)
        self.assertEqual(self.verdict("failed", 1)["threshold"], 1.5)
        row["repeatable_regression"] = False
        self.verdict("incomplete", 2)

    def test_stale_plan_score_hash_and_missing_channel(self):
        self.score["input_plan_sha256"] = "0"*64
        self.verdict("incomplete", 2)
        self.score["input_plan_sha256"] = self.write("reserve-plan.json", self.plan)
        del self.case["native_pairwise"]["pitch_deg"]
        self.verdict("incomplete", 2)

    def test_trace_hash_and_receipt_identity(self):
        self.case["recording_hashes"]["candidate"][0] = "0"*64
        self.assertTrue(self.verdict("incomplete", 2)["evidence"].endswith("drive.json"))
        self.write("trial/launch-1/completion.json", {"session_id": "wrong", "job_id": "trial1", "status": "failed"})
        self.assertIn("identity", self.verdict("incomplete", 2)["reason"])

    def test_missing_repeat_and_a_terminal_failure(self):
        (self.root/"control/launch-1/completion.json").unlink()
        self.assertEqual(self.verdict("incomplete", 2)["repeat"], 1)
        self.write("trial/launch-2/completion.json", {"session_id": "trial", "job_id": "trial2",
                                                      "status": "failed", "reason": "entry speed"})
        self.assertEqual(self.verdict("failed", 1)["reason"], "entry speed")
