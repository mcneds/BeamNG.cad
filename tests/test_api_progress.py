import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.api_campaign.report import ROOT as CAMPAIGN, report


class ApiProgressTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for directory in ("evidence", "receipts"):
            shutil.copytree(CAMPAIGN / directory, self.root / directory)
        shutil.copyfile(CAMPAIGN / "checkpoint.json", self.root / "checkpoint.json")

    def status(self, gate):
        checkpoint = json.loads((self.root / "checkpoint.json").read_bytes())
        rows = report(self.root)["snapshot"]["milestones"]
        return next(row["status"] for spec, row in zip(checkpoint["milestones"], rows) if spec["id"] == gate)

    def test_scored_failure_can_be_a_verified_recording(self):
        self.assertEqual(self.status("recorded-sweep"), "verified")
        self.assertEqual(self.status("runtime-identity"), "verified")
        self.assertEqual(self.status("native-capture"), "reviewed")

    def test_authored_device_and_signed_ratio_must_match_pinned_build(self):
        def write(path, data):
            raw = json.dumps(data).encode()
            path.write_bytes(raw)
            return hashlib.sha256(raw).hexdigest()

        def apply_direction(value):
            if isinstance(value, list):
                for item in value:
                    apply_direction(item)
            elif isinstance(value, dict):
                if "runtimeDevice" in value or "compiledRatio" in value:
                    value["runtimeDevice"] = "drive_rearReduction"
                for key in ("effectiveRatio", "compiledRatio", "observedRatio"):
                    if key in value:
                        value[key] = -abs(value[key])
                for child in value.values():
                    apply_direction(child)

        checkpoint_file = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_file.read_bytes())
        for gate in checkpoint["milestones"]:
            if gate["id"] not in ("runtime-identity", "recorded-sweep"):
                continue
            with self.subTest(gate=gate["id"]):
                for revision in gate["buildReceipts"]:
                    build = self.root / "receipts/builds" / (revision + ".json")
                    data = json.loads(build.read_bytes())
                    apply_direction(data)
                    gate["buildReceipts"][revision] = write(build, data)
                receipt = self.root / "receipts" / (gate["id"] + ".json")
                evidence = self.root / gate["evidence"]
                for key, file in (("receiptSha256", receipt), ("evidenceSha256", evidence)):
                    data = json.loads(file.read_bytes())
                    apply_direction(data)
                    gate[key] = write(file, data)
                write(checkpoint_file, checkpoint)
                self.assertEqual(self.status(gate["id"]), "verified")
                # Re-pinning a different build field must invalidate the observation.
                data = json.loads(build.read_bytes())
                gate["buildReceipts"][revision] = write(build, dict(data, runtimeDevice="otherDevice"))
                write(checkpoint_file, checkpoint)
                self.assertEqual(self.status(gate["id"]), "failed")
                data["effectiveRatio"] = abs(data["effectiveRatio"])
                gate["buildReceipts"][revision] = write(build, data)
                write(checkpoint_file, checkpoint)
                self.assertEqual(self.status(gate["id"]), "failed")

    def test_passed_label_cannot_override_failed_identity_check(self):
        path = self.root / "evidence/runtime-identity.json"
        evidence = json.loads(path.read_bytes())
        evidence["checks"] = [{"name": "identity", "status": "failed"}]
        path.write_text(json.dumps(evidence))
        # Even an author who pins the new summary cannot override its failed identity check.
        checkpoint = self.root / "checkpoint.json"
        data = json.loads(checkpoint.read_bytes())
        gate = next(row for row in data["milestones"] if row["id"] == "runtime-identity")
        gate["evidenceSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint.write_text(json.dumps(data))
        self.assertEqual(self.status("runtime-identity"), "failed")

    def test_wrong_spawn_and_tampered_receipt_fail_closed(self):
        path = self.root / "evidence/runtime-identity.json"
        evidence = json.loads(path.read_bytes())
        evidence["recordings"][0]["observed"]["vehicleId"] += 1
        path.write_text(json.dumps(evidence))
        self.assertEqual(self.status("runtime-identity"), "failed")
        path = self.root / "receipts/recorded-sweep.json"
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(self.status("recorded-sweep"), "failed")
        path.unlink()
        self.assertEqual(self.status("recorded-sweep"), "failed")
