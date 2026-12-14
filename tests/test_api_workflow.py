import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PIPELINE = Path(__file__).resolve().parents[1] / "beamng.cad/FramePipeline"
sys.path.insert(0, str(PIPELINE))
from capture_manifest import CaptureError
from capture_variant import mark_revision, override_ratio


class ApiWorkflowTests(unittest.TestCase):
    def test_reviewed_ratio_is_local_and_marker_tracks_runtime_content(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "definition.json"
            source.write_text(json.dumps({"parameters": {"rear_reduction": 8}}))
            project = {"TemplateDefinitionPath": str(source), "JointWorkspace": {"Mode": "legacy"}}
            markers = []
            for ratio in (7, 8, 9, 7):
                local = copy.deepcopy(project)
                request = override_ratio(local, root, "rearReduction", ratio, "a" * 64)
                self.assertEqual(json.loads(Path(local["TemplateDefinitionPath"]).read_bytes())["parameters"]["rear_reduction"], ratio)
                part = {"powertrain": [["type", "name"], ["shaft", "rearReduction", "gearbox", 1, {"gearRatio": ratio}]]}
                name = "vehicles/test/test.jbeam"
                contents = {name: json.dumps({"test": part}).encode()}
                manifest = dict(model="test", vehicle_directory="vehicles/test", api_variant=request)
                mark_revision(contents, manifest)
                part = json.loads(contents[name])["test"]
                request = manifest["api_variant"]
                self.assertIn("vehicles/test/lua/controller/cadApiRevision.lua", contents)
                self.assertEqual(part["controller"][1][1]["revision"], request["revision"])
                markers.append(request["revision"])
            self.assertEqual(len(set(markers)), 3)
            self.assertEqual(markers[0], markers[-1])
            self.assertEqual(json.loads(source.read_bytes())["parameters"]["rear_reduction"], 8)

    def test_authored_direction_and_missing_device(self):
        project = {"JointWorkspace": {"Mode": "authored"}, "Driveline": {"devices": [
            {"id": "reduction", "type": "reduction", "parameters": [{"Key": "direction", "Value": -1}]}]}}
        result = override_ratio(project, None, "reduction", 7.5, "a" * 64)
        self.assertEqual(result["effectiveRatio"], -7.5)
        with self.assertRaises(CaptureError):
            override_ratio(project, None, "display-name", 8, "a" * 64)
        with self.assertRaises(CaptureError):
            part = {"powertrain": [["type", "name"], ["shaft", "drive_reduction", "gearbox", 1, {"gearRatio": 7.5}]]}
            mark_revision({"vehicles/test/test.jbeam": json.dumps({"test": part}).encode()},
                          dict(model="test", vehicle_directory="vehicles/test", api_variant=result))

    def test_saved_capture_checks_assembly_configuration_of_each_geometry_index(self):
        from vehicle_capture import publish_vehicle
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            components = []
            for name in ("frame", "wheel"):
                folder = root / name
                folder.mkdir()
                (folder / "geometry.json").write_text(json.dumps({"Configuration": "Default", "Meshes": []}))
                components.append({"Id": name, "GeometryDirectory": str(folder)})
            project = root / "project.json"
            project.write_text(json.dumps({"Version": 3, "Components": components}))
            for geometry in ({"Configuration": "Other", "Meshes": []}, {"Meshes": []}):
                (root / "wheel/geometry.json").write_text(json.dumps(geometry))
                with self.assertRaises(CaptureError) as error:
                    publish_vehicle(project, "Default", root / "capture")
                self.assertEqual(error.exception.diagnostic["code"], "wrong_configuration")
                self.assertFalse((root / "capture").exists())

    def test_preexisting_cancel_and_wrong_capture_never_publish(self):
        from vehicle_capture import build_vehicle
        fixture = PIPELINE.parents[1] / "tests/fixtures/capture-v1/capture.json"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cancel = root / "cancel"
            cancel.touch()
            with self.assertRaises(CaptureError) as stopped:
                build_vehicle(fixture, "0" * 64, root / "output", cancel_file=cancel)
            self.assertEqual(stopped.exception.diagnostic["code"], "cancelled")
            with self.assertRaises(CaptureError) as wrong:
                build_vehicle(fixture, "0" * 64, root / "output")
            self.assertEqual(wrong.exception.diagnostic["code"], "snapshot_mismatch")
            self.assertFalse((root / "output").exists())

    def test_runtime_requires_ge_and_vehicle_to_identify_the_same_spawn(self):
        from full_vehicle_worker import build
        from frame_harness.vehicle import analyze
        expected = dict(revision="A", deviceId="reduction", runtimeDevice="reduction", effectiveRatio=7)
        manifest = {"model": "same", "api_variant": expected}
        completion = dict(status="cancelled", job_id="job", session_id="run", api_observed=dict(expected, vehicleId=5))
        with tempfile.TemporaryDirectory() as directory:
            witness = Path(directory) / "spawn.json"
            spawn = dict(model="same", job_id="job", session_id="run", vehicleId=5)
            for different in [None, {"model": "other"}, {"job_id": "old"}, {"session_id": "old"}, {"vehicleId": 4}, {}]:
                if different is not None:
                    witness.write_text(json.dumps(dict(spawn, **different)))
                result = analyze(directory, manifest, "settle", completion)
                self.assertEqual(result["recording_status"], "cancelled" if different == {} else "rejected")

    def test_legacy_recording_requires_original_build_pin(self):
        import runtime_record
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = json.dumps({"api_variant": {"revision": "A"}}).encode()
            (root / "manifest.json").write_bytes(manifest)
            record = {"component_manifest_sha256": hashlib.sha256(manifest).hexdigest(), "zip_sha256": "new-zip"}
            with patch.object(runtime_record, "completed_build", return_value=(record, root/"unused.zip")):
                args = (root, "A", "acceleration", root, root/"profile", root/"recording")
                with self.assertRaisesRegex(ValueError, "original capture-build.json"):
                    runtime_record.record(*args)
                (root/"capture-build.json").write_text(json.dumps({"revision": "A", "zipSha256": "old-zip"}))
                with self.assertRaisesRegex(ValueError, "does not identify"):
                    runtime_record.record(*args)
                self.assertFalse((root/"recording").exists())

    def test_runtime_keeps_pre_spawn_failure_reason(self):
        from full_vehicle_worker import build
        from frame_harness.vehicle import analyze
        with tempfile.TemporaryDirectory() as directory:
            result = analyze(directory, {"api_variant": {"revision": "A"}}, "acceleration",
                             {"status": "failed", "reason": "Insufficient development space"})
        self.assertEqual(result["recording_status"], "failed")
        self.assertEqual(result["reason"], "Insufficient development space")
        self.assertEqual(result["api_observed"], {})

    def test_failed_recording_after_spawn_keeps_recorder_cause_without_accepting_identity(self):
        from full_vehicle_worker import build
        from frame_harness.vehicle import analyze, finite_completion
        expected = dict(revision="A", deviceId="reduction", runtimeDevice="drive_reduction", effectiveRatio=8)
        spawn = dict(job_id="job", session_id="session", vehicleId=5, model="same")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "spawn.json").write_text(json.dumps(spawn))
            manifest = {"api_variant": expected, "model": "same"}
            invalid = finite_completion(dict(spawn, status="failed", api_observed=dict(expected, vehicleId=5),
                                             final_node_positions={"a": [float("inf"), 0, 0]}))
            for failure in (invalid, dict(status="failed", reason="Physics recording stalled")):
                result = analyze(folder, manifest, "settle", failure)
                self.assertEqual(result["reason"], failure["reason"])
                self.assertEqual(result["recording_status"], "rejected")
                self.assertEqual(result["qualification_status"], "not_qualified")
                self.assertEqual(result["api_observed"], {})
            for completion in (dict(spawn, status="completed", reason="ignored"),
                               dict(spawn, status="failed", reason="ignored",
                                    api_observed=dict(expected, revision="B", vehicleId=5))):
                result = analyze(folder, manifest, "settle", completion)
                self.assertEqual(result["recording_status"], "rejected")
                self.assertIn("revision or effective ratio", result["reason"])

    def test_analysis_rejects_same_model_wrong_revision_even_if_recording_claims_completion(self):
        from full_vehicle_worker import build  # Loads the shipping worker dependencies.
        from frame_harness.vehicle import analyze
        expected = dict(revision="B", deviceId="reduction", runtimeDevice="drive_reduction", effectiveRatio=7)
        observed = dict(expected, revision="A", vehicleId=5)
        with tempfile.TemporaryDirectory() as folder:
            spawn = dict(job_id="job", session_id="session", vehicleId=5, model="same")
            (Path(folder) / "spawn.json").write_text(json.dumps(spawn))
            result = analyze(folder, {"api_variant": expected, "model": "same"}, "settle",
                             {"status": "completed", "job_id": "job", "session_id": "session", "api_observed": observed})
        self.assertEqual(result["recording_status"], "rejected")
        self.assertEqual(result["api_observed"]["revision"], "A")
