import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dependencies/cad-calibration/Test Harness'))
from frame_harness import models, storage, vehicle


class HarnessStorageTests(unittest.TestCase):
    def test_defaults_follow_each_run_and_explicit_profiles_win(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ('first', 'second'):
                run = root / name
                with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(run)):
                    project = models.HarnessProject()
                    self.assertEqual(project.userpath, run / 'profile')
                    self.assertEqual(project.runs, run / 'results')
                    chosen = models.HarnessProject(userpath=root, runs=root / 'chosen-results')
                    self.assertEqual(chosen.userpath, root)
                    self.assertEqual(chosen.runs, root / 'chosen-results')
                    self.assertFalse(run.exists())
                    self.assertFalse(chosen.runs.exists())
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=''), patch.object(models, 'development_root', return_value=root):
                project = models.HarnessProject()
                self.assertEqual(project.userpath, root / 'profiles/drive')
                self.assertEqual(project.runs, root / 'runs')

    def test_rejected_evidence_destination_leaves_no_partial_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = models.HarnessProject(userpath=root / 'profile')
            evidence = root / 'evidence'
            with patch.object(vehicle, 'intake', return_value=({}, root)), patch.object(
                    vehicle, 'check_development_paths', side_effect=ValueError('invalid volume')) as check:
                with self.assertRaisesRegex(ValueError, 'invalid volume'):
                    vehicle.run_vehicle(root / 'manifest.json', project=project, evidence_root=evidence)
            profile, attempt = check.call_args.args
            self.assertEqual(profile, project.userpath)
            self.assertEqual(attempt.parent, evidence)
            self.assertFalse(evidence.exists())

    def test_acceptance_cancelled_before_recording_creates_no_evidence_or_session(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = models.HarnessProject(userpath=root / 'profile', runs=root / 'runs')
            evidence = root / 'evidence'
            cancelled = threading.Event()
            cancelled.set()
            with patch('frame_harness.session.DriveSession') as session, \
                    patch.object(vehicle, 'run_vehicle') as record:
                result = vehicle.run_acceptance(root / 'missing-manifest.json', project=project,
                                                evidence_root=evidence, cancel=cancelled)
            self.assertEqual(result['recording_status'], 'cancelled')
            self.assertEqual(result['qualification_status'], 'not_qualified')
            self.assertEqual(result['completed_runs'], 0)
            self.assertEqual(result['runs'], [])
            session.assert_not_called()
            record.assert_not_called()
            self.assertFalse(evidence.exists())
            self.assertFalse(project.userpath.exists())

    def test_acceptance_rejects_unavailable_storage_before_creating_evidence_or_session(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = models.HarnessProject(userpath=root / 'profile', runs=root / 'runs')
            manifest = root / 'manifest.json'
            manifest.write_bytes(b'{}')
            evidence = root / 'evidence'
            with patch.dict(os.environ, BEAMNG_CAD_CANCEL=''), \
                    patch.object(storage, 'development_root', return_value=root / 'unavailable'), \
                    patch('frame_harness.session.DriveSession') as session, \
                    patch.object(vehicle, 'run_vehicle') as record:
                with self.assertRaisesRegex(RuntimeError, 'Development storage is unavailable'):
                    vehicle.run_acceptance(manifest, project=project, evidence_root=evidence)
            session.assert_not_called()
            record.assert_not_called()
            self.assertFalse(evidence.exists())
            self.assertFalse(project.userpath.exists())
            self.assertEqual(manifest.read_bytes(), b'{}')

    def test_run_defaults_take_precedence_over_development_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp) / "run"
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(run)), patch.object(
                    models, "development_root", side_effect=AssertionError("Unexpected fallback")):
                project = models.HarnessProject()
            self.assertEqual(project.userpath, run / "profile")
            self.assertEqual(project.runs, run / "results")

    def test_saved_paths_override_run_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            config = root / "project.local.json"
            config.write_text(json.dumps({"userpath": "saved-profile", "runs": str(root / "saved-results")}))
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(root / "run")):
                project = models.HarnessProject.load(config)
            self.assertEqual(project.userpath, root / "saved-profile")
            self.assertEqual(project.runs, root / "saved-results")

    def test_unspecified_saved_path_uses_current_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            config = root / "project.local.json"
            config.write_text(json.dumps({"userpath": "saved-profile"}))
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(root / "run")):
                project = models.HarnessProject.load(config)
            self.assertEqual(project.userpath, root / "saved-profile")
            self.assertEqual(project.runs, root / "run" / "results")

    def test_unconfigured_defaults_preserve_existing_locations(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.dict(os.environ, {}, clear=True), patch.object(models, "development_root", return_value=None):
                for name in ("first-local", "second-local"):
                    with patch.dict(os.environ, LOCALAPPDATA=str(root / name)):
                        project = models.HarnessProject()
                    self.assertEqual(project.userpath, root / name / "BeamNGCadHarness" / "drive")
                    self.assertEqual(project.runs, models.ROOT / "runs")
                project = models.HarnessProject()
                self.assertEqual(project.userpath, models.ROOT / "BeamNGCadHarness" / "drive")
                self.assertEqual(project.runs, models.ROOT / "runs")
