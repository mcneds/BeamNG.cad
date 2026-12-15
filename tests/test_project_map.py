"""Exercise project-map validation, classification, generated docs and packaging guards."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import project_map

spec = importlib.util.spec_from_file_location("check_project_map", ROOT / "tools/check-project-map.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
sys.path.remove(str(ROOT / "tools"))


def rule(path, role="add-in", responsibility="Fixture responsibility", **extra):
    return dict(path=path, role=role, responsibility=responsibility, **extra)


class ProjectMapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        shutil.copyfile(ROOT / "project-map.schema.json", self.root / "project-map.schema.json")
        self.document = {
            "$schema": "./project-map.schema.json",
            "schemaVersion": 1,
            "rules": [
                rule(checker.PIPELINE),
                rule(checker.PIPELINE + "source_only.py", "test"),
                rule(checker.HARNESS + "frame_harness/"),
                rule(checker.WIZARD + "vehicle_wizard/"),
                rule(checker.REFERENCE),
                rule("tools/", "test"),
            ],
        }
        self.paths = [
            checker.PIPELINE + "worker.py",
            checker.PIPELINE + "settings.json",
            checker.PIPELINE + "runtime.lua",
            checker.PIPELINE + "source_only.py",
            checker.PIPELINE + "notes.txt",
            checker.HARNESS + "frame_harness/__init__.py",
            checker.HARNESS + "frame_harness/main.lua",
            checker.HARNESS + "frame_harness/replay.html",
            checker.HARNESS + "frame_harness/example.html",
            checker.HARNESS + "frame_harness/README.md",
            checker.WIZARD + "vehicle_wizard/core.py",
            checker.WIZARD + "vehicle_wizard/data.json",
            checker.REFERENCE,
            "tools/check.py",
        ]
        self.entries = ["FramePipeline/worker.py", "FramePipeline/settings.json", "FramePipeline/runtime.lua"]
        self.write_document()
        self.write_inventory(self.entries)
        self.refresh_reference()

    def write_document(self, document=None):
        (self.root / "project-map.json").write_text(
            json.dumps(self.document if document is None else document, indent=2) + "\n", encoding="utf-8"
        )

    def write_inventory(self, entries):
        project = ET.Element("Project")
        group = ET.SubElement(project, "ItemGroup")
        for entry in entries:
            ET.SubElement(group, "CadRuntimeFile", Include=entry)
        target = self.root / "beamng.cad/RuntimeFiles.props"
        target.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(project).write(target, encoding="utf-8")

    def refresh_reference(self):
        model = project_map.load_project_map(self.root)
        (self.root / "PROJECT_MAP.md").write_bytes(project_map.render_markdown(model).encode("utf-8"))

    def test_schema_rejects_invalid_shapes_and_unknown_fields(self):
        mutations = [
            lambda d: d.pop("schemaVersion"),
            lambda d: d.update(schemaVersion=2),
            lambda d: d.update(schemaVersion=True),
            lambda d: d.update(unrecognized=True),
            lambda d: d.update(rules=[]),
            lambda d: d.update(rules="not a list"),
            lambda d: d["rules"][0].update(role="unknown"),
            lambda d: d["rules"][0].pop("responsibility"),
            lambda d: d["rules"][0].update(responsibility="  "),
            lambda d: d["rules"][0].update(unrecognized=True),
            lambda d: d["rules"][0].update(path=12),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(case=index):
                document = copy.deepcopy(self.document)
                mutate(document)
                self.write_document(document)
                with self.assertRaises(ValueError):
                    project_map.load_project_map(self.root)

    def test_schema_is_applied_from_the_committed_file(self):
        schema_path = self.root / "project-map.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema["required"].append("additionalRequiredFixtureField")
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        with self.assertRaises(ValueError):
            project_map.load_project_map(self.root)

    def test_external_schema_references_are_refused_offline(self):
        schema_path = self.root / "project-map.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema["properties"]["rules"] = {"$ref": "https://example.invalid/unavailable-schema.json"}
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            project_map.load_project_map(self.root)

    def test_duplicate_object_keys_and_rules_are_rejected(self):
        original = (self.root / "project-map.json").read_text(encoding="utf-8")
        for fragment, duplicate in [
            ('"schemaVersion": 1', '"schemaVersion": 1, "schemaVersion": 1'),
            ('"role": "add-in"', '"role": "add-in", "role": "test"'),
        ]:
            with self.subTest(fragment=fragment):
                (self.root / "project-map.json").write_text(original.replace(fragment, duplicate, 1), encoding="utf-8")
                with self.assertRaises(ValueError):
                    project_map.load_project_map(self.root)
        document = copy.deepcopy(self.document)
        document["rules"].append(rule(checker.PIPELINE, "test"))
        self.write_document(document)
        with self.assertRaises(ValueError):
            project_map.load_project_map(self.root)

    def test_invalid_relative_paths_are_rejected(self):
        for path in ("", "/absolute", "../outside", "a/../file", "./file", "a/./file",
                     "a//file", "a\\file", "C:/file", "a/*", "a/?", "a/[x]", "a\nfile"):
            with self.subTest(path=path):
                document = copy.deepcopy(self.document)
                document["rules"][0]["path"] = path
                self.write_document(document)
                with self.assertRaises(ValueError):
                    project_map.load_project_map(self.root)

    def test_longest_match_is_order_independent_and_respects_directory_boundaries(self):
        self.document["rules"] = [rule("src/"), rule("src/nested/", "handbook"),
                                  rule("src/nested/exact.py", "test"), rule("root.txt", "build")]
        expected = {"src/file.py": "add-in", "src/nested/page.md": "handbook",
                    "src/nested/exact.py": "test", "src/nestedness.py": "add-in",
                    "src2/file.py": None, "SRC/file.py": None,
                    "root.txt": "build", "root.txt/child": None}
        for _ in range(2):
            self.write_document()
            self.assertEqual(expected, project_map.load_project_map(self.root).roles_for(expected))
            self.document["rules"].reverse()

    def test_unclassified_tracked_path_is_an_error(self):
        _, _, errors = checker.check_project(self.root, self.paths + ["unregistered.txt"])
        self.assertEqual(["Register this path in project-map.json: unregistered.txt"], errors)

    def test_runtime_inventory_preserves_vendored_destinations_and_source_only_exclusions(self):
        roles, expected, errors = checker.check_project(self.root, self.paths)
        self.assertFalse(errors)
        self.assertEqual(roles[checker.PIPELINE + "source_only.py"], "test")
        self.assertEqual(set(self.entries) | {
            "FramePipeline/calibration/Test Harness/examples/4130-reference.json",
            "FramePipeline/calibration/Test Harness/frame_harness/__init__.py",
            "FramePipeline/calibration/Test Harness/frame_harness/main.lua",
            "FramePipeline/calibration/Test Harness/frame_harness/replay.html",
            "FramePipeline/calibration/Vehicle Wizard/vehicle_wizard/core.py",
        }, expected)

    def test_runtime_registration_missing_extra_and_duplicate_entries(self):
        variants = [
            (self.entries[1:], "Add this file to RuntimeFiles.props: " + checker.PIPELINE + "worker.py"),
            (self.entries + ["FramePipeline/source_only.py"], "Remove this untracked or source-only entry"),
            (self.entries + ["FramePipeline/absent.py"], "Remove this untracked or source-only entry"),
            (self.entries + ["FramePipeline\\worker.py"], "RuntimeFiles.props has duplicate entries."),
        ]
        for entries, message in variants:
            with self.subTest(entries=entries):
                self.write_inventory(entries)
                _, _, errors = checker.check_project(self.root, self.paths)
                self.assertTrue(any(message in error for error in errors), errors)

    def test_packaged_reference_must_be_tracked_and_mapped_as_addin(self):
        for remove in (True, False):
            with self.subTest(remove=remove):
                paths = [path for path in self.paths if not remove or path != checker.REFERENCE]
                roles = project_map.load_project_map(self.root).roles_for(paths)
                if not remove:
                    roles[checker.REFERENCE] = "test"
                _, errors = checker.runtime_inventory(roles, self.root)
                self.assertEqual(["The packaged reference must be tracked and mapped as add-in: " + checker.REFERENCE], errors)

    def test_replay_template_is_required_even_when_removed_or_reclassified(self):
        template = checker.HARNESS + "frame_harness/replay.html"
        roles = project_map.load_project_map(self.root).roles_for(self.paths)
        for role in (None, "test"):
            with self.subTest(role=role):
                if role is None:
                    del roles[template]
                else:
                    roles[template] = role
                _, errors = checker.runtime_inventory(roles, self.root)
                self.assertEqual(["The replay template must be tracked and mapped as add-in: " + template], errors)

    def test_output_inventory_detects_missing_and_unexpected_files(self):
        _, expected, _ = checker.check_project(self.root, self.paths)
        output = self.root / "output"
        for path in expected:
            target = output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
        self.assertFalse(checker.check_project(self.root, self.paths, output)[2])
        (output / "FramePipeline/worker.py").unlink()
        (output / "FramePipeline/unregistered.py").touch()
        self.assertEqual([
            "Missing packaged file: FramePipeline/worker.py",
            "Unexpected packaged file: FramePipeline/unregistered.py",
        ], checker.check_project(self.root, self.paths, output)[2])

    def test_profiles_are_validated_without_changing_packaging_roles(self):
        before = checker.check_project(self.root, self.paths)[:2]
        self.document["verificationProfiles"] = {"offline": {"description": "Future offline checks"}}
        self.document["rules"][0]["verificationProfiles"] = ["offline"]
        self.write_document()
        self.refresh_reference()
        roles, expected, errors = checker.check_project(self.root, self.paths)
        self.assertEqual(before, (roles, expected))
        self.assertFalse(errors)
        matched = project_map.load_project_map(self.root).rules_for([checker.PIPELINE + "worker.py"])
        self.assertEqual(("offline",), matched[checker.PIPELINE + "worker.py"].verification_profiles)
        for profiles in (["unknown"], ["offline", "offline"], ["offline\n"]):
            with self.subTest(profiles=profiles):
                self.document["rules"][0]["verificationProfiles"] = profiles
                self.write_document()
                with self.assertRaises(ValueError):
                    project_map.load_project_map(self.root)

    def test_generated_reference_detects_missing_stale_and_wrong_line_endings(self):
        reference = self.root / "PROJECT_MAP.md"
        original = reference.read_bytes()
        for replacement in (None, original + b"stale\n", original.replace(b"\n", b"\r\n")):
            with self.subTest(replacement=replacement is None):
                if replacement is None:
                    reference.unlink()
                else:
                    reference.write_bytes(replacement)
                self.assertIn("PROJECT_MAP.md is out of date", "\n".join(checker.check_project(self.root, self.paths)[2]))
                self.refresh_reference()
                self.assertEqual(original, reference.read_bytes())
                self.assertFalse(checker.check_project(self.root, self.paths)[2])

    def test_generator_is_deterministic_and_check_never_writes(self):
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("project_map.py", "generate-project-map.py"):
            shutil.copyfile(ROOT / "tools" / name, tools / name)
        command = [sys.executable, str(tools / "generate-project-map.py")]
        reference = self.root / "PROJECT_MAP.md"
        original = reference.read_bytes()
        reference.write_bytes(b"stale\n")
        checked = subprocess.run(command + ["--check"], capture_output=True, text=True)
        self.assertNotEqual(0, checked.returncode)
        self.assertEqual(b"stale\n", reference.read_bytes())
        for arguments in ([], [], ["--check"]):
            result = subprocess.run(command + arguments, capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual(original, reference.read_bytes())
        self.document["rules"].reverse()
        self.write_document()
        self.assertEqual(original.decode(), project_map.render_markdown(project_map.load_project_map(self.root)))

    def test_current_source_only_pipeline_exceptions_are_preserved(self):
        paths = [checker.PIPELINE + name + ".py" for name in (
            "ballast_optimization", "clutch_compliance", "joint_inference", "synthetic_clearance", "synthetic_vehicle"
        )]
        self.assertEqual(dict.fromkeys(paths, "test"), project_map.load_project_map().roles_for(paths))


if __name__ == "__main__":
    unittest.main()
