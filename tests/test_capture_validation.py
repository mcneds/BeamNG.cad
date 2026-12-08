import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "beamng.cad/FramePipeline"), str(ROOT / "tests")]
from capture_bindings import bound_files, external_file, source_key
from capture_manifest import CaptureError
from capture_query import query
from capture_validation import validate_structure, verify_vehicle
from portable_vehicle_fixture import CONFIGURATION, make_vehicle_inputs
from vehicle_capture import publish_vehicle


def encoded(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


class CaptureBindingTests(unittest.TestCase):
    def test_windows_locators_survive_host_separator_and_case_changes(self):
        expected = Path("relocated/sidecars/0")
        with bound_files({r"H:\Capture\Generation\source\cad_source.dae": expected}):
            self.assertEqual(external_file(Path(r"h:\capture\generation") / "source/cad_source.dae"), expected)
            with self.assertRaisesRegex(CaptureError, "missing_binding"):
                external_file(r"H:\Capture\Generation\source\unlisted.dae")

    def test_conflicting_windows_aliases_are_rejected_without_replacing_context(self):
        with bound_files({"/original": Path("retained")}):
            with self.assertRaisesRegex(CaptureError, "ambiguous_binding"):
                with bound_files({r"H:\Source\A": Path("one"), "h:/source/a": Path("two")}):
                    self.fail("Conflicting aliases were accepted")
            self.assertEqual(external_file("/original"), Path("retained"))

    def test_posix_names_retain_case_and_native_mode_is_unchanged(self):
        self.assertNotEqual(source_key("/source/A"), source_key("/source/a"))
        self.assertEqual(external_file("/source/A"), Path("/source/A"))


class CaptureValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory(prefix="capture-validation-fixture-")
        root = Path(cls.fixture.name)
        with contextlib.redirect_stdout(io.StringIO()):
            project = make_vehicle_inputs(root / "original")
            publish_vehicle(project, CONFIGURATION, root / "capture")
        # Every test starts without the original saved project, CAD exports or
        # calibrated build locations. Only the inventory survives.
        shutil.rmtree(root / "original")
        cls.baseline = root / "capture"

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="capture-validation-")
        self.root = Path(self.temporary.name) / "moved"
        shutil.copytree(self.baseline, self.root)
        self.path = self.root / "capture.json"
        self.manifest = json.loads(self.path.read_bytes())
        self.project = json.loads((self.root / "project.json").read_bytes())

    def tearDown(self):
        self.temporary.cleanup()

    def save(self, relative=None, value=None):
        if relative is not None:
            data = encoded(value)
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            entry = next((row for row in self.manifest["files"] if row["path"] == relative), None)
            if entry is None:
                entry = dict(id="added-" + str(len(self.manifest["files"])), path=relative, kind="fixture")
                self.manifest["files"].append(entry)
            entry["sha256"] = hashlib.sha256(data).hexdigest()
        self.path.write_bytes(encoded(self.manifest))
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def geometry(self, component=None):
        component = component or self.project["Components"][1]
        group = self.manifest["vehicleBindings"]["geometry"][component["GeometryDirectory"]]
        name = group + "/geometry.json"
        return component, name, json.loads((self.root / name).read_bytes())

    def test_low_level_v1_inventory_remains_readable_without_claiming_a_vehicle(self):
        path = ROOT / "tests/fixtures/capture-v1/capture.json"
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        result = validate_structure(path, pin)
        self.assertFalse(result["fullVehicle"])
        self.assertEqual(result["artifacts"], 3)
        with self.assertRaisesRegex(CaptureError, "missing_vehicle_inputs"):
            verify_vehicle(path, pin)

    def test_moved_capture_reports_coverage_without_native_qualification(self):
        result = verify_vehicle(self.path, self.save())
        self.assertTrue(result["fullVehicle"])
        self.assertEqual(result["components"], 31)
        self.assertEqual(result["physicalBodies"], 31)
        self.assertEqual(result["validation"]["structure"], "verified")
        self.assertEqual(result["validation"]["runtime"], "not_run")
        self.assertEqual(set(result["coverage"]), {"geometry", "assembly", "joints", "hardpoints",
                         "physicalProperties", "appearances", "calibration", "configuration", "provenance"})
        self.assertEqual(result["coverage"]["calibration"]["historicalQualification"], "diagnostic")

    def test_pin_modified_and_missing_artifacts_fail(self):
        pin = self.save()
        with self.assertRaisesRegex(CaptureError, "missing_snapshot"):
            verify_vehicle(self.path, None)
        with self.assertRaisesRegex(CaptureError, "snapshot_mismatch"):
            verify_vehicle(self.path, "0" * 64)
        _, name, index = self.geometry()
        path = self.root / str(Path(name).parent / index["Meshes"][0]["File"])
        original = path.read_bytes()
        path.write_bytes(original + b"modified")
        with self.assertRaisesRegex(CaptureError, "changed_artifact"):
            verify_vehicle(self.path, pin)
        path.unlink()
        with self.assertRaisesRegex(CaptureError, "missing_artifact"):
            verify_vehicle(self.path, pin)

    def test_geometry_contract_rejects_foreign_owner_coordinates_and_version(self):
        component, name, original = self.geometry()
        cases = [("Assignment", {"Id": "foreign"}, "geometry_owner_mismatch"),
                 ("SourceDocument", "foreign.SLDASM", "geometry_owner_mismatch"),
                 ("Units", "millimetres", "incompatible_coordinates"),
                 ("CoordinateSystem", "part", "incompatible_coordinates"),
                 ("Configuration", "Other", "wrong_configuration"),
                 ("Version", 2, "unsupported_geometry")]
        for field, value, code in cases:
            with self.subTest(field=field):
                changed = copy.deepcopy(original)
                changed[field] = value
                pin = self.save(name, changed)
                with self.assertRaisesRegex(CaptureError, code):
                    verify_vehicle(self.path, pin)
                with self.assertRaisesRegex(CaptureError, code):
                    query(self.path, pin, component=component["Id"])

    def test_geometry_must_include_exactly_owned_bodies(self):
        component, name, index = self.geometry()
        index["Meshes"][0]["Id"] = "foreign-body"
        pin = self.save(name, index)
        with self.assertRaisesRegex(CaptureError, "geometry_owner_mismatch"):
            verify_vehicle(self.path, pin)
        with self.assertRaisesRegex(CaptureError, "geometry_owner_mismatch"):
            query(self.path, pin, component=component["Id"])

    def test_duplicate_physical_body_owner_is_refused(self):
        self.project["Components"][1]["BodyIds"] = self.project["Components"][0]["BodyIds"]
        pin = self.save("project.json", self.project)
        with self.assertRaisesRegex(CaptureError, "duplicate_body_owner"):
            verify_vehicle(self.path, pin)

    def test_present_but_unlisted_mesh_cannot_enter_the_build(self):
        _, name, index = self.geometry()
        mesh = (Path(name).parent / index["Meshes"][0]["File"]).as_posix()
        self.manifest["files"] = [entry for entry in self.manifest["files"] if entry["path"] != mesh]
        with self.assertRaisesRegex(CaptureError, "missing_binding"):
            verify_vehicle(self.path, self.save())
        self.assertTrue((self.root / mesh).is_file())

    def test_project_and_frame_owners_are_independent_checks(self):
        self.project["Identity"]["id"] = "e" * 32
        pin = self.save("project.json", self.project)
        with self.assertRaisesRegex(CaptureError, "project_mismatch"):
            verify_vehicle(self.path, pin)
        self.manifest["projectId"] = "e" * 32
        with self.assertRaisesRegex(CaptureError, "incompatible_frame"):
            verify_vehicle(self.path, self.save())

    def test_windows_calibration_binding_is_portable_and_collision_checked(self):
        receipt = json.loads((self.root / "frame/receipt.json").read_bytes())
        old = source_key(receipt["calibration"]["generation"] + "/source/") + "/"
        generation = r"H:\Unavailable\Generation"
        external = self.manifest["vehicleBindings"]["external"]
        replacements = {generation + "\\source\\" + source_key(key).removeprefix(old): value
                        for key, value in external.items() if source_key(key).startswith(old)}
        self.assertEqual(len(replacements), 2)
        external.clear()
        external.update(replacements)
        receipt["calibration"]["generation"] = generation
        pin = self.save("frame/receipt.json", receipt)
        self.assertTrue(verify_vehicle(self.path, pin)["fullVehicle"])
        alias = next(iter(external))
        external[alias.replace("\\", "/").lower()] = "project.json"
        with self.assertRaisesRegex(CaptureError, "ambiguous_binding"):
            verify_vehicle(self.path, self.save())

    def test_missing_external_binding_is_refused(self):
        external = self.manifest["vehicleBindings"]["external"]
        del external[next(iter(external))]
        with self.assertRaisesRegex(CaptureError, "missing_binding"):
            verify_vehicle(self.path, self.save())

    def test_member_cannot_claim_bodies_outside_its_component(self):
        first, second = self.project["Components"][:2]
        self.project["JointWorkspace"] = dict(Mode="legacy", Members=[dict(
            Id="member", ComponentId=first["Id"], BodyIds=second["BodyIds"], GeometryDirectory=second["GeometryDirectory"])])
        with self.assertRaisesRegex(CaptureError, "geometry_owner_mismatch"):
            verify_vehicle(self.path, self.save("project.json", self.project))

    def test_appearance_can_use_another_components_physical_body(self):
        first, second = self.project["Components"][:2]
        _, name, index = self.geometry(second)
        group = Path(name).parent
        appearance = "geometry/appearance"
        index["Assignment"]["Id"] = first["Id"]
        for mesh in index["Meshes"]:
            original = (group / mesh["File"]).as_posix()
            target = appearance + "/" + mesh["File"]
            (self.root / target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.root / original, self.root / target)
            entry = copy.deepcopy(next(row for row in self.manifest["files"] if row["path"] == original))
            entry.update(id="appearance-mesh", path=target)
            self.manifest["files"].append(entry)
        self.save(appearance + "/geometry.json", index)
        first["AppearanceDirectory"] = "recorded-appearance"
        self.manifest["vehicleBindings"]["geometry"]["recorded-appearance"] = appearance
        result = verify_vehicle(self.path, self.save("project.json", self.project))
        self.assertEqual(result["coverage"]["appearances"]["separateAssignments"], 1)
        self.assertEqual(result["physicalBodies"], 31)


if __name__ == "__main__":
    unittest.main()
