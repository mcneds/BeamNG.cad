"""Check action evidence against real synthetic package and installation files.

WinForms interaction is exercised by Test-DeliveryInspection.ps1 on Windows;
these fixtures verify that its independent reducer rejects inconsistent facts.
"""
import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.api_campaign.check_delivery_inspection import check_actions, digest, prepare, read, save
from test_static_frame import pipeline


class DeliveryActionEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="delivery actions ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "fixture"
        with contextlib.redirect_stdout(io.StringIO()):
            prepare(self.root)
        self.actions = self.root / "actions"
        self.mods = self.actions / "mods"
        self.mods.mkdir(parents=True)
        game = self.actions / "game"
        game.mkdir()
        (game / "BeamNG.drive.exe").write_text("Synthetic installer marker, never executed")
        self.project_path = self.actions / "project.json"
        self.profile_path = self.actions / "project.json.profile.json"
        project = read(self.root / "B.selection.json")
        profile = read(self.root / "B.profile.json")
        profile["Name"] = "Applied while inputs disabled"
        save(self.project_path, project)
        save(self.profile_path, profile)
        self.installed = self.mods / (project["Identity"]["namespace"] + ".zip")
        shutil.copyfile(self.root / "mods" / self.installed.name, self.installed)
        output = self.actions / "builds" / "metadata-revision"
        with contextlib.redirect_stdout(io.StringIO()):
            record = pipeline.customize(self.root / "B/static_frame_build.json", self.profile_path,
                                        output, self.project_path)
        self.receipt = output / "static_frame_build.json"
        project["LastBuildReceipt"] = str(self.receipt)
        save(self.project_path, project)
        pipeline.install(self.receipt, game, self.mods)
        self.observed = dict(actions=dict(
            appliedSelected=str(self.receipt), installedSelected=str(self.receipt), rejectedSelected=str(self.receipt),
            archiveSha256=digest(output / record["zip_file"]), installedSha256=digest(self.installed),
            projectSha256=digest(self.project_path), profileSha256=digest(self.profile_path),
            disabledEntries=3, buttonsDisabled=True, missingBuildRejected=True,
            preservedFiles=sum(path.is_file() for path in self.actions.rglob("*"))))

    def test_accepts_completed_actions_against_their_saved_artifacts(self):
        result = check_actions(self.root, self.observed)
        self.assertEqual(result["archiveSha256"], digest(self.installed))
        self.assertEqual(result["disabledEntries"], 3)

    def test_rejects_unobserved_busy_state_or_changed_selection(self):
        for key, value in (("disabledEntries", 0), ("buttonsDisabled", False),
                           ("missingBuildRejected", False),
                           ("rejectedSelected", str(self.root / "B/static_frame_build.json"))):
            with self.subTest(field=key):
                changed = json.loads(json.dumps(self.observed))
                changed["actions"][key] = value
                with self.assertRaises(ValueError):
                    check_actions(self.root, changed)

    def test_rejects_an_older_installed_archive_even_when_its_reported_hash_is_updated(self):
        shutil.copyfile(self.root / "mods" / self.installed.name, self.installed)
        self.observed["actions"]["installedSha256"] = digest(self.installed)
        with self.assertRaises(ValueError):
            check_actions(self.root, self.observed)


if __name__ == "__main__":
    unittest.main()
