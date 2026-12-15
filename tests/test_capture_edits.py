"""Configuration derivatives retain parent ownership and replay their recorded edits."""
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "beamng.cad/FramePipeline"
sys.path[:0] = [str(PIPELINE), str(ROOT / "tests")]
from capture_manifest import CaptureError, digest
from capture_variant import _apply_configuration, _read_edits, derive_capture
from capture_validation import verify_vehicle
from portable_vehicle_fixture import CONFIGURATION, make_vehicle_inputs
from vehicle_capture import publish_vehicle, validate_vehicle


class CaptureEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory(prefix="portable-edit-parent-")
        root = Path(cls.fixture.name)
        with contextlib.redirect_stdout(io.StringIO()):
            project = make_vehicle_inputs(root / "original")
            publish_vehicle(project, CONFIGURATION, root / "capture")
        shutil.rmtree(root / "original")
        cls.manifest = root / "capture/capture.json"
        cls.pin = digest(cls.manifest)
        cls.meta = json.loads(cls.manifest.read_bytes())
        cls.project = json.loads((cls.manifest.parent / "project.json").read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="portable-edit-")
        self.root = Path(self.temporary.name)
        self.request = dict(format="beamng.cad.capture-edits", version=1, parentSnapshot=self.pin,
                            projectId=self.meta["projectId"], configuration=self.meta["configuration"],
                            changes=[dict(parameter="finalDriveRatio", deviceId="rearReduction", value=7.)])

    def tearDown(self):
        self.temporary.cleanup()

    def write_request(self, value=None):
        path = self.root / "edits.json"
        path.write_text(json.dumps(value if value is not None else self.request), encoding="utf-8")
        return path

    def derive(self, name="child", request=None):
        path = self.write_request(request)
        with contextlib.redirect_stdout(io.StringIO()):
            return derive_capture(self.manifest, self.pin, path, self.root / name, digest(path))

    def test_derivation_replays_with_exact_parent_provenance(self):
        original = {p: p.read_bytes() for p in self.manifest.parent.rglob("*") if p.is_file()}
        first = self.derive("first")
        second = self.derive("second")
        self.assertEqual(first["snapshot"], second["snapshot"])
        self.assertNotEqual(first["snapshot"], self.pin)
        self.assertTrue(first["validation"]["frameCompatible"])
        self.assertFalse(first["validation"]["generationExecuted"])
        self.assertEqual(json.loads((self.root / "first/definition.json").read_bytes())["parameters"]["rear_reduction"], 7.)
        self.assertEqual(json.loads((self.root / "second/definition.json").read_bytes())["parameters"]["rear_reduction"], 7.)
        meta = json.loads((self.root / "first/capture.json").read_bytes())
        lineage = meta["development"]
        self.assertEqual((self.root / "first" / lineage["parentManifest"]).read_bytes(), self.manifest.read_bytes())
        self.assertEqual((self.root / "first" / lineage["edits"]).read_bytes(), self.write_request().read_bytes())
        for path, before in original.items():
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(verify_vehicle(self.root / "first/capture.json", first["snapshot"])["projectId"], self.meta["projectId"])

    def test_child_of_child_retains_replayable_history(self):
        first = self.derive("first")
        request = dict(self.request, parentSnapshot=first["snapshot"], changes=[
            dict(parameter="finalDriveRatio", deviceId="rearReduction", value=9.)])
        path = self.write_request(request)
        with contextlib.redirect_stdout(io.StringIO()):
            child = derive_capture(self.root / "first/capture.json", first["snapshot"], path, self.root / "second")
        self.assertNotEqual(first["snapshot"], child["snapshot"])
        self.assertEqual(json.loads((self.root / "first/definition.json").read_bytes())["parameters"]["rear_reduction"], 7.)
        self.assertEqual(json.loads((self.root / "second/definition.json").read_bytes())["parameters"]["rear_reduction"], 9.)
        verify_vehicle(self.root / "second/capture.json", child["snapshot"])
        self.assertTrue((self.root / "second/history" / self.pin / "capture.json").is_file())

    def test_mass_edit_changes_only_supported_configuration(self):
        owner = next(c for c in self.project["Components"] if c["Id"] == "engine")
        self.request["changes"] = [dict(parameter="component.mass", componentId=owner["Id"], policy="custom", massKg=4.)]
        result = self.derive()
        changed = json.loads((self.root / "child/project.json").read_bytes())
        updated = next(c for c in changed["Components"] if c["Id"] == owner["Id"])
        self.assertEqual(updated["CustomMassKg"], 4.)
        self.assertEqual(updated["BodyIds"], owner["BodyIds"])
        self.assertEqual(updated["GeometryDirectory"], owner["GeometryDirectory"])
        self.assertTrue(result["validation"]["frameCompatible"])

    def test_wrong_context_request_pin_and_version_never_publish(self):
        cases = [dict(self.request, parentSnapshot="0" * 64), dict(self.request, projectId="b" * 32),
                 dict(self.request, configuration="Other"), dict(self.request, version=2),
                 dict(self.request, version=True), dict(self.request, unexpected=True)]
        for request in cases:
            with self.subTest(request=request), self.assertRaises(CaptureError):
                self.derive(request=request)
            self.assertFalse((self.root / "child").exists())
        with self.assertRaisesRegex(CaptureError, "edits_mismatch"):
            derive_capture(self.manifest, self.pin, self.write_request(), self.root / "child", "0" * 64)
        self.assertFalse((self.root / "child").exists())

    def test_invalid_or_unowned_edits_never_publish(self):
        bad = [dict(parameter="BodyIds", componentId="engine", value=["foreign"]),
               dict(parameter="component.mass", componentId="missing", policy="custom", massKg=4),
               dict(parameter="component.mass", componentId="frame", policy="custom", massKg=4),
               dict(parameter="finalDriveRatio", deviceId="display name", value=7),
               dict(parameter="component.surface", componentId="engine", mode="thickness", thicknessM=.002),
               dict(parameter="component.mass", componentId="engine", policy="custom", massKg=True),
               dict(parameter="component.mass", componentId="engine", policy="custom", massKg=float("nan")),
               dict(parameter="finalDriveRatio", deviceId="rearReduction", value=0),
               dict(parameter="finalDriveRatio", deviceId="rearReduction", value=-1),
               dict(parameter="finalDriveRatio", deviceId="rearReduction", value=float("inf"))]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(CaptureError):
                self.derive(request=dict(self.request, changes=[change]))
            self.assertFalse((self.root / "child").exists())

    def test_duplicate_edits_and_extra_fields_are_rejected(self):
        for changes in ([self.request["changes"][0]] * 2, [],
                        [dict(self.request["changes"][0], geometry="foreign")]):
            with self.subTest(changes=changes), self.assertRaises(CaptureError):
                _read_edits(json.dumps(dict(self.request, changes=changes)), self.meta, self.pin)

    def test_seat_camera_is_a_single_replayable_vehicle_setting(self):
        import jsonschema
        from capture_query import query

        schema = json.loads((PIPELINE / "capture_edits.schema.json").read_bytes())
        seat = dict(parameter="seatCamera", componentId="engine", heightM=0)
        off = dict(parameter="seatCamera", componentId=None)
        for name, change in (("zero", seat), ("max", dict(seat, heightM=3)), ("off", off)):
            request = dict(self.request, changes=[change])
            jsonschema.validate(request, schema)
            receipt = self.derive(name, request)
            self.assertEqual((self.root / name / "definition.json").read_bytes(),
                             (self.manifest.parent / "definition.json").read_bytes())
            expected = None if change == off else dict(ComponentId="engine", HeightM=change["heightM"])
            saved = query(self.root / name / "capture.json", receipt["snapshot"], "seat-camera")
            self.assertEqual(saved["value"]["settings"], expected)
        project = dict(self.project, VehicleCalibration={"File": "kept.json"})
        child, _ = _apply_configuration(project, None, dict(self.request, changes=[seat]))
        self.assertEqual(child["VehicleCalibration"], project["VehicleCalibration"])
        disabled, _ = _apply_configuration(child, None, dict(self.request, changes=[off]))
        self.assertNotIn("SeatCamera", disabled)
        self.assertEqual(child["SeatCamera"]["HeightM"], 0)

    def test_seat_camera_refuses_invalid_height_owner_and_conflicting_edits(self):
        seat = dict(parameter="seatCamera", componentId="engine", heightM=0.65)
        invalid = [[dict(seat, heightM=x)] for x in
                   (True, None, -0.001, 3.001, "1", float("inf"), float("nan"))]
        invalid.extend([[dict(seat, componentId=x)] for x in ("foreign", "", None, True)])
        invalid.extend([[dict(parameter="seatCamera")], [dict(parameter="seatCamera", componentId="engine")],
                        [seat, dict(seat, componentId="frame")], [seat, dict(parameter="seatCamera", componentId=None)]])
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(CaptureError):
                self.derive("invalid", dict(self.request, changes=changes))
            self.assertFalse((self.root / "invalid").exists())
        self.assertEqual(digest(self.manifest), self.pin)

    def test_calibration_is_cleared_only_by_explicit_request(self):
        project = copy.deepcopy(self.project)
        project["VehicleCalibration"] = dict(File="reviewed.json", Sha256="a" * 64)
        definition = json.loads((self.manifest.parent / "definition.json").read_bytes())
        before = copy.deepcopy(project)
        with self.assertRaisesRegex(CaptureError, "calibration_requires_review"):
            _apply_configuration(project, definition, self.request)
        self.assertEqual(project, before)
        request = dict(self.request, changes=self.request["changes"] + [dict(parameter="calibration.clear")])
        result, _ = _apply_configuration(project, definition, request)
        self.assertIsNone(result["VehicleCalibration"])
        self.assertEqual(project, before)

    def test_repinning_unrecorded_ownership_change_cannot_validate(self):
        result = self.derive()
        root = self.root / "child"
        project = json.loads((root / "project.json").read_bytes())
        project["Identity"]["namespace"] = "foreign_" + project["Identity"]["id"][:8]
        raw = json.dumps(project).encode()
        (root / "project.json").write_bytes(raw)
        meta = json.loads((root / "capture.json").read_bytes())
        next(e for e in meta["files"] if e["path"] == "project.json")["sha256"] = hashlib.sha256(raw).hexdigest()
        (root / "capture.json").write_text(json.dumps(meta))
        with self.assertRaisesRegex(CaptureError, "unrecorded_edit"):
            verify_vehicle(root / "capture.json", digest(root / "capture.json"))

    def test_selected_queries_cannot_bypass_derivative_replay(self):
        from capture_query import query

        self.derive()
        root = self.root / "child"
        path = root / "definition.json"
        definition = json.loads(path.read_bytes())
        definition["parameters"]["rear_reduction"] = 6
        path.write_text(json.dumps(definition))
        manifest = root / "capture.json"
        meta = json.loads(manifest.read_bytes())
        next(e for e in meta["files"] if e["path"] == "definition.json")["sha256"] = digest(path)
        manifest.write_text(json.dumps(meta))
        pin = digest(manifest)
        for selection in (dict(attribute="driveline"), dict(component="engine")):
            with self.subTest(selection=selection), self.assertRaisesRegex(CaptureError, "unrecorded_edit"):
                query(manifest, pin, **selection)

    def test_rehashed_ancestor_edit_cannot_be_laundered_through_a_child(self):
        first = self.derive("first")
        request = dict(self.request, parentSnapshot=first["snapshot"], changes=[
            dict(parameter="finalDriveRatio", deviceId="rearReduction", value=9.)])
        with contextlib.redirect_stdout(io.StringIO()):
            derive_capture(self.root / "first/capture.json", first["snapshot"], self.write_request(request), self.root / "second")
        root = self.root / "second"
        manifest = root / "capture.json"
        meta = json.loads(manifest.read_bytes())
        lineage = meta["development"]

        def rehash(name):
            value = digest(root / name)
            next(e for e in meta["files"] if e["path"] == name)["sha256"] = value
            return value

        # Claim the undeclared mass change existed in A, then honestly replay B's
        # ratio edit. Checking only B's immediate parent would accept this history.
        for name in ("project.json", lineage["parentFiles"]["project.json"]):
            path = root / name
            project = json.loads(path.read_bytes())
            engine = next(c for c in project["Components"] if c["Id"] == "engine")
            engine.update(MassPolicy="custom", CustomMassKg=6.)
            path.write_text(json.dumps(project))
            rehash(name)
        parent_path = root / lineage["parentManifest"]
        parent = json.loads(parent_path.read_bytes())
        next(e for e in parent["files"] if e["path"] == "project.json")["sha256"] = digest(root / lineage["parentFiles"]["project.json"])
        parent_path.write_text(json.dumps(parent))
        new_parent = rehash(lineage["parentManifest"])
        lineage["parentSnapshot"] = new_parent
        edits_path = root / lineage["edits"]
        edits = json.loads(edits_path.read_bytes())
        edits["parentSnapshot"] = new_parent
        edits_path.write_text(json.dumps(edits))
        lineage["editsSha256"] = rehash(lineage["edits"])
        manifest.write_text(json.dumps(meta))
        pin = digest(manifest)
        with self.assertRaisesRegex(CaptureError, "unrecorded_edit"):
            verify_vehicle(manifest, pin)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(CaptureError, "unrecorded_edit"):
            validate_vehicle(manifest, pin)

    def test_corrupted_parent_provenance_and_existing_output_are_rejected(self):
        result = self.derive()
        with self.assertRaisesRegex(CaptureError, "output_exists"):
            self.derive()
        child = self.root / "child/capture.json"
        meta = json.loads(child.read_bytes())
        saved = self.root / "child" / meta["development"]["parentFiles"]["project.json"]
        saved.write_bytes(saved.read_bytes() + b" ")
        with self.assertRaisesRegex(CaptureError, "changed_artifact"):
            verify_vehicle(child, result["snapshot"])

    def test_production_validation_rejects_moved_mount_without_generating(self):
        root = self.root / "changed-mount"
        shutil.copytree(self.manifest.parent, root)
        definition_path = root / "definition.json"
        definition = json.loads(definition_path.read_bytes())
        definition["hardpoints"]["FL"]["shock_top"][0] += .01
        definition_path.write_text(json.dumps(definition))
        meta = json.loads((root / "capture.json").read_bytes())
        next(e for e in meta["files"] if e["path"] == "definition.json")["sha256"] = digest(definition_path)
        (root / "capture.json").write_text(json.dumps(meta))
        # A self-consistent byte inventory does not make an incompatible frame reusable.
        pin = digest(root / "capture.json")
        verify_vehicle(root / "capture.json", pin)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(CaptureError, "stale_frame"):
            validate_vehicle(root / "capture.json", pin)
        self.assertFalse(any(self.root.glob("*.generation")))

    def test_request_schema_and_discovery_cover_supported_parameters(self):
        import jsonschema

        schema = json.loads((PIPELINE / "capture_edits.schema.json").read_bytes())
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(self.request, schema)
        catalog = json.loads((PIPELINE / "api_operations.json").read_bytes())
        camera, = (p for p in catalog["parameters"] if p["id"] == "seatCamera")
        self.assertEqual(camera["edit"], "capture.derive")
        commands = {op["id"]: op for op in catalog["operations"]}
        for operation in ("capture.inspect", "capture.validate", "capture.relocate", "capture.derive"):
            self.assertEqual(commands[operation]["liveContext"], [])
            self.assertTrue(commands[operation]["entryPoint"].startswith("vehicle_capture.py "))
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(dict(self.request, changes=[dict(parameter="BodyIds", value=["foreign"])]), schema)

    def test_cli_inspects_relocates_and_validates_without_native_apps(self):
        cli = [sys.executable, "-B", str(PIPELINE / "vehicle_capture.py")]
        for operation, extra in (("inspect", []), ("validate", []),
                                 ("relocate", ["--output", str(self.root / "moved")])):
            with self.subTest(operation=operation):
                result = subprocess.run(cli + [operation, str(self.manifest), "--snapshot", self.pin] + extra,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                report = json.loads(result.stdout.splitlines()[-1])
                self.assertEqual(report["snapshot"], self.pin)
        self.assertEqual(digest(self.root / "moved/capture.json"), self.pin)


if __name__ == "__main__":
    unittest.main()
