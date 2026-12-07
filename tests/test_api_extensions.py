import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import shutil
import tempfile
import unittest
from unittest.mock import patch

PIPELINE = Path(__file__).resolve().parents[1] / "beamng.cad/FramePipeline"
sys.path.insert(0, str(PIPELINE))
import build_jobs
import harness_jobs
import scene_runtime
import sweep_jobs


class ExtensionTests(unittest.TestCase):
    manifest = PIPELINE.parents[1] / "tests/fixtures/capture-v1/capture.json"

    def prepared_build(self):
        pin = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        return build_jobs.PreparedBuild(self.manifest, pin, "rearReduction", 7)

    def test_only_issued_build_and_sweep_requests_enter_the_store(self):
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            for operation in ("build.run", "sweep.run"):
                with self.assertRaisesRegex(TypeError, "created by its owner"):
                    harness_jobs.submit_prepared_job(db, "invalid", {"plan": {"operation": operation}})
            with self.assertRaises(ValueError):
                build_jobs.PreparedBuild(self.manifest, None, "rearReduction", 7)
            with self.assertRaises(ValueError):
                build_jobs.PreparedBuild(self.manifest, "wrong", "rearReduction", 7)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
            pin = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
            args = argparse.Namespace(manifest=self.manifest, snapshot=pin, device="rearReduction", cgal=None,
                                      repeats=1, values=[7, 8], scenario="acceleration", no_ui=True,
                                      package=None, startup_timeout=None, game=Path(tmp), profile=Path(tmp))
            sweep = sweep_jobs.PreparedSweep(args)
            args.values[0] = 99
            with self.assertRaises(AttributeError):
                sweep.payload = "{}"
            key = harness_jobs.submit_prepared_job(db, "sweep", sweep)
            self.assertEqual(harness_jobs.status(db, key)["plan"]["values"], [7, 8])
            self.assertEqual(harness_jobs.submit_prepared_job(db, "sweep", sweep), key)

    def test_preexisting_build_retries_through_cli_without_a_new_worker(self):
        pin = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        metadata = json.loads(self.manifest.read_bytes())
        legacy = {"manifest": str(self.manifest.resolve()), "cgal": None, "plan": {
            "operation": "build.run", "version": 1, "snapshot": pin, "projectId": metadata["projectId"],
            "configuration": metadata["configuration"], "deviceId": "rearReduction", "requestedRatio": 7.0}}
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            key = hashlib.sha256(b"historical").hexdigest()
            with db:
                db.execute("INSERT INTO jobs(id,request,state) VALUES(?,?,'completed')",
                           (key, harness_jobs.canonical(legacy)))
            data = subprocess.check_output([sys.executable, "-B", str(PIPELINE / "harness_jobs.py"), "build.run",
                                            "--store", tmp, "--request-id", "historical", "--manifest", str(self.manifest),
                                            "--snapshot", pin, "--device", "rearReduction", "--ratio", "7"])
            status = json.loads(data)
            self.assertEqual((status["jobId"], status["state"], status["plan"]), (key, "completed", legacy["plan"]))
            self.assertFalse((Path(tmp) / key / "worker.log").exists())

    def test_new_build_checks_payload_and_retry_keeps_original_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            inputs = directory / "inputs"
            shutil.copytree(self.manifest.parent, inputs)
            manifest = inputs / "capture.json"
            pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
            request = build_jobs.PreparedBuild(manifest, pin, "rearReduction", 7)
            with closing(harness_jobs.connect(directory / "jobs")) as db:
                job = harness_jobs.submit_prepared_job(db, "first", request)
                mesh = inputs / "panel/panel.stl"
                mesh.write_bytes(b"replaced")
                self.assertEqual(harness_jobs.submit_prepared_job(db, "first", request), job)
                with self.assertRaisesRegex(ValueError, "changed_artifact"):
                    harness_jobs.submit_prepared_job(db, "second", request)
                self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
                self.assertEqual(mesh.read_bytes(), b"replaced")

    def test_completed_build_rejects_replaced_receipt(self):
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            root = Path(tmp)
            job = harness_jobs.submit_prepared_job(db, "build", self.prepared_build())
            directory = root / job / "package"
            directory.mkdir(parents=True)
            receipt = directory / "capture-build.json"
            receipt.write_bytes(b"{}")
            with patch.object(build_jobs,"verify_package",return_value={}):
                build_jobs.execute_build(db, directory.parent, {"plan":{}}, None)
                receipt.write_bytes(b"{ }")
                with self.assertRaisesRegex(ValueError, "original committed"):
                    build_jobs.execute_build(db, directory.parent, {"plan":{}}, None)
                with self.assertRaisesRegex(ValueError, "committed job"):
                    build_jobs.build_result(db, root, {"jobId":job,"state":"completed","plan":{}})

    def test_progress_skips_interrupted_write(self):
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            root = Path(tmp)
            job = harness_jobs.submit_prepared_job(db, "working", self.prepared_build())
            (root/job).mkdir()
            (root/job/"executor.log").write_bytes(b'CAD_PROGRESS {"phase":"wrapping"}\nCAD_PROGRESS {')
            self.assertEqual(harness_jobs.read_job(root, job)["progress"]["phase"], "wrapping")

    def test_parent_cancellation_only_reaches_its_child(self):
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            parent, child, other = [harness_jobs.submit_prepared_job(db,k,self.prepared_build()) for k in ("parent","child","other")]
            harness_jobs.cancel(db,parent)
            self.assertTrue(harness_jobs.Cancellation(db,child,parent).is_set())
            self.assertFalse(harness_jobs.Cancellation(db,other).is_set())

    def test_scene_rejects_wrong_session_revision_or_tampered_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root/"trace.json"
            trace.write_bytes(b"[]")
            meta = root/"scene.json"
            meta.write_text(json.dumps(dict(units={"t":"s"},timeBase="simulation time",vehicles=[
                dict(vehicleSessionId="s/1",revision="A",telemetry=trace.name,telemetrySha256=hashlib.sha256(b"[]").hexdigest())])))
            read = lambda session, rev: scene_runtime.inspect_scene(meta,session,"telemetry",revision=rev)
            self.assertEqual(read("s/1","A")["samples"],[])
            with self.assertRaisesRegex(ValueError,"absent"): read("s/2","A")
            with self.assertRaisesRegex(ValueError,"different revision"): read("s/1","B")
            trace.write_bytes(b"[1]")
            with self.assertRaisesRegex(ValueError,"hash"): read("s/1","A")
            with self.assertRaisesRegex(ValueError,"receipt differs"):
                scene_runtime.inspect_scene(meta,"s/1","summary",receipt_hash="0"*64)

    def test_drive_blocks_unsupported_requests_before_launch(self):
        for req in ({"noGPU":True},{"physicsHz":4000},{"nativeAPI":True}):
            with self.assertRaisesRegex(ValueError,"scene.runTech"):
                scene_runtime.requirements({"requirements":req},"BeamNG.drive",True,False)

    def test_sweep_submits_a_package_verified_vehicle_child(self):
        pin = {"revision": "A", "zipSha256": "zip", "implementation": "protocol",
               "scorerEnvironment": {"python": "fixture"}}
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            package = str(Path(tmp) / "vehicle")
            sweep = dict(pin, values=[7], scenario="acceleration", repeats=1, noUI=True,
                         packages=[dict(package=package, revision="A", zipSha256="zip")])
            request = dict(plan=dict(sweep, operation="sweep.run"), game=tmp, profile=tmp)
            parent = harness_jobs.submit_prepared_job(db, "parent", self.prepared_build())
            with patch.object(sweep_jobs, "verify_package", return_value=pin), \
                    patch.object(harness_jobs, "plan", return_value=pin) as planner, \
                    patch.object(harness_jobs, "execute", return_value={"state":"completed"}):
                sweep_jobs.execute_sweep(db, Path(tmp), parent, request, harness_jobs.Cancellation(db, parent, None))
            planner.assert_called_once_with(package, "A", "acceleration", 1, no_ui=True)
            data, = db.execute("SELECT request FROM jobs WHERE id != ?", (parent,)).fetchone()
            stored = json.loads(data)
            self.assertEqual((stored["parentJob"], stored["package"], stored["plan"]), (parent, package, pin))

    def test_sweep_rejects_invalid_ratio_before_build(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            sweep_jobs.PreparedSweep(argparse.Namespace(values=[7,float("nan")], repeats=1))
