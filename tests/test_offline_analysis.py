"""Independent arithmetic, identity and refusal fixtures for offline comparisons."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "beamng.cad/FramePipeline"))
from telemetry_import import import_recording, CANONICAL_COORDINATES
from tools.api_campaign.recording_compare import compare_recordings


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.association = dict(projectId="c" * 32, configuration="Analytic fixture", snapshot="a" * 64, revision="b" * 64)
        self.mapping = dict(version=1, format="csv", association=self.association,
                            provenance=dict(kind="synthetic", description="Affine response with exact bias and offset"),
                            coordinates=CANONICAL_COORDINATES, time=dict(field="time", unit="s"),
                            channels={"speed_m_s": dict(field="speed", unit="m/s")})
        # Candidate = 2t + 0.2; reference = 2t + 1. Its explicit +0.5 s
        # shift gives a candidate-minus-reference error of +0.2 everywhere.
        self._import("candidate", "time,speed\n0,0.2\n0.5,1.2\n1,2.2\n1.5,3.2\n2,4.2\n")
        self._import("reference", "time,speed\n0,1\n0.25,1.5\n0.5,2\n0.75,2.5\n1,3\n1.25,3.5\n1.5,4\n")
        self.spec = dict(version=1, candidate=self._ref("candidate"), reference=self._ref("reference"),
                         channels={"speed_m_s": dict(unit="m/s", rmsTolerance=.21, peakTolerance=.21)},
                         alignment=dict(referenceOffset_s=.5, maxInterpolationGap_s=.3))

    def _import(self, name, text, mapping=None):
        path = self.root / (name + ".csv")
        path.write_text(text)
        import_recording(path, mapping or self.mapping, self.root / name)

    def _ref(self, name):
        return dict(recording=name, receiptSha256=hashlib.sha256((self.root / name / "reduction.json").read_bytes()).hexdigest(),
                    association=deepcopy(self.association))

    def compare(self, spec=None, output=None):
        return compare_recordings(spec or self.spec, base_dir=self.root, output=output)

    def test_exact_bias_offset_and_sample_rate_alignment(self):
        output = self.root / "comparison"
        result = self.compare(output=output)
        for key in ("bias", "rms", "peak"):
            self.assertAlmostEqual(result["errors"]["speed_m_s"][key], .2, places=12)
        self.assertEqual(result["alignment"]["samples"], 4)
        self.assertEqual(result["alignment"]["start_s"], .5)
        self.assertTrue(result["numericalAgreement"])
        self.assertEqual(result["qualificationStatus"], "not_qualified")
        self.assertEqual(result["physicalValidation"], "not_assessed")
        self.assertTrue((output / "overlay.svg").is_file())
        overlay = np.genfromtxt(output / "overlay.csv", delimiter=",", names=True)
        np.testing.assert_allclose(overlay["error_speed_m_s"], [.2, .2, .2, .2], rtol=0, atol=1e-12)
        # A read-only rerun carries the same plan and arithmetic, no new output.
        again = self.compare()
        self.assertEqual(again["planSha256"], result["planSha256"])
        self.assertEqual(again["errors"], result["errors"])

    def test_omitting_known_offset_changes_the_measured_error(self):
        self.spec["alignment"]["referenceOffset_s"] = 0
        result = self.compare()
        self.assertAlmostEqual(result["errors"]["speed_m_s"]["bias"], -.8)
        self.assertAlmostEqual(result["errors"]["speed_m_s"]["rms"], .8)
        self.assertFalse(result["numericalAgreement"])

    def test_source_kinds_remain_distinct_and_cannot_qualify_agreement(self):
        # These are synthetic bytes even when exercising a physical declaration.
        for kind in ("physical", "synthetic", "reference"):
            with self.subTest(kind=kind):
                mapping = deepcopy(self.mapping)
                mapping["provenance"] = dict(kind=kind, description="Synthetic provenance refusal fixture",
                                             locator="fixture:offline-analysis", limitations=["No physical measurement"])
                name = "source-" + kind
                self._import(name, (self.root / "candidate.csv").read_text(), mapping)
                spec = deepcopy(self.spec)
                spec["candidate"] = self._ref(name)
                result = self.compare(spec)
                self.assertTrue(result["numericalAgreement"])
                self.assertEqual(result["plan"]["candidate"]["provenance"], mapping["provenance"])
                self.assertEqual(result["physicalValidation"], "not_assessed")
                self.assertEqual(result["qualificationStatus"], "not_qualified")
                # Rehashing an editable import must not authorize qualification.
                path = self.root / name / "reduction.json"
                receipt = json.loads(path.read_bytes())
                receipt["qualificationStatus"] = "physically_qualified"
                path.write_text(json.dumps(receipt))
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                path.with_name("receipt.sha256").write_text(digest + "\n")
                spec["candidate"]["receiptSha256"] = digest
                with self.assertRaisesRegex(ValueError, "metadata"):
                    self.compare(spec, self.root / (kind + "-rejected"))
                self.assertFalse((self.root / (kind + "-rejected")).exists())

    def test_repeated_publication_has_identical_reports_and_overlays(self):
        first, second = self.root / "first", self.root / "second"
        result = self.compare(output=first)
        self.compare(output=second)
        self.assertIn("matplotlib", result["implementation"])
        self.assertEqual({p.name: p.read_bytes() for p in first.iterdir()},
                         {p.name: p.read_bytes() for p in second.iterdir()})

    def test_refusals_do_not_create_output(self):
        cases = []
        for key, value in (("revision", "d" * 64), ("configuration", "Other configuration"), ("snapshot", "e" * 64)):
            spec = deepcopy(self.spec); spec["candidate"]["association"][key] = value; cases.append(spec)
        spec = deepcopy(self.spec); spec["reference"]["receiptSha256"] = "0" * 64; cases.append(spec)
        spec = deepcopy(self.spec); spec["channels"]["speed_m_s"]["unit"] = "N"; cases.append(spec)
        spec = deepcopy(self.spec); spec["channels"]["absent"] = spec["channels"].pop("speed_m_s"); cases.append(spec)
        spec = deepcopy(self.spec); spec["alignment"]["referenceOffset_s"] = 100; cases.append(spec)
        spec = deepcopy(self.spec); spec["alignment"]["window_s"] = [0, 2]; cases.append(spec)
        spec = deepcopy(self.spec); spec["channels"]["speed_m_s"]["rmsTolerance"] = True; cases.append(spec)
        spec = deepcopy(self.spec); spec["channels"]["speed_m_s"]["peakTolerance"] = float("nan"); cases.append(spec)
        spec = deepcopy(self.spec); spec["channels"]["speed_m_s"]["rmsTolerance"] = 10 ** 400; cases.append(spec)
        spec = deepcopy(self.spec); spec["alignment"]["automaticLag"] = True; cases.append(spec)
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        for index, spec in enumerate(cases):
            with self.subTest(index=index), self.assertRaises((ValueError, KeyError)):
                self.compare(spec, self.root / "missing-parent" / "output")
            self.assertFalse((self.root / "missing-parent").exists())
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_different_recorded_configuration_is_rejected_even_when_individually_pinned(self):
        mapping = deepcopy(self.mapping); mapping["association"]["configuration"] = "Wrong setup"
        self._import("wrong", "time,speed\n0,1\n1,3\n2,5\n", mapping)
        self.spec["reference"] = self._ref("wrong")
        self.spec["reference"]["association"] = mapping["association"]
        with self.assertRaisesRegex(ValueError, "different project configurations"):
            self.compare()

    def test_different_intentionally_pinned_revisions_can_be_compared(self):
        mapping = deepcopy(self.mapping); mapping["association"]["revision"] = "1" * 64
        self._import("new-revision", "time,speed\n0,1\n0.5,2\n1,3\n1.5,4\n", mapping)
        self.spec["reference"] = self._ref("new-revision")
        self.spec["reference"]["association"] = mapping["association"]
        self.assertTrue(self.compare()["numericalAgreement"])

    def test_large_reference_gap_is_never_interpolated(self):
        self._import("gapped", "time,speed\n0,1\n1.5,4\n")
        self.spec["reference"] = self._ref("gapped")
        with self.assertRaisesRegex(ValueError, "gap"):
            self.compare()

    def test_existing_output_is_preserved(self):
        output = self.root / "existing"; output.mkdir(); (output / "important.txt").write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.compare(output=output)
        self.assertEqual(list(output.iterdir()), [output / "important.txt"])
        self.assertEqual((output / "important.txt").read_bytes(), b"keep")

    def test_cli_roundtrip_and_duplicate_json_fields(self):
        path = self.root / "compare.json"; path.write_text(json.dumps(self.spec))
        cli = ROOT / "tools/api_campaign/offline_experiments.py"
        run = subprocess.run([sys.executable, cli, "recording.compare", "--spec", path], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
        self.assertTrue(json.loads(run.stdout)["numericalAgreement"])
        path.write_text('{"version":1,"version":1}')
        run = subprocess.run([sys.executable, cli, "recording.compare", "--spec", path], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("Duplicate", json.loads(run.stdout)["error"])

    def runtime(self, **changes):
        folder = self.root / "runtime"; folder.mkdir(exist_ok=True)
        data = b"t,speed\n0,1\n0.25,1.5\n0.5,2\n0.75,2.5\n1,3\n1.25,3.5\n1.5,4\n"
        (folder / "vehicle.csv").write_bytes(data)
        plan = dict(revision="b" * 64, snapshot="a" * 64, zipSha256="f" * 64, scenario="settle",
                    deviceId="rearReduction", runtimeDevice="rear_shaft", effectiveRatio=7)
        receipt = dict(version=1, requestedRevision=plan["revision"], snapshot=plan["snapshot"], zipSha256=plan["zipSha256"],
                       scenario="settle", recordingCompleted=True, recordingStatus="completed", scenarioStatus="failed",
                       qualificationStatus="not_qualified", checks={"settled": False},
                       observed={**{k:plan[k] for k in ("revision", "deviceId", "runtimeDevice", "effectiveRatio")}, "vehicleId":42},
                       spawned=dict(vehicleId=42, job_id="job", session_id="session"), runtime=dict(sessionId="session"),
                       telemetry="vehicle.csv", telemetrySha256=hashlib.sha256(data).hexdigest(), units={"t":"s", "speed":"m/s"},
                       coordinates="Forward and left are fixed at spawn. Up is BeamNG world +Z. Positive wheel travel is upward relative to the chassis mount.")
        receipt.update(changes)
        raw = json.dumps(receipt).encode(); (folder / "run-receipt.json").write_bytes(raw)
        if not (self.root / "runtime-candidate").exists():
            mapping = deepcopy(self.mapping)
            mapping["channels"] = {"velocity_magnitude_m_s": dict(field="speed", unit="m/s")}
            self._import("runtime-candidate", "time,speed\n0,0.2\n0.5,1.2\n1,2.2\n1.5,3.2\n2,4.2\n", mapping)
        self.spec["candidate"] = self._ref("runtime-candidate")
        self.spec["channels"] = {"velocity_magnitude_m_s": dict(unit="m/s", rmsTolerance=.21, peakTolerance=.21)}
        return dict(recording="runtime", kind="runtime", receiptSha256=hashlib.sha256(raw).hexdigest(),
                    association=deepcopy(self.association), plan=plan)

    def test_failed_runtime_scenario_remains_failed_after_numerical_agreement(self):
        self.spec["reference"] = self.runtime()
        result = self.compare()
        self.assertTrue(result["numericalAgreement"])
        self.assertEqual(result["plan"]["reference"]["originalResult"]["scenarioStatus"], "failed")
        self.assertEqual(result["plan"]["reference"]["provenance"]["kind"], "simulation")
        self.assertEqual(result["qualificationStatus"], "not_qualified")

    def test_signed_historical_runtime_ratio_is_preserved(self):
        reference = self.runtime()
        reference["plan"]["effectiveRatio"] = -7
        path = self.root / "runtime/run-receipt.json"
        receipt = json.loads(path.read_bytes()); receipt["observed"]["effectiveRatio"] = -7
        path.write_text(json.dumps(receipt)); reference["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.spec["reference"] = reference
        self.assertTrue(self.compare()["numericalAgreement"])

    def test_runtime_magnitude_cannot_masquerade_as_longitudinal_speed(self):
        self.spec["reference"] = self.runtime()
        self.spec["candidate"] = self._ref("candidate")
        self.spec["channels"] = {"speed_m_s": dict(unit="m/s", rmsTolerance=1, peakTolerance=1)}
        with self.assertRaisesRegex(ValueError, "channel"):
            self.compare()

    def test_incomplete_or_wrong_runtime_identity_is_refused(self):
        for changes in (dict(recordingCompleted=False), dict(recordingCompleted=1), dict(recordingStatus="failed"),
                        dict(requestedRevision="3" * 64), dict(snapshot="4" * 64), dict(runtime={"sessionId":"other"}),
                        dict(observed={"revision":"5" * 64}), dict(units={"t":"s", "speed":"mph"})):
            self.spec["reference"] = self.runtime(**changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.compare(output=self.root / "rejected")
            self.assertFalse((self.root / "rejected").exists())


if __name__ == "__main__":
    unittest.main()
