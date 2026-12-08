"""Offline fixture admission and evidence ownership; native execution is a test adapter."""
import copy
from dataclasses import FrozenInstanceError, asdict, replace
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "beamng.cad/FramePipeline"))
import fixture_jobs as jobs
from frame_harness.models import HarnessProject, RunResult
from frame_harness.build import build_candidate, write_json


class FixtureContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.project = HarnessProject(source=self.source, game=self.root / "game", userpath=self.root / "profile")
        # A graph and byte inventory suffice for artifact ownership, without claiming physical calibration.
        self.part = {"nodes": [["id", "posX", "posY", "posZ"], ["a", 0, 0, 0], ["b", 1, 0, 0],
                               ["c", 0, 1, 0], ["p", 0, 0, 1]],
                     "beams": [["id1:", "id2:"], ["a", "p"], ["b", "p"], ["c", "p"]]}
        write_json(self.source / "raw.jbeam", {"fixture": self.part})
        (self.source / "mesh.dae").write_bytes(b"inventory-only synthetic geometry fixture")
        write_json(self.source / "generation.json", dict(version=1, sources=["raw.jbeam", "mesh.dae"],
                    assets=["mesh.dae"], part="fixture", raw="raw.jbeam", mesh="mesh.dae", vehicle="frame.jbeam"))
        self.reference = dict(offline_accepted=True, mass=dict(target_mass_kg=10), responses={
            name: dict(reference=dict(compliance_m_n=.001)) for name in ("flex", "torsion")})
        self.calibration, self.report = self.candidate("selected")

    def candidate(self, name, *, legacy=False, study_with_candidate=False):
        folder = self.root / name / "candidate"
        folder.mkdir(parents=True)
        vehicle = folder / "frame.jbeam"
        write_json(vehicle, {"fixture": self.part})
        report = folder / "report.json"
        write_json(report, self.reference)
        fixture = dict(fixed_nodes=["a", "b", "c"], load_nodes=["p"], load_vectors={"p": [0, 0, -1.]})
        spec = dict(version=1, condition_case=name, offline_accepted=True, geometry_valid=True,
                    source_hashes={key: jobs.digest(self.source / key) for key in jobs.inputs(self.project)["sources"]},
                    vehicle_file=vehicle.name, vehicle_sha256=jobs.digest(vehicle),
                    reference_config=dict(fixtures={key: copy.deepcopy(fixture) for key in ("flex", "torsion")}))
        if not legacy:
            spec["report_sha256"] = jobs.digest(report)
        calibration = folder / "calibration.json"
        write_json(calibration, spec)
        if legacy:
            study = (folder if study_with_candidate else folder.parent) / "calibration-study.json"
            write_json(study, dict(candidates={name: dict(self.reference, artifact_sha256=jobs.digest(calibration))}))
        return calibration, report

    def verified(self, names=("flex", "torsion")):
        return jobs.VerifiedFixturePlan(list(names), self.project, self.calibration, self.report)

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_planner_binds_original_report_and_preserves_input_bytes_on_foreign_report(self):
        expected = jobs.plan(["flex", "torsion"], self.project, self.calibration, self.report)
        self.assertEqual(expected["reportSha256"], jobs.digest(self.report))
        foreign = self.root / "foreign.json"
        write_json(foreign, dict(self.reference, mass=dict(target_mass_kg=20)))
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Offline report differs"):
            jobs.plan(["flex"], self.project, self.calibration, foreign)
        self.assertEqual(self.snapshot(), before)

    def test_artifact_pinned_historical_studies_are_supported_at_both_locations(self):
        for location in (False, True):
            cal, report = self.candidate("legacy" + str(location), legacy=True, study_with_candidate=location)
            original = self.snapshot()
            pin = jobs.plan(["flex", "torsion"], self.project, cal, report)
            self.assertEqual(pin["calibrationSha256"], jobs.digest(cal))
            self.assertEqual(self.snapshot(), original)
            altered = self.root / "altered-reference.json"
            write_json(altered, dict(self.reference, mass=dict(target_mass_kg=11)))
            with self.assertRaisesRegex(ValueError, "selected calibration study"):
                jobs.plan(["flex"], self.project, cal, altered)

    def test_unpinned_historical_data_remains_readable_but_cannot_issue_authority(self):
        cal, report = self.candidate("legacy", legacy=True)
        study = cal.parent.parent / "calibration-study.json"
        write_json(study, dict(candidates={"legacy": self.reference}))
        before = self.snapshot()
        self.assertEqual(jobs.load_artifact(self.project, cal)[0]["version"], 1)
        with self.assertRaisesRegex(ValueError, "original pinned calibration study"):
            jobs.plan(["flex"], self.project, cal, report)
        self.assertEqual(self.snapshot(), before)

    def test_boolean_acceptance_and_reference_measurements_are_checked_before_run(self):
        for field in ("offline_accepted", "target_mass_kg", "compliance_m_n"):
            with self.subTest(field=field):
                reference = copy.deepcopy(self.reference)
                if field == "offline_accepted": reference[field] = "false"
                elif field == "target_mass_kg": reference["mass"][field] = True
                else: reference["responses"]["flex"]["reference"][field] = float("inf")
                # json.dumps permits Infinity here to exercise rejection of an imported draft.
                self.report.write_text(json.dumps(reference))
                spec = json.loads(self.calibration.read_bytes())
                spec["report_sha256"] = jobs.digest(self.report)
                write_json(self.calibration, spec)
                before = self.snapshot()
                with self.assertRaises(ValueError): self.verified(["flex"])
                self.assertEqual(self.snapshot(), before)

    def test_serialized_plan_is_a_draft_and_owner_issued_plan_is_immutable(self):
        verified = self.verified()
        saved = verified.as_dict()
        with self.assertRaises(FrozenInstanceError): verified.source = "another source"
        saved["protocols"]["flex"]["schedule"]["force_n"] = 1.
        self.assertEqual(verified.as_dict()["protocols"]["flex"]["schedule"]["force_n"], 100.)
        before = self.snapshot()
        with patch.object(jobs, "DriveSession") as session:
            with self.assertRaises(TypeError): jobs.run(saved, self.project, self.root / "output")
            with self.assertRaises(ValueError): jobs.VerifiedFixturePlan.from_saved(saved, self.project, self.calibration, self.report)
            session.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_numeric_round_trip_keeps_wire_compatibility_but_boolean_version_is_refused(self):
        saved = self.verified().as_dict()
        saved["protocols"]["flex"]["schedule"]["force_n"] = 100
        verified = jobs.VerifiedFixturePlan.from_saved(saved, self.project, self.calibration, self.report)
        self.assertEqual(verified.as_dict(), saved)
        saved["version"] = True
        with self.assertRaises(ValueError): jobs.VerifiedFixturePlan.from_saved(saved, self.project, self.calibration, self.report)

    def test_duplicate_or_malformed_scenario_lists_are_refused_without_writes(self):
        before = self.snapshot()
        for names in (["flex", "flex"], "flex", [None], [], ["foreign"]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                jobs.plan(names, self.project, self.calibration, self.report)
        self.assertEqual(self.snapshot(), before)

    def test_changed_inputs_are_refused_without_output_or_native_session(self):
        for changed in (self.report, self.calibration, self.calibration.with_name("frame.jbeam"), self.source / "mesh.dae"):
            original = changed.read_bytes()
            verified = self.verified()
            changed.write_bytes(original + b" ")
            before = self.snapshot()
            with patch.object(jobs, "DriveSession") as session:
                with self.assertRaises(ValueError): jobs.run(verified, self.project, self.root / "output")
                session.assert_not_called()
            self.assertEqual(self.snapshot(), before)
            self.assertFalse((self.root / "output").exists())
            changed.write_bytes(original)

    def test_change_during_freeze_is_refused_before_any_output_is_created(self):
        verified = self.verified()
        original_copy = jobs.shutil.copyfile
        def replaced_source(source, destination):
            if Path(source) == self.source / "mesh.dae":
                Path(source).write_bytes(b"concurrent external edit")
            return original_copy(source, destination)
        with patch.object(jobs.shutil, "copyfile", side_effect=replaced_source), patch.object(jobs, "DriveSession") as session:
            with self.assertRaisesRegex(ValueError, "Fixture input changed"):
                jobs.run(verified, self.project, self.root / "output")
            session.assert_not_called()
        self.assertFalse((self.root / "output").exists())
        self.assertFalse(self.project.userpath.exists())

    def test_existing_results_cannot_be_overwritten_by_a_new_run(self):
        output = self.root / "output"
        output.mkdir()
        (output / "fixture-result.json").write_bytes(b"previous reviewed evidence")
        before = self.snapshot()
        with patch.object(jobs, "DriveSession") as session:
            with self.assertRaises(FileExistsError): jobs.run(self.verified(), self.project, output)
            session.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def recording(self, project, test, parameters, *, session, **options):
        folder = project.runs / test.name
        folder.mkdir(parents=True)
        build_candidate(project, folder, parameters, test)
        attempt = folder / "attempt-0"
        attempt.mkdir()
        schedule = asdict(test)
        schedule["load_vectors"] = test.resolved_load_vectors()
        job = dict(id=folder.name + "-0", session_id=session.id, scenario=schedule, expected_nodes=4, expected_beams=3)
        write_json(folder / "job-0.json", job)
        write_json(folder / "telemetry_location.json", dict(directory="attempt-0"))
        write_json(attempt / "completion.json", dict(status="completed", job_id=job["id"], session_id=session.id,
                   trajectory_samples=2, physics_steps=1, simulated_seconds=test.duration))
        for name, count in (("nodes", 8), ("beams", 6), ("loads", 2), ("probes", len(test.load_nodes))):
            (attempt / (name + ".csv")).write_text("column\n" + "0\n" * count)
        row = RunResult(folder.name, str(folder), "completed", test.name, parameters.name, metrics=dict(
            spring_relative_error=0, measured_mass_kg=10, broken_beams=0, max_rest_length_change_m=0,
            mesh_load_valid=True, hold_settled=True, held_deflection_m=.1,
            position_velocity_consistent=True, applied_force_consistent=True))
        write_json(folder / "result.json", asdict(row))
        return row

    def test_historical_pair_executes_from_frozen_inputs_without_copying_the_study(self):
        for location in (False, True):
            cal, report = self.candidate("frozen-legacy-" + str(location), legacy=True,
                                         study_with_candidate=location)
            before = self.snapshot()
            with patch.object(jobs, "DriveSession") as native, \
                    patch.object(jobs, "run_test", side_effect=self.recording):
                native.return_value.__enter__.return_value = SimpleNamespace(id="fixture-session")
                result = jobs.run(jobs.VerifiedFixturePlan(["flex"], self.project, cal, report),
                                  self.project, self.root / ("frozen-output-" + str(location)))
            receipt = json.loads(result.read_bytes())["receipts"][0]
            self.assertTrue(receipt["recordingCompleted"])
            self.assertTrue(receipt["screenPassed"])
            self.assertEqual(receipt["qualificationStatus"], "not_qualified")
            for path, contents in before.items():
                self.assertEqual((self.root / path).read_bytes(), contents)

    def test_historical_study_changed_during_freeze_is_refused_before_output(self):
        cal, report = self.candidate("changing-legacy", legacy=True)
        study = cal.parent.parent / "calibration-study.json"
        verified = jobs.VerifiedFixturePlan(["flex"], self.project, cal, report)
        copyfile = jobs.shutil.copyfile
        def changed_study(source, destination):
            result = copyfile(source, destination)
            if Path(source) == report:
                write_json(study, {"candidates": {}})
            return result
        with patch.object(jobs.shutil, "copyfile", side_effect=changed_study), \
                patch.object(jobs, "DriveSession") as native:
            with self.assertRaisesRegex(ValueError, "original pinned calibration study"):
                jobs.run(verified, self.project, self.root / "changed-study-output")
            native.assert_not_called()
        self.assertFalse((self.root / "changed-study-output").exists())
        self.assertFalse(self.project.userpath.exists())

    def test_cli_saved_plan_reaches_owner_and_records_only_screen_credit(self):
        saved = self.root / "plan.json"
        argv = ["fixture_jobs", "fixture.plan", "--source", str(self.source), "--calibration", str(self.calibration),
                "--report", str(self.report), "--scenario", "flex", "--scenario", "torsion"]
        with patch.object(sys, "argv", argv): write_json(saved, jobs.main())
        argv = ["fixture_jobs", "fixture.run", "--source", str(self.source), "--calibration", str(self.calibration),
                "--report", str(self.report), "--plan", str(saved), "--output", str(self.root / "output"),
                "--profile", str(self.project.userpath), "--game", str(self.project.game)]
        with patch.object(sys, "argv", argv), patch.object(jobs, "DriveSession") as native, \
                patch.object(jobs, "run_test", side_effect=self.recording) as run:
            native.return_value.__enter__.return_value = SimpleNamespace(id="fixture-session")
            receipt = json.loads(Path(jobs.main()["receipt"]).read_bytes())
        self.assertEqual(run.call_count, 2)
        self.assertTrue(all(row["screenPassed"] is True and row["recordingCompleted"] is True for row in receipt["receipts"]))
        self.assertTrue(all(row["qualificationStatus"] == "not_qualified" for row in receipt["receipts"]))

    def test_failed_runtime_does_not_claim_recording_completion(self):
        def failed(*args, **kwargs):
            row = self.recording(*args, **kwargs)
            row.status = "failed"
            row.failure_reason = "runtime exited"
            folder = Path(row.path)
            completion = json.loads((folder / "attempt-0/completion.json").read_bytes())
            completion["status"] = "failed"
            write_json(folder / "attempt-0/completion.json", completion)
            write_json(folder / "result.json", asdict(row))
            return row
        with patch.object(jobs, "DriveSession") as native, patch.object(jobs, "run_test", side_effect=failed):
            native.return_value.__enter__.return_value = SimpleNamespace(id="fixture-session")
            result = jobs.run(jobs.VerifiedFixturePlan(["spring"], self.project), self.project, self.root / "output")
        receipt = json.loads(result.read_bytes())["receipts"][0]
        self.assertFalse(receipt["recordingCompleted"])
        self.assertFalse(receipt["screenPassed"])

    def test_mismatched_runtime_or_scores_cannot_publish_success(self):
        for change in ("session", "schedule", "score", "scenario", "calibration"):
            output = self.root / change
            def mismatched(*args, **kwargs):
                row = self.recording(*args, **kwargs)
                folder = Path(row.path)
                if change in ("session", "schedule"):
                    job = json.loads((folder / "job-0.json").read_bytes())
                    if change == "session": job["session_id"] = "another-session"
                    else: job["scenario"]["force_n"] = 1.
                    write_json(folder / "job-0.json", job)
                elif change == "score": row.metrics["measured_mass_kg"] = 100.
                elif change == "scenario": row.scenario = "spring"
                else: (folder / "calibration.json").write_bytes(b"another candidate")
                return row
            with patch.object(jobs, "DriveSession") as native, patch.object(jobs, "run_test", side_effect=mismatched):
                native.return_value.__enter__.return_value = SimpleNamespace(id="fixture-session")
                with self.assertRaises(ValueError): jobs.run(self.verified(["flex"]), self.project, output)
            self.assertFalse((output / "fixture-result.json").exists())


if __name__ == "__main__":
    unittest.main()
