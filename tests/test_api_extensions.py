import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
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
    def test_completed_build_rejects_replaced_receipt(self):
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            root = Path(tmp)
            job = harness_jobs.submit(db, "build", {"plan":{"operation":"build.run"}})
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
            job = harness_jobs.submit(db, "working", {"plan":{"operation":"build.run"}})
            (root/job).mkdir()
            (root/job/"executor.log").write_bytes(b'CAD_PROGRESS {"phase":"wrapping"}\nCAD_PROGRESS {')
            self.assertEqual(harness_jobs.read_job(root, job)["progress"]["phase"], "wrapping")

    def test_parent_cancellation_only_reaches_its_child(self):
        with tempfile.TemporaryDirectory() as tmp, closing(harness_jobs.connect(Path(tmp))) as db:
            parent, child, other = [harness_jobs.submit(db,k,{"plan":{}}) for k in ("parent","child","other")]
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

    def test_sweep_rejects_invalid_ratio_before_build(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            sweep_jobs.request(argparse.Namespace(values=[7,float("nan")], repeats=1))
