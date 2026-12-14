"""Architecture admission checks apply to ordinary builds and independently authored clients."""
import copy
import json
import os
import re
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

    def test_swapped_registered_targets_are_not_equivalent(self):
        for first, second in (("component.setBrakeType", "project.setSeatCamera"), ("test.run", "build.run")):
            catalog = copy.deepcopy(self.catalog)
            operations = {row["id"]: row for row in catalog["operations"]}
            left, right = operations[first], operations[second]
            left["entryPoint"], right["entryPoint"] = right["entryPoint"], left["entryPoint"]
            with self.subTest(first=first), self.assertRaisesRegex(ValueError, "entryPoint"):
                audit["check_sources"](self.families, catalog, self.guide, ROOT)

    def test_alternate_managed_target_and_factory_owner(self):
        catalog = copy.deepcopy(self.catalog)
        variant = next(row for row in catalog["operations"] if row["id"] == "variant.build")
        variant["managedEntryPoint"] = "BeamNG.Cad.Preparation.SolidWorksCaptureApi.PublishAsync"
        with self.assertRaisesRegex(ValueError, "variant.build"):
            audit["check_sources"](self.families, catalog, self.guide, ROOT)
        rows = {row["id"]: row for row in copy.deepcopy(self.families)}
        name = "Preparation.SavedProjectOpening.Resume"
        rows["package-build"]["factories"][name] = rows["saved-project"]["factories"].pop(name)
        with self.assertRaisesRegex(ValueError, "SavedProjectOpening.Resume"):
            audit["check_sources"](list(rows.values()), self.catalog, self.guide, ROOT)

    def test_duplicate_key_cannot_silently_replace_a_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scenarios.json"
            path.write_text('[{"operations":{"open":"one","open":"two"}}]')
            with self.assertRaisesRegex(ValueError, "duplicate registration key open"):
                audit["read_registry"](path)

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

    def test_direct_and_conditional_workers_require_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipe = Path(tmp)
            launches = {
                "guard.py": "if __name__ == '__main__' and ready:\n    run()",
                "nested.py": "if ready:\n    if '__main__' == __name__:\n        run()",
                "adapter.py": "wrap.main()",
                "cli.py": "from argparse import ArgumentParser\nargs = ArgumentParser().parse_args()",
                "partial.py": "from argparse import ArgumentParser\nargs, rest = ArgumentParser().parse_known_args()\nrun(args)",
                "imported.py": "import engine\nengine.cli()",
                "sys_alias.py": "import sys as system\nrun(system.argv[1:])",
                "arg_alias.py": "from sys import argv as args\nrun(args)",
                "direct.py": "import sys\njob = load(sys.argv[-1])",
                "__main__.py": "from engine import run\nrun()",
            }
            for name, code in launches.items():
                (pipe / name).write_text(code)
            (pipe / "library.py").write_text(
                "import sys\ndef main():\n    return sys.argv[1:]\n"
                "def delegate():\n    wrap.main()\n"
                "if __name__ != '__main__':\n    from . import engine\n"
                "IS_SCRIPT = (__name__ == '__main__')\n"
                "description = \"if __name__ == '__main__': main()\"\n")
            self.assertEqual(audit["executable_workers"](pipe), set(launches))

        rows = copy.deepcopy(self.families)
        family = next(row for row in rows if row["id"] == "calibration-generation")
        family["workers"].remove("alpha_worker.py")
        with self.assertRaisesRegex(ValueError, "alpha_worker.py"):
            audit["check_sources"](rows, self.catalog, self.guide, ROOT)

    def test_catalog_agreement_does_not_register_a_missing_script(self):
        for operation, script, reason in (("test.run", "missing.py", "unregistered worker"),
                                          ("test.run", "synthetic_vehicle.py", "missing runtime script"),
                                          ("test.run", "python missing.py", "direct script"),
                                          ("test.run", "MISSING.PY", "direct script"),
                                          ("recording.compare", "python tools/missing.py", "direct script"),
                                          ("recording.compare", "tools/missing.py", "missing repository script")):
            with self.subTest(operation=operation):
                rows = copy.deepcopy(self.families)
                catalog = copy.deepcopy(self.catalog)
                target = f"{script} {operation}"
                next(row for row in rows if operation in row["operations"])["operations"][operation] = target
                next(op for op in catalog["operations"] if op["id"] == operation)["entryPoint"] = target
                with self.assertRaisesRegex(ValueError, reason):
                    audit["check_sources"](rows, catalog, self.guide, ROOT)

    def test_refusal_case_is_required(self):
        rows = copy.deepcopy(self.families)
        rows[0]["counterexample"] = " "
        with self.assertRaisesRegex(ValueError, "counterexample"):
            audit["check_sources"](rows, self.catalog, self.guide, ROOT)

    def compile_surface(self, variant):
        with tempfile.TemporaryDirectory() as tmp:
            assembly = Path(tmp) / "fixture.dll"
            sdks = subprocess.check_output(["dotnet", "--list-sdks"], text=True)
            version, directory = re.findall(r"^(\S+) \[(.+)\]$", sdks, re.MULTILINE)[-1]
            compiler = Path(directory) / version / "Roslyn/bincore/csc.dll"
            framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
            subprocess.run(["dotnet", str(compiler), "-nologo", "-target:library", "-langversion:8",
                            f"-define:{variant}", f"-out:{assembly}", f"-reference:{framework / 'mscorlib.dll'}",
                            f"-reference:{framework / 'System.Runtime.Serialization.dll'}",
                            str(ROOT / "tests/fixtures/architecture/Construction.cs")], check=True)
            data = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                                            "Bypass", "-File", str(AREA / "inspect-assembly.ps1"), str(assembly)])
        return json.loads(data)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell inspects the net472 add-in")
    def test_real_compiled_surface_distinguishes_drafts_helpers_and_sessions(self):
        surface = self.compile_surface("CONTROL")
        prefix = "BeamNG.Cad.ConstructionFixture."
        self.assertEqual(surface["records"], [prefix + "SavedSettings"])
        by_entry = {item["entry"]: item for item in surface["factories"]}
        owned = prefix + "OwnedEdit.Begin"
        unsafe = prefix + "NativeApi.BeginAsync"
        self.assertEqual(by_entry[owned]["openConstructors"], 0)
        records = ["ConstructionFixture.SavedSettings"]
        operations = {"owned": {"entryPoint": owned}}
        factories = {"ConstructionFixture.OwnedEdit.Begin": "Commit"}
        audit["check_assembly"](surface, operations, records, factories)
        for variant, member in (("EXTRA", "Unchecked"), ("OVERLOAD", "Begin"),
                                ("INTERNAL", "Unchecked"), ("RAW", "OpenAssembly"), ("WRITE", "SaveUnchecked"),
                                ("PROPERTY", "Unchecked"), ("NESTED", "Factory"), ("HELPER", "Helper"),
                                ("CACHED", "Unchecked"), ("TASK", "Unchecked"),
                                ("REFERENCE", "Offset"), ("EXPLICIT", "Dispose")):
            with self.subTest(variant=variant), self.assertRaisesRegex(ValueError, member):
                audit["check_assembly"](self.compile_surface(variant), operations, records, factories)
        for variant in ("CONSTRUCTOR", "SETTER", "FIELD"):
            with self.subTest(variant=variant), self.assertRaisesRegex(ValueError, "issue a sealed session"):
                audit["check_assembly"](self.compile_surface(variant), operations, records, factories)
        surface = self.compile_surface("UNSAFE")
        broken = next(item for item in surface["factories"] if item["entry"] == unsafe)
        self.assertEqual((broken["openConstructors"], broken["writableProperties"]), (1, 1))
        with self.assertRaisesRegex(ValueError, "issue a sealed session through the owner"):
            audit["check_assembly"](surface, dict(operations, unsafe={"entryPoint": unsafe}), records,
                                    {**factories, "ConstructionFixture.NativeApi.BeginAsync": "Commit"})

    def test_compiled_contract_and_factory_changes_require_review(self):
        factory = "BeamNG.Cad.Preparation.Capture.Begin"
        methods = {"capture": {"entryPoint": factory}}
        owner = "BeamNG.Cad.Preparation.Capture"
        item = dict(entry=factory, issued=owner, sealed=True, openConstructors=0, writableFields=0,
                    writableProperties=0, unregisteredMembers=[])
        compiled = dict(methods=[factory], records=["BeamNG.Cad.Preparation.LegacyRecord"], factories=[item],
                        instanceMethods=[owner + ".Commit"])
        check = audit["check_assembly"]
        expected = ["Preparation.LegacyRecord"]
        factories = {"Preparation.Capture.Begin": "Commit"}
        check(compiled, methods, expected, factories)
        with self.assertRaisesRegex(ValueError, "NewSettings"):
            check(dict(compiled, records=compiled["records"] + ["BeamNG.Cad.Preparation.NewSettings"]),
                  methods, expected, factories)
        with self.assertRaisesRegex(ValueError, "missing compiled methods"):
            check(dict(compiled, methods=[]), methods, expected, factories)
        for key in ("openConstructors", "writableProperties", "writableFields", "sealed"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "owner"):
                check(dict(compiled, factories=[dict(item, **{key: not item[key]})]), methods, expected, factories)
