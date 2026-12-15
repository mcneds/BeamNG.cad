import ast
from pathlib import Path
import re
import runpy
import tempfile
import tokenize
import unittest
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
BUNDLED_PYTHON = (
    "beamng.cad/FramePipeline",
    "dependencies/cad-calibration/Test Harness/frame_harness",
    "dependencies/cad-calibration/Vehicle Wizard/vehicle_wizard",
)


class ArchitectureTests(unittest.TestCase):
    def test_session_actions_require_an_exact_compiled_inventory(self):
        audit = runpy.run_path(str(ROOT / "tools/campaigns/areas/architecture/audit.py"))
        entry = "Preparation.ShaftMeasurementEdit.Begin"
        parse = audit["session_actions"]
        self.assertEqual(parse(entry, None), ())
        self.assertEqual(parse(entry, "Commit"), ("Commit",))
        for invalid in ([], ["Capture", None], ["Capture", "Capture"], ["*"], False, {}):
            with self.assertRaises(ValueError):
                parse(entry, invalid)
        prefix = audit["PREFIX"]
        owner = prefix + entry.rsplit(".", 1)[0]
        actions = ["Preview", "Capture", "Cancel", "Commit"]
        self.assertEqual(parse(entry, actions), tuple(actions))
        factories = {entry: actions}
        operations = {"driveline.measureShaft": {"entryPoint": prefix + entry}}
        factory = dict(entry=prefix + entry, issued=owner, sealed=True, openConstructors=[],
                       writableFields=[], writableProperties=[], unregisteredMembers=[])
        methods = [owner + "." + name for name in actions]
        assembly = dict(methods=[prefix + entry], instanceMethods=methods, factories=[factory], records=[])
        check = audit["check_assembly"]
        check(assembly, operations, [], factories)
        for changed in (methods[1:], methods + methods[:1], methods + [owner + ".Bypass"]):
            with self.assertRaisesRegex(ValueError, "Public method or overload mismatch"):
                check(dict(assembly, instanceMethods=changed), operations, [], factories)

    def test_campaign_archive_has_no_new_scripts_or_logs(self):
        guard = runpy.run_path(str(ROOT / "tools/mochi_campaign/archive_placement.py"))
        paths = guard["misplaced"](guard["ARCHIVE"])
        self.assertFalse(paths, guard["message"](paths))

    def test_placement_allows_evidence_and_detects_new_nested_work(self):
        guard = runpy.run_path(str(ROOT / "tools/mochi_campaign/archive_placement.py"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "case").mkdir()
            (root / guard["INVENTORY"]).write_text("case/original.py\n")
            for name in ("original.py", "result.json", "new.PS1", "run.log"):
                (root / "case" / name).touch()
            self.assertEqual(guard["misplaced"](root), ["case/new.PS1", "case/run.log"])

    def test_campaign_tools_expose_finder_descriptions(self):
        describe = runpy.run_path(str(ROOT / "tools/find-tool.py"))["description"]
        missing = [p.relative_to(ROOT).as_posix() for p in (ROOT / "tools/mochi_campaign").rglob("*")
                   if p.suffix.lower() in {".py", ".ps1"} and not describe(p)]
        self.assertEqual(missing, [], "Add a scenario to the module docstring or .SYNOPSIS")

    def test_map_destinations_exist(self):
        guide = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
        for destination in re.findall(r"\]\(([^)]+)\)", guide):
            with self.subTest(destination=destination):
                self.assertTrue((ROOT / unquote(destination.partition("#")[0])).exists())

    def test_bundled_python_has_no_static_development_imports(self):
        development_only = {"artifacts", "beamngpy", "docs", "tests", "tools"}
        violations = []
        for directory in BUNDLED_PYTHON:
            for path in (ROOT / directory).rglob("*.py"):
                with tokenize.open(path) as source:
                    tree = ast.parse(source.read(), filename=str(path))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        modules = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.level == 0:
                        modules = [node.module]
                    else:
                        continue
                    for module in modules:
                        if module.partition(".")[0] in development_only:
                            violations.append(f"{path.relative_to(ROOT)}:{node.lineno} imports {module}")
        self.assertFalse(violations, "\n".join(violations))
