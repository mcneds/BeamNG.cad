"""Offline authoring pins existing owners and refuses unsafe or ambiguous controls."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "beamng.cad/FramePipeline"
FIXTURE = ROOT / "tests/fixtures/offline-experiments"
sys.path.insert(0, str(PIPELINE))
import capture_variant
import experiment_authoring as authoring
import harness_jobs
import sweep_jobs
import telemetry_import


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(path):
    return {item.relative_to(path).as_posix(): sha(item) if item.is_file() else None for item in path.rglob("*")}


class ExperimentAuthoringTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        shutil.copytree(FIXTURE / "capture", self.inputs / "capture")
        self.spec = json.loads((FIXTURE / "authoring-experiment.json").read_bytes())
        self.manifest = self.inputs / self.spec["capture"]["manifest"]

    def prepare(self, spec=None, output=None):
        return authoring.prepare_experiment(self.spec if spec is None else spec, base_dir=self.inputs, output=output)

    def repin_project(self, project, definition=None):
        project_path = self.manifest.with_name("project.json")
        project_path.write_text(json.dumps(project))
        manifest = json.loads(self.manifest.read_bytes())
        manifest["files"][0]["sha256"] = sha(project_path)
        if definition is not None:
            path = self.manifest.with_name("definition.json")
            path.write_text(json.dumps(definition))
            manifest["files"].append(dict(id="definition", kind="reviewed-definition", path=path.name, sha256=sha(path)))
        self.manifest.write_text(json.dumps(manifest))
        self.spec["capture"]["snapshot"] = sha(self.manifest)

    def test_sweep_is_read_only_deterministic_portable_and_uses_existing_owner(self):
        before, original = tree(self.inputs), deepcopy(self.spec)
        with patch.object(harness_jobs, "connect", side_effect=AssertionError("opened a job store")), \
                patch.object(harness_jobs, "execute", side_effect=AssertionError("executed a job")), \
                patch.object(harness_jobs, "record", side_effect=AssertionError("started native recording")):
            first = self.prepare()
            second = self.prepare(output=self.root / "prepared")
        self.assertEqual(first, second)
        self.assertEqual((self.spec, tree(self.inputs)), (original, before))
        self.assertEqual(first["request"]["plan"]["values"], [7, 8, 9])
        self.assertEqual([point["effectiveRatio"] for point in first["points"]], [-7, -8, -9])
        self.assertEqual(first["nextOperation"], "sweep.run")
        self.assertFalse(first["submitted"])
        self.assertEqual(first["qualificationStatus"], "not_qualified")
        self.assertFalse({"game", "profile", "jobId"} & first["request"].keys())
        stored = self.root / "prepared/experiment.json"
        self.assertEqual(json.loads(stored.read_bytes()), first)
        self.assertEqual((stored.parent / "receipt.sha256").read_text().strip(), sha(stored))
        self.assertEqual(json.loads((stored.parent / "plan.json").read_bytes()), first["request"]["plan"])
        self.assertEqual(first["submission"]["planArgument"], "--plan")
        self.assertFalse(list(self.root.rglob("jobs.sqlite3")))

        args = argparse.Namespace(manifest=self.manifest, snapshot=self.spec["capture"]["snapshot"], device="rearReduction",
                                  values=[7, 8, 9], scenario="acceleration", repeats=2, no_ui=True, cgal=None,
                                  package=None, startup_timeout=None, game=self.root / "game", profile=self.root / "profile")
        native_request = json.loads(sweep_jobs.PreparedSweep(args).payload)
        self.assertEqual(native_request["plan"], first["request"]["plan"])
        relocated = self.root / "relocated"
        shutil.copytree(self.inputs, relocated)
        again = authoring.prepare_experiment(self.spec, base_dir=relocated)
        self.assertEqual(again["experimentId"], first["experimentId"])
        self.assertNotEqual(again["request"]["manifest"], first["request"]["manifest"])

    def sweep_args(self, values=None, packages=None):
        return argparse.Namespace(manifest=self.manifest, snapshot=self.spec["capture"]["snapshot"],
                                  device="rearReduction", values=[7., 8., 9.] if values is None else values,
                                  scenario="acceleration", repeats=2, no_ui=True, cgal=None, package=packages,
                                  startup_timeout=None, game=self.root / "game", profile=self.root / "profile")

    def test_saved_sweep_roundtrip_preserves_pins_and_refuses_boolean_or_changed_implementation(self):
        saved = self.prepare()["request"]["plan"]
        before = tree(self.root)
        prepared = sweep_jobs.PreparedSweep.from_saved(self.sweep_args(), saved)
        self.assertEqual(json.loads(prepared.payload)["plan"], saved)
        self.assertIs(type(json.loads(prepared.payload)["plan"]["values"][0]), int)
        for key, changed in (("implementation", "0" * 64), ("values", [7, 8, 10]), ("version", True),
                             ("configuration", "Other"), ("noUI", 1), ("repeats", 3)):
            forged = dict(saved, **{key: changed})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "changed since planning"):
                sweep_jobs.PreparedSweep.from_saved(self.sweep_args(), forged)
        with patch("numpy.__version__", "changed"), self.assertRaisesRegex(ValueError, "changed since planning"):
            sweep_jobs.PreparedSweep.from_saved(self.sweep_args(), saved)
        saved["values"][0] = 99
        self.assertEqual(json.loads(prepared.payload)["plan"]["values"], [7, 8, 9])
        self.assertEqual(tree(self.root), before)

    def test_sweep_cli_rejects_changed_pins_and_artifacts_before_creating_store(self):
        saved = self.prepare()["request"]["plan"]
        pinned = self.root / "sweep-plan.json"
        store = self.root / "jobs"
        command = [sys.executable, "-B", str(PIPELINE / "harness_jobs.py"), "sweep.run", "--plan", str(pinned),
                   "--manifest", str(self.manifest), "--snapshot", self.spec["capture"]["snapshot"],
                   "--device", "rearReduction", "--values", "7", "8", "9", "--repeats", "2", "--no-ui",
                   "--game", str(self.root / "game"), "--profile", str(self.root / "profile"),
                   "--store", str(store), "--request-id", "must-refuse"]
        for key, changed in (("implementation", "0" * 64), ("values", [7, 8, 10]), ("version", True),
                             ("configuration", "Other"), ("scorerEnvironment", {"python": "changed"})):
            with self.subTest(key=key):
                pinned.write_text(json.dumps(dict(saved, **{key: changed})))
                before = tree(self.root)
                result = subprocess.run(command, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("changed since planning", json.loads(result.stdout)["error"])
                self.assertEqual(tree(self.root), before)
        pinned.write_text(json.dumps(saved))
        project = self.manifest.with_name("project.json")
        project.write_bytes(project.read_bytes() + b" ")
        before = tree(self.root)
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("changed_artifact", json.loads(result.stdout)["error"])
        self.assertEqual(tree(self.root), before)
        self.assertFalse(store.exists())

    def test_decimal_ranges_are_inclusive_bounded_and_keep_requested_order(self):
        del self.spec["sweep"]["values"]
        for span, expected in ((dict(start=.1, stop=.3, step=.1), [.1, .2, .3]),
                               (dict(start=9, stop=7, step=-1), [9, 8, 7]),
                               (dict(start=8, stop=8, step=1), [8])):
            with self.subTest(span=span):
                self.spec["sweep"]["range"] = span
                self.assertEqual(self.prepare()["request"]["plan"]["values"], expected)
        for span in (dict(start=1, stop=2, step=.3), dict(start=1, stop=2, step=0),
                     dict(start=1, stop=2, step=-1), dict(start=1, stop=1e308, step=1e-308),
                     dict(start=1, stop=2, step=True), dict(start=0, stop=2, step=1)):
            with self.subTest(span=span):
                self.spec["sweep"]["range"] = span
                before = tree(self.root)
                with self.assertRaises(ValueError):
                    self.prepare(output=self.root / "refused")
                self.assertEqual(tree(self.root), before)

    def test_schema_refusals_do_not_create_output_or_change_inputs(self):
        cases = []
        for section, key, value in ((None, "version", True), (None, "unexpected", 3),
                                    ("scenario", "protocol", "custom/v1"), ("scenario", "name", "slalom"),
                                    ("scenario", "runtime", "BeamNG.tech"), ("scenario", "repeats", True),
                                    ("scenario", "repeats", 101), ("scenario", "noUI", 1),
                                    ("scenario", "requestedScore", "straight_heading"),
                                    ("sweep", "parameter", "arbitrarySetting"), ("sweep", "unit", "rpm"),
                                    ("sweep", "values", []), ("sweep", "values", [7, 7]),
                                    ("sweep", "values", [True]), ("sweep", "values", [0]),
                                    ("sweep", "values", [float("nan")]), ("sweep", "values", [float("inf")]),
                                    ("sweep", "values", [10 ** 400]), ("sweep", "values", ["7"]),
                                    ("sweep", "values", list(range(1, 258)))):
            candidate = deepcopy(self.spec)
            (candidate if section is None else candidate[section])[key] = value
            cases.append(candidate)
        too_many = deepcopy(self.spec)
        too_many["scenario"]["repeats"] = 100
        too_many["sweep"]["values"] = list(range(1, 43))
        cases.append(too_many)
        before = tree(self.root)
        for candidate in cases:
            with self.subTest(candidate=candidate):
                with self.assertRaises(ValueError):
                    self.prepare(candidate, self.root / "refused")
                self.assertEqual(tree(self.root), before)

    def test_wrong_capture_configuration_identity_and_changed_artifact_refuse(self):
        for key, wrong in (("configuration", "Other"), ("projectId", "a" * 32), ("snapshot", "0" * 64)):
            candidate = deepcopy(self.spec)
            candidate["capture"][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.prepare(candidate, self.root / "refused")
        self.assertFalse((self.root / "refused").exists())
        self.manifest.with_name("project.json").write_text("{}")
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, "changed_artifact"):
            self.prepare(output=self.root / "refused")
        self.assertEqual(tree(self.root), before)

    def test_unknown_device_or_wrong_joint_configuration_is_refused_before_publish(self):
        self.spec["sweep"]["deviceId"] = "display-name"
        with self.assertRaisesRegex(ValueError, "unsupported_override"):
            self.prepare(output=self.root / "refused")
        self.spec["sweep"]["deviceId"] = "rearReduction"
        project = json.loads(self.manifest.with_name("project.json").read_bytes())
        project["JointWorkspace"]["ScanConfiguration"] = "Other"
        self.repin_project(project)
        with self.assertRaisesRegex(ValueError, "configuration"):
            self.prepare(output=self.root / "refused")
        project["JointWorkspace"]["ScanConfiguration"] = self.spec["capture"]["configuration"]
        project["Driveline"]["devices"][0]["parameters"]["direction"] = 0
        self.repin_project(project)
        with self.assertRaisesRegex(ValueError, "direction"):
            self.prepare(output=self.root / "refused")
        self.assertFalse((self.root / "refused").exists())

    def test_pinned_geometry_from_another_configuration_is_refused(self):
        path = self.manifest.parent / "panel/geometry.json"
        geometry = json.loads(path.read_bytes())
        geometry["Configuration"] = "Other"
        path.write_text(json.dumps(geometry))
        manifest = json.loads(self.manifest.read_bytes())
        next(entry for entry in manifest["files"] if entry["kind"] == "geometry")["sha256"] = sha(path)
        self.manifest.write_text(json.dumps(manifest))
        self.spec["capture"]["snapshot"] = sha(self.manifest)
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, "geometry.*configuration"):
            self.prepare(output=self.root / "refused")
        self.assertEqual(tree(self.root), before)

    def test_template_validation_uses_captured_bytes_and_never_rewrites_them(self):
        project = json.loads(self.manifest.with_name("project.json").read_bytes())
        del project["Driveline"]
        project["JointWorkspace"] = {"Mode": "legacy"}
        project["TemplateDefinitionPath"] = "unavailable/source/definition.json"
        definition = {"parameters": {"rear_reduction": 8}}
        self.repin_project(project, definition)
        self.spec["sweep"]["deviceId"] = "rearReduction"
        before = tree(self.inputs)
        prepared = self.prepare()
        self.assertEqual([point["effectiveRatio"] for point in prepared["points"]], [7, 8, 9])
        self.assertEqual(tree(self.inputs), before)
        inspected = capture_variant.describe_ratio_override(project, "rearReduction", 7, definition=definition)
        self.assertEqual(inspected["baselineRatio"], 8)
        self.assertEqual(definition["parameters"]["rear_reduction"], 8)

    def test_preview_and_capture_edit_share_signed_ratio_without_mutating_inputs(self):
        project = json.loads(self.manifest.with_name("project.json").read_bytes())
        before = deepcopy(project)
        preview = capture_variant.describe_ratio_override(project, "rearReduction", 7)
        request = dict(parentSnapshot=self.spec["capture"]["snapshot"], changes=[
            dict(parameter="finalDriveRatio", deviceId="rearReduction", value=7)])
        child, definition = capture_variant._apply_configuration(project, None, request)
        self.assertEqual(project, before)
        self.assertIsNone(definition)
        self.assertEqual(preview, dict(deviceId="rearReduction", runtimeDevice="drive_rearReduction",
                                     baselineRatio=8, requestedRatio=7, effectiveRatio=-7))
        device = next(d for d in child["Driveline"]["devices"] if d["id"] == "rearReduction")
        self.assertEqual(device["parameters"]["gearRatio"], 7)
        self.assertEqual(device["parameters"]["direction"], -1)
        staged = deepcopy(project)
        applied = capture_variant.override_ratio(staged, self.root, "rearReduction", 7,
                                                  self.spec["capture"]["snapshot"])
        self.assertEqual(applied, dict(snapshot=self.spec["capture"]["snapshot"], **preview))
        self.assertEqual(staged, child)

    def test_preview_and_capture_mutation_refuse_invalid_ratios_without_edits(self):
        project = json.loads(self.manifest.with_name("project.json").read_bytes())
        before = deepcopy(project)
        for value in (True, "7", None, 0, -1, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "invalid_ratio"):
                    capture_variant.describe_ratio_override(project, "rearReduction", value)
                with self.assertRaisesRegex(ValueError, "invalid_ratio"):
                    capture_variant.override_ratio(project, self.root, "rearReduction", value,
                                                   self.spec["capture"]["snapshot"])
                self.assertEqual(project, before)

    def make_package(self):
        import vehicle_revisions
        project = json.loads(self.manifest.with_name("project.json").read_bytes())
        model = project["Identity"]["namespace"]
        part = dict(slotType="main", nodes=[["id", "posX", "posY", "posZ"], ["n0", 0, 0, 0, {"nodeWeight": 1}]],
                    beams=[["id1:", "id2:"]], powertrain=[["type", "name", "inputName", "inputIndex"],
                    ["shaft", "drive_rearReduction", "dummy", 0, {"gearRatio": -8}]])
        prefix = "vehicles/" + model + "/"
        contents = {prefix + model + ".jbeam": vehicle_revisions.canonical({model: part}),
                    prefix + model + ".dae": b"<COLLADA/>",
                    **{prefix + name: b"{}" for name in ("main.materials.json", "base.pc", "info.json", "info_base.json")}}
        variant = dict(snapshot=self.spec["capture"]["snapshot"],
                       **capture_variant.describe_ratio_override(project, "rearReduction", 8))
        manifest = dict(kind="exported_vehicle", version=1, model=model, vehicle_directory=prefix[:-1],
                        component_parts={}, nodes={}, expected_dry_mass_kg=1, api_variant=variant)
        package = self.root / "package"
        vehicle_revisions.package_revision(package, project, manifest, contents, {}, "", "Synthetic offline API fixture")
        emitted = json.loads((package / "manifest.json").read_bytes())
        del self.spec["sweep"]
        self.spec["vehicle"] = dict(package=str(package), revision=emitted["api_variant"]["revision"])
        return package

    def test_vehicle_plan_checks_real_package_and_revalidates_saved_owner_plan(self):
        package = self.make_package()
        first = self.prepare()
        self.assertEqual(first["nextOperation"], "test.run")
        self.assertEqual(first["association"]["revision"], self.spec["vehicle"]["revision"])
        self.spec["vehicle"]["savedPlan"] = first["request"]["plan"]
        self.assertEqual(self.prepare(), first)
        for key, wrong in (("revision", "0" * 64), ("implementation", "0" * 64),
                           ("repeats", 3), ("effectiveRatio", 8)):
            candidate = deepcopy(self.spec)
            candidate["vehicle"]["savedPlan"][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.prepare(candidate, self.root / "refused")
        candidate = deepcopy(self.spec)
        candidate["scenario"]["noUI"] = False
        with self.assertRaisesRegex(ValueError, "runtime mode"):
            self.prepare(candidate, self.root / "refused")
        archive = next((package / "work/dist").glob("*.zip"))
        archive.write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "ZIP has changed"):
            self.prepare(output=self.root / "refused")
        self.assertFalse((self.root / "refused").exists())

    def test_saved_sweep_verifies_prebuilt_package_before_issuing_owned_request(self):
        package = self.make_package()
        build = json.loads((package / "static_frame_build.json").read_bytes())
        receipt = dict(revision=self.spec["vehicle"]["revision"], snapshot=self.spec["capture"]["snapshot"],
                       deviceId="rearReduction", requestedRatio=8, zipSha256=build["zip_sha256"])
        (package / "capture-build.json").write_text(json.dumps(receipt))
        args = self.sweep_args(values=[8], packages=[package])
        saved = json.loads(sweep_jobs.PreparedSweep(args).payload)["plan"]
        args.values = [8.0]
        accepted = sweep_jobs.PreparedSweep.from_saved(args, saved)
        self.assertEqual(json.loads(accepted.payload)["plan"], saved)
        self.assertEqual(saved["packages"][0]["revision"], self.spec["vehicle"]["revision"])
        receipt["zipSha256"] = "0" * 64
        (package / "capture-build.json").write_text(json.dumps(receipt))
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, "original build receipt"):
            sweep_jobs.PreparedSweep.from_saved(args, saved)
        self.assertEqual(tree(self.root), before)

    def test_vehicle_from_another_capture_snapshot_is_refused(self):
        self.make_package()
        project = json.loads(self.manifest.with_name("project.json").read_bytes())
        project["Driveline"]["devices"][0]["parameters"]["gearRatio"] = 9
        self.repin_project(project)
        with self.assertRaisesRegex(ValueError, "snapshot"):
            self.prepare(output=self.root / "refused")
        self.assertFalse((self.root / "refused").exists())

    def test_json_path_resolves_relative_inputs_and_duplicate_fields_refuse(self):
        path = self.inputs / "experiment.json"
        path.write_text(json.dumps(self.spec))
        self.assertEqual(authoring.prepare_experiment(path), self.prepare())
        path.write_text('{"version":1,"version":1}')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            authoring.prepare_experiment(path, output=self.root / "refused")
        output = self.root / "existing"
        output.mkdir()
        (output / "keep.txt").write_text("unchanged")
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.prepare(output=output)
        self.assertEqual(tree(self.root), before)


class ReplayPreparationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.mapping = json.loads((FIXTURE / "replay-mapping.json").read_bytes())
        self.recording = self.root / "imported"
        telemetry_import.import_recording(FIXTURE / "replay-controls.csv", self.mapping, self.recording)
        self.spec = dict(format="beamng.cad.replay-request", version=1,
                         recording=dict(path=str(self.recording), receiptSha256=sha(self.recording / "reduction.json")),
                         association=deepcopy(self.mapping["association"]), controls=["steer", "throttle", "brake", "clutch"],
                         units=dict(t="s", steer="1", throttle="1", brake="1", clutch="1"))

    def test_csv_import_to_pinned_replay_preserves_signs_and_has_no_native_executor(self):
        self.spec["window"] = dict(start=.1, end=.3, unit="s")
        before = tree(self.recording)
        with patch.object(harness_jobs, "connect", side_effect=AssertionError("opened a job store")), \
                patch.object(harness_jobs, "record", side_effect=AssertionError("started native recording")):
            reply = authoring.prepare_replay(self.spec, output=self.root / "replay")
        np.testing.assert_allclose(reply["samples"], [[0, .1, .2, 0, .5], [.1, -.1, .4, 0, 0], [.2, 0, 0, .7, 0]])
        self.assertEqual(reply["coordinates"]["steer"], "right")
        self.assertEqual(reply["sourceTimeRange"], dict(start=.1, end=.3, unit="s"))
        self.assertEqual(reply["sampleCount"], 3)
        self.assertEqual(reply["associationKind"], "declared_target")
        self.assertEqual(reply["provenance"]["kind"], "synthetic")
        self.assertEqual(reply["nativeReplay"]["status"], "unsupported")
        self.assertEqual(reply["qualificationStatus"], "not_qualified")
        self.assertFalse(reply["submitted"])
        self.assertEqual(reply["interpolation"], "none")
        self.assertEqual(tree(self.recording), before)
        stored = self.root / "replay/replay.json"
        self.assertEqual(json.loads(stored.read_bytes()), reply)
        self.assertEqual((stored.parent / "receipt.sha256").read_text().strip(), sha(stored))
        self.assertEqual(authoring.prepare_replay(self.spec), reply)

    def test_changed_receipt_payload_or_association_has_no_output(self):
        before = tree(self.root)
        for key, wrong in (("revision", "f" * 64), ("snapshot", "f" * 64),
                           ("projectId", "f" * 32), ("configuration", "Other")):
            candidate = deepcopy(self.spec)
            candidate["association"][key] = wrong
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                authoring.prepare_replay(candidate, output=self.root / "refused")
            self.assertEqual(tree(self.root), before)
        self.spec["recording"]["receiptSha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "expected SHA-256"):
            authoring.prepare_replay(self.spec, output=self.root / "refused")
        self.spec["recording"]["receiptSha256"] = sha(self.recording / "reduction.json")
        (self.recording / "channels.npz").write_bytes(b"replaced")
        changed = tree(self.root)
        with self.assertRaisesRegex(ValueError, "channels differ"):
            authoring.prepare_replay(self.spec, output=self.root / "refused")
        self.assertEqual(tree(self.root), changed)

    def test_bad_channel_unit_window_or_unbounded_size_refuses_without_writes(self):
        candidates = []
        for key, value in (("controls", ["rpm"]), ("controls", ["steer", "steer"]), ("controls", []),
                           ("units", dict(t="s", steer="deg", throttle="1", brake="1", clutch="1")),
                           ("window", dict(start=.05, end=.3, unit="s")),
                           ("window", dict(start=0, end=.5, unit="s")),
                           ("window", dict(start=.2, end=.1, unit="s")),
                           ("window", dict(start=0, end=.2, unit="ms")),
                           ("window", dict(start=0, end=float("nan"), unit="s"))):
            candidate = deepcopy(self.spec)
            candidate[key] = value
            candidates.append(candidate)
        unpinned = deepcopy(self.spec)
        del unpinned["recording"]["receiptSha256"]
        candidates.append(unpinned)
        before = tree(self.root)
        for candidate in candidates:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                authoring.prepare_replay(candidate, output=self.root / "refused")
            self.assertEqual(tree(self.root), before)
        with patch.object(authoring, "MAX_REPLAY_SAMPLES", 3), self.assertRaisesRegex(ValueError, "samples"):
            authoring.prepare_replay(self.spec, output=self.root / "refused")
        self.assertEqual(tree(self.root), before)

    def test_missing_imported_control_and_out_of_range_control_are_not_filled_or_clamped(self):
        del self.mapping["channels"]["clutch"]
        missing = self.root / "missing"
        telemetry_import.import_recording(FIXTURE / "replay-controls.csv", self.mapping, missing)
        self.spec["recording"] = dict(path=str(missing), receiptSha256=sha(missing / "reduction.json"))
        with self.assertRaisesRegex(ValueError, "missing.*clutch"):
            authoring.prepare_replay(self.spec, output=self.root / "refused")
        source = self.root / "out-of-range.csv"
        source.write_text("time_ms,steering,pedal,brake,clutch\n0,0,1.1,0,0\n100,0,0,0,0\n")
        outside = self.root / "outside"
        telemetry_import.import_recording(source, self.mapping, outside)
        self.spec["recording"] = dict(path=str(outside), receiptSha256=sha(outside / "reduction.json"))
        self.spec["controls"].remove("clutch")
        del self.spec["units"]["clutch"]
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, "throttle.*within"):
            authoring.prepare_replay(self.spec, output=self.root / "refused")
        self.assertEqual(tree(self.root), before)


if __name__ == "__main__":
    unittest.main()
