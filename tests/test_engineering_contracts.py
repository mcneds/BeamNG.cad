"""Architecture admission checks apply to ordinary builds and independently authored clients."""
import copy
import json
import os
import subprocess
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
AREA = ROOT / "tools/campaigns/areas/architecture"
audit = runpy.run_path(str(AREA / "audit.py"))


class EngineeringContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.families = json.loads((AREA / "scenarios.json").read_bytes())
        cls.catalog = json.loads((ROOT / "beamng.cad/FramePipeline/api_operations.json").read_bytes())
        cls.guide = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8-sig")

    def test_registered_source_and_new_operation(self):
        audit["check_sources"](self.families, self.catalog, self.guide, ROOT)
        catalog = copy.deepcopy(self.catalog)
        catalog["operations"].append(dict(catalog["operations"][0], id="example.run"))
        with self.assertRaisesRegex(ValueError, "example.run"):
            audit["check_sources"](self.families, catalog, self.guide, ROOT)

    def test_registered_operation_must_describe_the_reply(self):
        catalog = copy.deepcopy(self.catalog)
        del catalog["operations"][0]["direction"]["reply"]
        with self.assertRaisesRegex(ValueError, "responsible host and reply"):
            audit["check_sources"](self.families, catalog, self.guide, ROOT)

    def test_worker_and_workflow_require_a_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipe = root / "beamng.cad/FramePipeline"
            pipe.mkdir(parents=True)
            (pipe / "helper.py").write_text("class TemporaryValue: pass\n")
            (pipe / "new.py").write_text("if '__main__' == __name__:\n    print('run')\n")
            self.assertEqual(audit["executable_workers"](pipe), {"new.py"})
            with self.assertRaisesRegex(ValueError, "new.py"):
                audit["check_sources"]([], {"operations":[]}, "", root)
        with self.assertRaisesRegex(ValueError, "New engineering workflow"):
            audit["mapped_scenarios"]("| Task | Start here | Follow the boundary |\n| --- | --- | --- |\n"
                                      "| New engineering workflow | owner | perform an edit |\n")

    def test_new_client_cannot_reach_through_the_job_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            client = directory / "new_client.py"
            for bypass in ("from harness_jobs import _persist as save",
                           "import harness_jobs as jobs\nsave = jobs._persist"):
                client.write_text(bypass)
                with self.assertRaisesRegex(ValueError, "submit through the verified job owner"):
                    audit["executable_workers"](directory)

    def test_refusal_case_is_required(self):
        rows = copy.deepcopy(self.families)
        rows[0]["counterexample"] = " "
        with self.assertRaisesRegex(ValueError, "counterexample"):
            audit["check_sources"](rows, self.catalog, self.guide, ROOT)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell inspects the net472 add-in")
    def test_real_compiled_surface_distinguishes_drafts_helpers_and_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            assembly = Path(tmp) / "fixture.dll"
            env = dict(os.environ, CONTRACT_SOURCE=str(ROOT / "tests/fixtures/architecture/Construction.cs"),
                       CONTRACT_OUTPUT=str(assembly))
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "$ErrorActionPreference='Stop'; Add-Type -Path $env:CONTRACT_SOURCE "
                            "-ReferencedAssemblies System.Runtime.Serialization -OutputAssembly $env:CONTRACT_OUTPUT"],
                           env=env, check=True)
            data = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                                            "Bypass", "-File", str(AREA / "inspect-assembly.ps1"), str(assembly)])
        surface = json.loads(data)
        prefix = "BeamNG.Cad.ConstructionFixture."
        self.assertEqual(surface["records"], [prefix + "SavedSettings"])
        by_entry = {item["entry"]: item for item in surface["factories"]}
        owned = prefix + "OwnedEdit.Begin"
        unsafe = prefix + "NativeApi.BeginAsync"
        self.assertEqual(by_entry[owned]["openConstructors"], 0)
        broken = by_entry[unsafe]
        self.assertEqual((broken["openConstructors"], broken["writableProperties"]), (1, 1))
        records = ["ConstructionFixture.SavedSettings"]
        audit["check_assembly"](surface, {"owned": {"entryPoint": owned}}, records,
                                ["ConstructionFixture.OwnedEdit.Begin"])
        with self.assertRaisesRegex(ValueError, "issue a sealed session through the owner"):
            audit["check_assembly"](surface, {"unsafe": {"entryPoint": unsafe}}, records,
                                    ["ConstructionFixture.NativeApi.BeginAsync"])

    def test_compiled_contract_and_factory_changes_require_review(self):
        factory = "BeamNG.Cad.Preparation.Capture.Begin"
        methods = {"capture": {"entryPoint": factory}}
        item = dict(entry=factory, sealed=True, openConstructors=0, writableFields=0, writableProperties=0)
        compiled = dict(methods=[factory], records=["BeamNG.Cad.Preparation.LegacyRecord"], factories=[item])
        check = audit["check_assembly"]
        expected = ["Preparation.LegacyRecord"]
        factories = ["Preparation.Capture.Begin"]
        check(compiled, methods, expected, factories)
        with self.assertRaisesRegex(ValueError, "NewSettings"):
            check(dict(compiled, records=compiled["records"] + ["BeamNG.Cad.Preparation.NewSettings"]),
                  methods, expected, factories)
        with self.assertRaisesRegex(ValueError, "missing compiled methods"):
            check(dict(compiled, methods=[]), methods, expected, factories)
        for key in ("openConstructors", "writableProperties", "writableFields", "sealed"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "owner"):
                check(dict(compiled, factories=[dict(item, **{key: not item[key]})]), methods, expected, factories)
