import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dependencies/cad-calibration/Test Harness"))
from frame_harness import models


class HarnessStorageTests(unittest.TestCase):
    def test_new_projects_follow_each_run_in_one_process(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("first", "second"):
                run = root / name
                with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(run)):
                    project = models.HarnessProject()
                self.assertEqual(project.userpath, run / "profile")
                self.assertEqual(project.runs, run / "results")
                self.assertFalse(run.exists())

    def test_run_defaults_take_precedence_over_development_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp) / "run"
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(run)), patch.object(
                    models, "development_root", side_effect=AssertionError("Unexpected fallback")):
                project = models.HarnessProject()
            self.assertEqual(project.userpath, run / "profile")
            self.assertEqual(project.runs, run / "results")

    def test_explicit_paths_override_environment_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=str(root / "run")):
                project = models.HarnessProject(userpath=root / "chosen-profile", runs=root / "chosen-results")
            self.assertEqual(project.userpath, root / "chosen-profile")
            self.assertEqual(project.runs, root / "chosen-results")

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

    def test_development_defaults_without_an_active_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.dict(os.environ, BEAMNG_CAD_RUN_ROOT=""), patch.object(
                    models, "development_root", return_value=root):
                project = models.HarnessProject()
            self.assertEqual(project.userpath, root / "profiles" / "drive")
            self.assertEqual(project.runs, root / "runs")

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


if __name__ == "__main__":
    unittest.main()
