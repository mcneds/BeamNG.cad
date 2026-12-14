"""Exercise the saved-file comparison for companion-opening observations.

These are synthetic reducer inputs. Actual SolidWorks activation remains the
separate CompanionOpeningCheck native fixture; compiled saved-link checks run
in Test-CompanionState.ps1 on Windows.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.api_campaign.check_companion_open import check, pin, read
from tools.api_campaign.prepare_companion_open import prepare


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class CompanionOpeningEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="linked companion ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        archive = self.root / "archive"
        projects = {}
        for role, name in (("source", "source"), ("previous", "working/previous/copy"),
                           ("current", "working/current/copy")):
            document = archive / (name + ".SLDASM")
            document.parent.mkdir(parents=True, exist_ok=True)
            document.write_text("Synthetic " + role + " CAD placeholder; never opened")
            project = Path(str(document) + ".beamng-project.json")
            save(project, dict(Version=3, SourceDocument=str(document),
                               Identity=dict(id=("a" if role == "source" else "b") * 32,
                                             namespace="fixture_vehicle")))
            save(Path(str(project) + ".profile.json"), dict(Name=role, Configuration="CAD frame"))
            projects[role] = project
        receipt = archive / "working/working-assembly.json"
        previous = dict(Format="beamng-association-assembly", Version=5, Status="completed",
                        SourceProject=str(projects["source"]),
                        SourceDocument=read(projects["source"])["SourceDocument"],
                        Assembly=read(projects["previous"])["SourceDocument"],
                        Project=str(projects["previous"]), PreviousAssembly=None)
        current = dict(previous, Assembly=read(projects["current"])["SourceDocument"],
                       Project=str(projects["current"]), PreviousAssembly=previous["Assembly"])
        save(receipt, current)
        save(Path(current["Assembly"]).parent / "previous-working-assembly.json", previous)
        for project in projects.values():
            save(Path(str(project) + ".companion.json"),
                 dict(Format="beamng-companion-link", Receipt=str(receipt), SourceProject=str(projects["source"])))
        self.archive = archive
        self.archive_receipt = receipt
        self.before = {path: pin(path) for path in archive.rglob("*") if path.is_file()}
        self.fixture_root = self.root / "relocated"
        prepare(receipt, self.fixture_root)
        self.fixture = read(self.fixture_root / "fixture.json")
        current = read(Path(self.fixture["receipt"]))
        target = Path(self.fixture["target"])
        working_file = Path(current["Assembly"])
        fixture_files = [working_file, working_file.parent / "previous-working-assembly.json",
                         Path(self.fixture["receipt"]), Path(str(target) + ".profile.json")]
        for key in ("source", "earlier", "target"):
            fixture_files.extend((Path(self.fixture[key]), Path(self.fixture[key] + ".companion.json")))
        saved = read(target)
        binary = self.root / "bin"
        binary.mkdir()
        (binary / "beamng.cad.dll").write_text("Synthetic build identity, never executed")
        self.runs = []
        for mode, roles in (("source-button", ("source",)), ("previous-button", ("previous",)),
                            ("api", ("source", "previous"))):
            run = self.root / mode
            run.mkdir()
            save(run / "fixture.json", self.fixture)
            (run / "branch-bin.txt").write_text(str(binary), encoding="utf-8")
            results = {}
            for role in roles:
                requested = Path(self.fixture["source" if role == "source" else "earlier"])
                results[role] = dict(
                    Version=1, Operation="companion.openLinked", Association=role,
                    RequestProject=str(requested), RequestProjectSha256=pin(requested),
                    ReceiptPath=self.fixture["receipt"], ReceiptSha256=pin(Path(self.fixture["receipt"])),
                    SourceProject=current["SourceProject"], SourceDocument=current["SourceDocument"],
                    ActiveAssembly=saved["SourceDocument"], ActiveConfiguration="Default",
                    WorkingProject=dict(Version=1, Operation="project.openSaved", Selection="explicit",
                                        SourceDocument=saved["SourceDocument"],
                                        VehicleNamespace="fixture_vehicle", ProfileSource="saved", ProfileName="current",
                                        ProfilePath=str(target)+".profile.json", ProfileConfiguration="CAD frame",
                                        ProjectPath=str(target), ProjectId=saved["Identity"]["id"],
                                        ProjectSha256=pin(target), ProfileSha256=pin(Path(str(target)+".profile.json"))))
            save(run / "opened-companion.json", dict(
                mode=mode, runtime="synthetic reducer fixture", results=results,
                native={role: saved["SourceDocument"] for role in roles},
                configurations={role: "Default" for role in roles},
                inputs={str(path): pin(path) for path in fixture_files},
                addInSha256=pin(binary / "beamng.cad.dll"), archiveSha256=self.fixture["archiveSha256"],
                preserved=10, guards=["stale_receipt", "unrelated_link"] if mode == "api" else []))
            self.runs.append(run)

    def test_comparison_resolves_relocated_files_and_preserves_the_archive(self):
        result = check(*self.runs)
        self.assertEqual(result["observations"]["api"]["previous"]["assembly"],
                         pin(Path(read(Path(self.fixture["target"]))["SourceDocument"])))
        self.assertEqual(self.before, {path: pin(path) for path in self.archive.rglob("*") if path.is_file()})

    def test_duplicate_observation_names_cannot_hide_conflicting_values(self):
        path = self.runs[2] / "opened-companion.json"
        raw = path.read_text(encoding="utf-8")
        for name in ("guards", "native", "ActiveAssembly"):
            with self.subTest(field=name):
                key = json.dumps(name) + ":"
                self.assertIn(key, raw)
                path.write_text(raw.replace(key, key + "false," + key, 1), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    check(*self.runs)

    def test_run_names_must_identify_three_distinct_receipts(self):
        runs = []
        for run in self.runs:
            destination = self.root / (run.name + "-parent") / "run"
            destination.parent.mkdir()
            runs.append(run.rename(destination))
        with self.assertRaisesRegex(ValueError, "distinct"):
            check(*runs)

    def test_guard_observations_belong_to_the_api_and_must_each_pass_once(self):
        for run in self.runs:
            path = run / "opened-companion.json"
            original = path.read_bytes()
            required = ["stale_receipt", "unrelated_link"]
            invalid = [None, dict.fromkeys(required, False), required + required, required[:1]]
            invalid.append([] if run == self.runs[-1] else required)
            for guards in invalid:
                with self.subTest(run=run.name, guards=guards):
                    save(path, dict(json.loads(original), guards=guards))
                    with self.assertRaisesRegex(ValueError, "rejection"):
                        check(*self.runs)
            path.write_bytes(original)

    def test_both_receipt_versions_require_integer_one(self):
        path = self.runs[-1] / "opened-companion.json"
        original = path.read_bytes()
        for nested in (False, True):
            for version in (True, 1.0, "1", 2, None):
                with self.subTest(nested=nested, version=version):
                    data = json.loads(original)
                    row = data["results"]["source"]
                    receipt = row["WorkingProject"] if nested else row
                    receipt["Version"] = version
                    save(path, data)
                    with self.assertRaisesRegex(ValueError, "version"):
                        check(*self.runs)

    def test_runtime_must_be_a_nonblank_string_even_when_all_callers_agree(self):
        for runtime in (" ", True, 31.2):
            with self.subTest(runtime=runtime):
                for run in self.runs:
                    path = run / "opened-companion.json"
                    save(path, dict(read(path), runtime=runtime))
                with self.assertRaisesRegex(ValueError, "runtime"):
                    check(*self.runs)

    def test_observation_maps_have_exactly_the_requested_roles(self):
        path = self.runs[0] / "opened-companion.json"
        original = path.read_bytes()
        for field in ("results", "native", "configurations"):
            observed = json.loads(original)[field]["source"]
            for value in (None, ["source"], {}, {"source": observed, "previous": observed}):
                with self.subTest(field=field, value=value):
                    data = json.loads(original)
                    data[field] = value
                    save(path, data)
                    with self.assertRaisesRegex(ValueError, "roles"):
                        check(*self.runs)

    def test_previous_button_cannot_report_its_old_assembly_as_current(self):
        path = self.runs[1] / "opened-companion.json"
        data = read(path)
        earlier = read(Path(self.fixture["earlier"]))["SourceDocument"]
        data["results"]["previous"]["ActiveAssembly"] = earlier
        data["native"]["previous"] = earlier
        save(path, data)
        with self.assertRaisesRegex(ValueError, "activated CAD"):
            check(*self.runs)

    def test_matching_receipts_cannot_override_the_native_configuration(self):
        for run in self.runs:
            path = run / "opened-companion.json"
            data = read(path)
            for row in data["results"].values():
                row["ActiveConfiguration"] = "CAD frame"
            save(path, data)
        with self.assertRaisesRegex(ValueError, "activated CAD"):
            check(*self.runs)

    def test_matching_loading_placeholders_are_not_active_configurations(self):
        for run in self.runs:
            path = run / "opened-companion.json"
            data = read(path)
            for role, row in data["results"].items():
                row["ActiveConfiguration"] = data["configurations"][role] = "??Config??"
            save(path, data)
        with self.assertRaisesRegex(ValueError, "activated CAD"):
            check(*self.runs)

    def test_both_routes_must_activate_the_same_configuration(self):
        for run in self.runs[1:]:
            path = run / "opened-companion.json"
            data = read(path)
            data["results"]["previous"]["ActiveConfiguration"] = "Alternate"
            data["configurations"]["previous"] = "Alternate"
            save(path, data)
        with self.assertRaisesRegex(ValueError, "different configurations"):
            check(*self.runs)

    def test_nested_saved_project_receipt_must_match_the_actual_working_copy(self):
        path = self.runs[2] / "opened-companion.json"
        original = path.read_bytes()
        for field, value in (("VehicleNamespace", "other"), ("ProfileConfiguration", "Default"),
                             ("ProfilePath", self.fixture["source"] + ".profile.json"), ("ProfileSource", "defaults")):
            with self.subTest(field=field):
                data = json.loads(original)
                data["results"]["source"]["WorkingProject"][field] = value
                save(path, data)
                with self.assertRaisesRegex(ValueError, "profile differs"):
                    check(*self.runs)

    def test_each_run_must_preserve_the_same_previous_receipt_and_links(self):
        for run in self.runs:
            path = run / "opened-companion.json"
            original = path.read_bytes()
            for name in json.loads(original)["inputs"]:
                with self.subTest(run=run.name, file=name):
                    data = json.loads(original)
                    data["inputs"][name] = "0" * 64
                    save(path, data)
                    with self.assertRaisesRegex(ValueError, "saved inputs differ"):
                        check(*self.runs)
            path.write_bytes(original)

    def test_input_count_and_paths_cannot_be_coerced(self):
        path = self.runs[-1] / "opened-companion.json"
        original = read(path)
        inputs = original["inputs"]
        first = Path(next(iter(inputs)))
        alias = str(first.parent) + "/./" + first.name
        for change in (dict(preserved=10.0), dict(inputs=None),
                       dict(inputs={**inputs, alias: inputs[str(first)]})):
            with self.subTest(field=next(iter(change))):
                save(path, dict(original, **change))
                with self.assertRaisesRegex(ValueError, "saved inputs differ"):
                    check(*self.runs)

    def test_invalid_history_is_rejected_before_comparing_hashes(self):
        current = read(Path(self.fixture["receipt"]))
        history = Path(current["Assembly"]).parent / "previous-working-assembly.json"
        original = history.read_bytes()
        for field, value, error in (("SourceDocument", current["Assembly"], "revisions disagree"),
                                    ("Format", "other", "completed supported"),
                                    ("Status", "failed", "completed supported"),
                                    ("Version", 99, "completed supported")):
            with self.subTest(field=field):
                save(history, {**json.loads(original), field: value})
                with self.assertRaisesRegex(ValueError, error):
                    check(*self.runs)

    def test_each_companion_link_must_still_point_to_the_reviewed_family(self):
        for key in ("source", "earlier", "target"):
            path = Path(self.fixture[key] + ".companion.json")
            original = path.read_bytes()
            with self.subTest(key=key):
                save(path, dict(read(path), Receipt=str(self.archive_receipt)))
                with self.assertRaisesRegex(ValueError, "selected family"):
                    check(*self.runs)
            path.write_bytes(original)

    def test_replaced_assembly_cannot_inherit_prior_observations(self):
        assembly = Path(read(Path(self.fixture["target"]))["SourceDocument"])
        assembly.write_text("Changed after activation")
        with self.assertRaisesRegex(ValueError, "saved inputs differ"):
            check(*self.runs)

    def test_changed_profile_invalidates_the_observation(self):
        profile = Path(self.fixture["target"] + ".profile.json")
        data = read(profile)
        data["Name"] = "Changed after observation"
        save(profile, data)
        with self.assertRaisesRegex(ValueError, "saved inputs differ"):
            check(*self.runs)

    def test_callers_must_use_the_same_actual_build(self):
        different = self.root / "other-bin"
        different.mkdir()
        (different / "beamng.cad.dll").write_text("A different synthetic build identity")
        run = self.runs[1]
        (run / "branch-bin.txt").write_text(str(different), encoding="utf-8")
        path = run / "opened-companion.json"
        data = read(path)
        data["addInSha256"] = pin(different / "beamng.cad.dll")
        save(path, data)
        with self.assertRaisesRegex(ValueError, "unexpected caller"):
            check(*self.runs)

    def test_relocation_rejects_an_existing_destination(self):
        with self.assertRaises(FileExistsError):
            prepare(self.archive_receipt, self.fixture_root)
        self.assertEqual(self.before, {path: pin(path) for path in self.archive.rglob("*") if path.is_file()})

    def test_relocation_rejects_a_mismatched_previous_revision_before_creating_output(self):
        data = read(self.archive_receipt)
        data["PreviousAssembly"] = data["Assembly"]
        save(self.archive_receipt, data)
        destination = self.root / "refused"
        with self.assertRaisesRegex(ValueError, "genuine archived previous revision"):
            prepare(self.archive_receipt, destination)
        self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
