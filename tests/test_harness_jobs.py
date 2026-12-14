"""Exercise the public job lifecycle, evidence joins and architecture catalog."""
import json
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "beamng.cad/FramePipeline"
sys.path.insert(0,str(PIPELINE))
import harness_jobs as jobs


class HarnessJobs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = jobs.connect(self.root)
        self.addCleanup(self.db.close)
        self.fixture = ROOT/"tests/fixtures/harness-v1"
        self.plan = json.loads((self.fixture/"plan.json").read_bytes())
        self.options = dict(game="game", profile="profile")
        with patch.object(jobs, "plan", return_value=self.plan):
            self.verified = jobs.VerifiedVehiclePlan.from_saved("package", self.plan)
            self.job = jobs.submit_vehicle(self.db, "first", self.verified, **self.options)

    def test_submit_requires_verified_package_and_owns_immutable_plan(self):
        with self.assertRaises(TypeError):
            jobs.submit_vehicle(self.db, "raw", self.plan, **self.options)
        with self.assertRaisesRegex(TypeError, "PreparedBuild"):
            jobs.submit_prepared_job(self.db, "raw", dict(plan=self.plan))
        with patch.object(jobs, "plan", return_value=self.plan):
            for forged in (dict(self.plan, revision="wrong"), dict(self.plan, repeats=True),
                           dict(self.plan, effectiveRatio=7), dict(self.plan, operation="build.run")):
                with self.assertRaisesRegex(ValueError, "changed since planning"):
                    jobs.submit_saved_vehicle(self.db, "forged", "package", forged, **self.options)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)
        numeric = dict(self.plan, effectiveRatio=float(self.plan["effectiveRatio"]))
        with patch.object(jobs, "plan", return_value=self.plan):
            numeric_job = jobs.submit_saved_vehicle(self.db, "numeric", "package", numeric, **self.options)
        self.assertEqual(jobs.submit_saved_vehicle(self.db, "numeric", "package", numeric, **self.options), numeric_job)
        exported = self.verified.as_dict()
        exported["scoreLimits"].clear()
        self.assertEqual(self.verified.as_dict(), self.plan)
        with self.assertRaises(AttributeError):
            self.verified.package = "different"
        with patch.object(jobs, "plan", side_effect=AssertionError("verified retry replanned")):
            self.assertEqual(jobs.submit_saved_vehicle(self.db, "first", "package", self.plan, **self.options), self.job)
            with self.assertRaisesRegex(ValueError, "different inputs"):
                jobs.submit_saved_vehicle(self.db, "first", "other-package", self.plan, **self.options)

    def package(self):
        keys = ("snapshot", "revision", "deviceId", "runtimeDevice", "effectiveRatio")
        variant = {key: self.plan[key] for key in keys}
        manifest = dict(api_variant=variant, model="fixture", config="base.pc", expected_dry_mass_kg=10)
        return {"zip_sha256": self.plan["zipSha256"]}, None, json.dumps(manifest).encode(), variant

    def recording(self, output, attempt_id=None):
        from frame_harness.vehicle import analyze
        output.mkdir()
        (output/"vehicle.csv").write_text("t,speed,relative_node_speed,broken,up_z,forward_speed\n" +
                                          "".join(f"{second},0,0,0,1,0\n" for second in range(26)))
        receipt = json.loads((self.fixture/"run-receipt.json").read_bytes())
        receipt["spawned"]["job_id"] = attempt_id or output.name
        receipt["spawned"]["model"] = "fixture"
        completion = dict(status="completed", samples=26, api_observed=receipt["observed"], **receipt["spawned"])
        manifest = json.loads(self.package()[2])
        job = dict(id=completion["job_id"], session_id=completion["session_id"], model=manifest["model"],
                   config=manifest["config"], scenario="acceleration", duration=25, manifest=manifest)
        (output / "job.json").write_text(json.dumps(job))
        (output / "build_manifest.json").write_text(json.dumps(manifest))
        (output / "spawn.json").write_text(json.dumps(receipt["spawned"]))
        (output / "completion.json").write_text(json.dumps(completion))
        (output / "compiled.json").write_text(json.dumps({"mass_kg": 10}))
        launch = dict(session_id=receipt["spawned"]["session_id"], argv=["BeamNG.drive.x64.exe"])
        (output / "session.json").write_text(json.dumps(launch))
        original = analyze(output, manifest, self.plan["scenario"], completion)
        checks = original["checks"]
        receipt.update(checks=checks, metrics=original["metrics"], runtime=jobs.recorded_runtime(output),
                       telemetrySha256=original["telemetry_sha256"],
                       numericalAcceptance=jobs.numerical_acceptance(checks, self.plan["scoreLimits"], True))
        (output / "result.json").write_text(json.dumps(original))
        (output/"run-receipt.json").write_text(json.dumps(receipt))

    def execute(self, runner):
        with patch.object(jobs,"plan",return_value=self.plan), patch.object(jobs,"record",side_effect=runner), \
                patch.object(jobs,"inspect_revision",return_value=self.package()), \
                patch.object(jobs,"protocol_digest",return_value=self.plan["implementation"]):
            return jobs.execute(self.db,self.root,self.job)

    def test_conflicting_and_concurrent_submission(self):
        def submit(_):
            with closing(jobs.connect(self.root)) as db:
                return jobs.submit_vehicle(db, "same", self.verified, **self.options)
        with patch.object(jobs, "plan", return_value=self.plan), ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(len(set(pool.map(submit,range(8)))),1)
        with self.assertRaisesRegex(ValueError,"different inputs"):
            jobs.submit_vehicle(self.db, "first", self.verified, game="game", profile="different")

    def test_cancel_between_repeats_and_retrieve_from_second_cli(self):
        def run(*args, **kwargs):
            status = jobs.read_job(self.root, self.job)
            self.assertEqual((status["state"], status["activeRepeat"]), ("running", 1))
            self.assertEqual(status["plan"], self.plan)
            self.recording(args[5], kwargs["attempt_id"])
            jobs.cancel(self.db,self.job)
        self.assertEqual(self.execute(run)["state"],"cancelled")
        read = subprocess.run([sys.executable,"-B",str(PIPELINE/"harness_jobs.py"),"test.result",
                               self.job,"--store",str(self.root)],capture_output=True,check=False)
        reply=json.loads(read.stdout)
        self.assertEqual((reply["state"],reply["recordedRepeats"]),("cancelled",1))
        self.assertEqual(reply["repeats"][0]["receipt"]["scenarioStatus"],"failed")

    def test_reconcile_committed_receipt_and_detect_tampering(self):
        folder=self.root/self.job
        folder.mkdir()
        with self.db:
            self.db.execute("INSERT INTO vehicle_attempts VALUES(?,?,?)", (self.job, 1, "ab" * 16))
        self.recording(folder/"repeat-1", "ab" * 16)
        with self.db:
            self.db.execute("UPDATE jobs SET state='running' WHERE id=?",(self.job,))
        seen=[]
        def run(*args,**kwargs):
            seen.append(args[5].name)
            self.recording(args[5], kwargs["attempt_id"])
        self.assertEqual(self.execute(run)["state"],"completed")
        self.assertEqual(seen,["repeat-2"])
        (folder/"repeat-1/vehicle.csv").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"telemetry"):
            jobs.result(self.db,self.root,self.job)

    def test_protocol_change_during_recording(self):
        def run(*args, **kwargs):
            self.recording(args[5], kwargs["attempt_id"])
        with patch.object(jobs,"plan",return_value=self.plan), patch.object(jobs,"record",side_effect=run), \
                patch.object(jobs,"protocol_digest",return_value="changed"):
            state=jobs.execute(self.db,self.root,self.job)
        self.assertEqual(state["recordedRepeats"],0)
        self.assertIn("implementation changed",state["reason"])

    def test_scorer_environment_is_pinned_before_launch(self):
        with patch.object(jobs, "inspect_revision", return_value=self.package()), \
                patch.object(jobs, "protocol_digest", return_value=self.plan["implementation"]):
            from calibration_worker import HARNESS  # Initialize the shipped harness import path.
            legacy = jobs.plan("package", self.plan["revision"], repeats=self.plan["repeats"], version=1)
            self.assertEqual(legacy, self.plan)
            modern = jobs.plan("package", self.plan["revision"], repeats=self.plan["repeats"])
            self.assertEqual(modern["version"], 2)
            self.assertEqual(set(modern["scorerEnvironment"]), {"python", "numpy"})
            matched = jobs.submit_saved_vehicle(self.db, "matching-scorer", "package", modern, **self.options)
            with patch.object(jobs, "record", side_effect=lambda *args, **kw: self.recording(args[5], kw["attempt_id"])):
                self.assertEqual(jobs.execute(self.db, self.root, matched)["state"], "completed")
            job = jobs.submit_saved_vehicle(self.db, "changed-scorer", "package", modern, **self.options)
            with patch("numpy.__version__", "other"), patch.object(jobs, "record") as runner:
                status = jobs.execute(self.db, self.root, job)
                self.assertEqual(status["state"], "failed")
                self.assertIn("scorer environment", status["reason"])
                runner.assert_not_called()

    def test_missing_receipt_fails_closed(self):
        (self.root/self.job/"repeat-1").mkdir(parents=True)
        self.assertIn("Interrupted repeat",self.execute(lambda *a,**k:self.fail())["reason"])

    def test_failed_recording_cannot_publish_passing_scenario_or_named_score(self):
        for score in ("scenario", "20kmh_within_20s"):
            with self.subTest(score=score):
                self.plan = dict(self.plan, requestedScore=score)
                with patch.object(jobs, "plan", return_value=self.plan):
                    verified = jobs.VerifiedVehiclePlan.from_saved("package", self.plan)
                    self.job = jobs.submit_vehicle(self.db, "contradictory-" + score,
                                                   verified, **self.options)

                def run(*args, **kwargs):
                    self.recording(args[5])
                    path = args[5] / "run-receipt.json"
                    receipt = json.loads(path.read_bytes())
                    receipt.update(recordingCompleted=True, recordingStatus="failed",
                                   scenarioStatus="passed", checks={"20kmh_within_20s": True})
                    path.write_text(json.dumps(receipt))

                state = self.execute(run)
                self.assertEqual(state["state"], "failed")
                self.assertEqual(state["recordedRepeats"], 0)
                self.assertIn("Recording incomplete", state["reason"])
                self.assertEqual(jobs.read_job(self.root, self.job, evidence=True)["repeats"], [])

                # An older executor could already have committed this contradictory
                # receipt. A matching file digest must not let a later read score it.
                path = self.root / self.job / "repeat-1/run-receipt.json"
                with self.db:
                    self.db.execute("INSERT INTO repeats VALUES(?,?,?,?)",
                                    (self.job, 1, str(path.relative_to(self.root)), jobs.digest(path)))
                with self.assertRaisesRegex(ValueError, "Recording incomplete"):
                    jobs.read_job(self.root, self.job, evidence=True)

    def test_completed_recording_requires_explicit_status_and_boolean(self):
        output = self.root / "receipt-states"
        self.recording(output)
        path = output / "run-receipt.json"
        original = json.loads(path.read_bytes())
        for change in ({"recordingStatus": None}, {"recordingStatus": "cancelled"},
                       {"recordingCompleted": "true"}, {"recordingCompleted": 1},
                       {"recordingCompleted": False}, {"scenarioStatus": "cancelled"}):
            with self.subTest(change=change):
                path.write_text(json.dumps(original | change))
                with self.assertRaises(ValueError):
                    jobs.checked_receipt(path, self.plan)
        # A completed run retains its failed driving result for the caller to inspect.
        path.write_text(json.dumps(original))
        self.assertEqual(jobs.checked_receipt(path, self.plan)["scenarioStatus"], "failed")

    def test_receipt_requires_consistent_completion_score_and_qualification(self):
        output = self.root / "receipt-facts"
        self.recording(output)
        path = output / "run-receipt.json"
        original = json.loads(path.read_bytes())
        self.assertEqual(jobs.checked_receipt(path, self.plan), original)
        for altered in (dict(original, recordingCompleted="false"), dict(original, recordingCompleted=1),
                        dict(original, recordingStatus="failed"), dict(original, qualificationStatus="qualified"),
                        dict(original, scenarioStatus="passed"), dict(original, checks={"settled": "false"}),
                        dict(original, runtime={"sessionId": "different-session"}),
                        dict(original, numericalAcceptance=dict(original["numericalAcceptance"], status="passed"))):
            with self.subTest(altered=altered):
                raw = json.dumps(altered).encode()
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    jobs.checked_record(path, self.plan)
                self.assertEqual(path.read_bytes(), raw)
        original["numericalAcceptance"]["historical_note"] = "retained extra metadata"
        path.write_text(json.dumps(original))
        self.assertEqual(jobs.checked_receipt(path, self.plan), original)

    def test_legacy_plan_cannot_admit_an_unscored_repeat_after_restart(self):
        folder = self.root / self.job
        folder.mkdir()
        self.recording(folder / "repeat-1")
        (folder / "repeat-1/result.json").unlink()
        state = self.execute(lambda *args, **kw: self.fail("unexpected launch"))
        self.assertIn("Missing original harness result", state["reason"])
        self.assertEqual(state["recordedRepeats"], 0)

    def test_another_repeat_cannot_reuse_the_first_spawn(self):
        def replay(*args, **kwargs):
            output = args[5]
            if output.name == "repeat-1":
                self.recording(output, kwargs["attempt_id"])
            else:
                shutil.copytree(output.with_name("repeat-1"), output)
        state = self.execute(replay)
        self.assertEqual(state["recordedRepeats"], 1)
        self.assertIn("dispatched", state["reason"])

    def test_replacing_scored_trace_and_receipt_checksum_is_refused(self):
        output = self.root / "substituted-trace"
        self.recording(output)
        path = output / "run-receipt.json"
        receipt = json.loads(path.read_bytes())
        trace = output / "vehicle.csv"
        trace.write_bytes(b"t\n1\n")
        receipt["telemetrySha256"] = hashlib.sha256(trace.read_bytes()).hexdigest()
        path.write_text(json.dumps(receipt))
        refused = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "trace scored"):
            jobs.VerifiedVehicleRecording(path, self.plan, output.name)
        self.assertEqual(refused, path.read_bytes())

    def test_coherent_receipt_cannot_replace_the_original_failed_score(self):
        output = self.root / "substituted-score"
        self.recording(output)
        path = output / "run-receipt.json"
        receipt = json.loads(path.read_bytes())
        checks = {name: True for name in receipt["checks"].keys() | self.plan["scoreLimits"].keys()}
        receipt.update(checks=checks, scenarioStatus="passed", qualificationStatus="scenario_verified",
                       numericalAcceptance=jobs.numerical_acceptance(checks, self.plan["scoreLimits"], True))
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "original harness result"):
            jobs.VerifiedVehicleRecording(path, self.plan, output.name)

    def test_new_pass_requires_named_checks_even_when_original_score_agrees(self):
        output = self.root / "truncated-passing-checks"
        self.recording(output)
        path = output / "run-receipt.json"
        receipt = json.loads(path.read_bytes())
        checks = {"capture_saved": True}
        receipt.update(checks=checks, scenarioStatus="passed", qualificationStatus="scenario_verified",
                       numericalAcceptance=jobs.numerical_acceptance(checks, self.plan["scoreLimits"], True))
        path.write_text(json.dumps(receipt))
        source = output / "result.json"
        scored = json.loads(source.read_bytes())
        scored.update(checks=checks, status="passed", qualification_status="scenario_verified")
        source.write_text(json.dumps(scored))
        # Older committed rows remain readable under their stored receipt hash.
        self.assertEqual(jobs.checked_record(path, self.plan, pinned=jobs.digest(path))[0], receipt)
        with self.assertRaisesRegex(ValueError, "omitted named protocol checks"):
            jobs.VerifiedVehicleRecording(path, self.plan, output.name)

    def test_receipt_cannot_relabel_the_launched_runtime(self):
        output = self.root / "substituted-runtime"
        self.recording(output)
        path = output / "run-receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["runtime"]["mode"] = "no_ui"
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "Drive launch"):
            jobs.VerifiedVehicleRecording(path, self.plan, output.name)

    def test_new_admission_requires_the_requested_rendered_or_no_ui_launch(self):
        output = self.root / "unrequested-no-ui"
        self.recording(output)
        path = output / "run-receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["runtime"]["mode"] = "no_ui"
        path.write_text(json.dumps(receipt))
        launch = output / "session.json"
        session = json.loads(launch.read_bytes())
        session["argv"].append("-noui")
        launch.write_text(json.dumps(session))
        self.assertEqual(jobs.checked_record(path, self.plan, pinned=jobs.digest(path))[0], receipt)
        with self.assertRaisesRegex(ValueError, "runtime mode differs from plan"):
            jobs.VerifiedVehicleRecording(path, self.plan, output.name)
        issued = jobs.VerifiedVehicleRecording(path, dict(self.plan, runtimeMode="no_ui"), output.name)
        self.assertEqual(issued.sha256, jobs.digest(path))

    def test_credit_requires_issued_recording_and_rechecks_evidence(self):
        output = self.root / self.job / "repeat-1"
        output.parent.mkdir()
        attempt = "ab" * 16
        with self.db:
            self.db.execute("INSERT INTO vehicle_attempts VALUES(?,?,?)", (self.job, 1, attempt))
        self.recording(output, attempt)
        path = output / "run-receipt.json"
        with self.assertRaisesRegex(TypeError, "VerifiedVehicleRecording"):
            jobs._credit_recording(self.db, self.root, self.job, 1, json.loads(path.read_bytes()))
        issued = jobs.VerifiedVehicleRecording(path, self.plan, attempt)
        with self.assertRaises(AttributeError):
            issued.attempt_id = "other"
        for state, active, reason in (("queued", 0, "running job"), ("completed", 0, "running job"),
                                     ("running", 2, "active repeat")):
            with self.db:
                self.db.execute("UPDATE jobs SET state=?,active=? WHERE id=?", (state, active, self.job))
            with self.assertRaisesRegex(ValueError, reason):
                jobs._credit_recording(self.db, self.root, self.job, 1, issued)
            self.assertEqual(jobs.status(self.db, self.job)["recordedRepeats"], 0)
        with self.db:
            self.db.execute("UPDATE jobs SET active=1 WHERE id=?", (self.job,))
        for invalid in (True, 0, self.plan["repeats"] + 1):
            with self.assertRaisesRegex(ValueError, "repeat count"):
                jobs._credit_recording(self.db, self.root, self.job, invalid, issued)
        (output / "vehicle.csv").write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "telemetry"):
            jobs._credit_recording(self.db, self.root, self.job, 1, issued)
        self.assertEqual(jobs.status(self.db, self.job)["recordedRepeats"], 0)

    def test_historical_v1_and_v2_records_remain_readable_without_new_admission(self):
        for number in range(1, self.plan["repeats"] + 1):
            output = self.root / self.job / f"repeat-{number}"
            output.mkdir(parents=True)
            (output / "vehicle.csv").write_bytes(b"t\n0\n")
            path = output / "run-receipt.json"
            path.write_bytes((self.fixture / "run-receipt.json").read_bytes())
            with self.db:
                self.db.execute("INSERT INTO repeats VALUES(?,?,?,?)",
                                (self.job, number, str(path.relative_to(self.root)), jobs.digest(path)))
        with self.db:
            self.db.execute("DROP TABLE vehicle_attempts")
            self.db.execute("UPDATE jobs SET state='completed' WHERE id=?", (self.job,))
        request = json.loads(self.db.execute("SELECT request FROM jobs WHERE id=?", (self.job,)).fetchone()[0])
        for version in (1, 2):
            with self.subTest(version=version):
                request["plan"]["version"] = version
                if version == 2:
                    request["plan"]["scorerEnvironment"] = {"python": "historical", "numpy": "historical"}
                with self.db:
                    self.db.execute("UPDATE jobs SET request=? WHERE id=?", (jobs.canonical(request), self.job))
                before = (self.root / "jobs.sqlite3").read_bytes()
                reply = jobs.read_job(self.root, self.job, evidence=True)
                self.assertEqual(reply["recordedRepeats"], self.plan["repeats"])
                self.assertTrue(all(row["receipt"]["scenarioStatus"] == "failed" and
                                    row["receipt"]["qualificationStatus"] == "not_qualified" for row in reply["repeats"]))
                self.assertEqual((self.root / "jobs.sqlite3").read_bytes(), before)

    def test_reject_other_revision_and_report_profile_contention(self):
        def run(*args,**kwargs):
            self.recording(args[5], kwargs["attempt_id"])
            p=args[5]/"run-receipt.json"
            row=json.loads(p.read_bytes())
            row["observed"]["revision"]="5"*64
            p.write_text(json.dumps(row))
        self.assertEqual(self.execute(run)["recordedRepeats"],0)
        with patch.object(jobs, "plan", return_value=self.plan):
            self.job=jobs.submit_vehicle(self.db, "contended", self.verified, **self.options)
        def busy(*a,**k):
            raise RuntimeError("Another harness runner owns this user folder")
        self.assertIn("owns this user folder",self.execute(busy)["reason"])

    def test_queued_cancel_is_terminal(self):
        self.assertEqual(jobs.cancel(self.db,self.job)["state"],"cancelled")
        self.assertEqual(self.execute(lambda *a,**k:self.fail())["state"],"cancelled")


class RoutingTests(unittest.TestCase):
    def test_catalog_and_migrated_client(self):
        catalog=json.loads((PIPELINE/"api_operations.json").read_bytes())["operations"]
        ids=[r["id"] for r in catalog]
        self.assertEqual(len(ids),len(set(ids)))
        bundled=(ROOT/"beamng.cad/RuntimeFiles.props").read_text()
        help_text=subprocess.check_output([sys.executable,"-B",str(PIPELINE/"harness_jobs.py"),"--help"],text=True)
        for row in catalog:
            entry=row["entryPoint"].split()
            if entry[0].endswith(".py"):
                owner = ROOT if row.get("location") == "repository" else PIPELINE
                self.assertTrue((owner/entry[0]).is_file())
                if owner == PIPELINE:
                    self.assertIn(entry[0],bundled)
            if entry[0].endswith(".lua"):
                self.assertIn("function M."+entry[1]+"(", (PIPELINE/entry[0]).read_text())
                self.assertIn(entry[0].replace("/", "\\"), bundled.replace("/", "\\"))
            if entry[0]=="harness_jobs.py":
                self.assertIn(entry[1],help_text)
        sweep=(ROOT/"tools/api_campaign/Test-RecordedSweep.ps1").read_text()
        for private in ("component_worker.py","frame_harness","session_bridge","vehicle_recorder"):
            self.assertNotIn(private,sweep)
        for op in ("test.plan","test.run","test.result"):
            self.assertIn(op,sweep)
        for path in ("beamng.cad/UI/VehicleTestJobsForm.cs", "tools/api_campaign/matlab/beamngJob.m",
                     "tools/api_campaign/harness_mcp.py"):
            client = (ROOT/path).read_text(encoding="utf-8-sig")
            for private in ("component_worker.py", "frame_harness", "session_bridge", "vehicle_recorder", "runtime_record.py"):
                self.assertNotIn(private, client)
            self.assertIn("harness_jobs.py", client)

    def test_agent_adapter_calls_only_registered_reader(self):
        import ast
        adapter=ROOT/"tools/api_campaign/harness_mcp.py"
        tree=ast.parse(adapter.read_text())
        imported=[(n.module,{a.name for a in n.names}) for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
        self.assertIn(("harness_jobs",{"read_job"}),imported)
        for owner,_ in imported:
            self.assertNotIn(owner.split(".")[0],{"frame_harness","runtime_record","component_worker","sqlite3"})
        client = (adapter.parent / "review_settle.py").read_text()
        for private in ("harness_jobs", "runtime_record", "component_worker", "frame_harness",
                        "session_bridge", "vehicle_recorder", "sqlite3"):
            self.assertNotIn(private, client)
        self.assertIn('"beamng_test_result"', client)
        native=(ROOT/"beamng.cad/Preparation/SolidWorksCaptureApi.cs").read_text()
        self.assertIn("new VehicleCadIntake(",native)
        self.assertNotIn("new ComponentWorkflow(",native)

    def test_wishlist_contract(self):
        root=ROOT/"tools/api_campaign"
        data=json.loads((root/"wishlist.json").read_bytes())
        schema=json.loads((root/"wishlist.schema.json").read_bytes())
        item=schema["properties"]["items"]["items"]
        gates={row["id"] for row in json.loads((root/"checkpoint.json").read_bytes())["milestones"]}
        self.assertEqual(data["version"],schema["properties"]["version"]["const"])
        self.assertEqual(len(data["items"]),len({row["id"] for row in data["items"]}))
        for row in data["items"]:
            self.assertEqual(set(row),set(item["required"]))
            self.assertTrue(all(isinstance(value,str) and value.strip() for name,value in row.items() if name != "milestone"))
            self.assertRegex(row["id"],item["properties"]["id"]["pattern"])
            for field in ("state","ownerLayer"):
                self.assertIn(row[field],item["properties"][field]["enum"])
            if row["milestone"] is None:
                self.assertIn(row["state"],("candidate","deferred"))
            else:
                self.assertIn(row["milestone"],gates)
            self.assertTrue((ROOT/row["source"]).is_file())


class SettleReviewTests(unittest.TestCase):
    def test_require_the_requested_revision_protocol_and_all_repeats(self):
        sys.path.insert(0, str(ROOT / "tools/api_campaign"))
        self.addCleanup(sys.path.pop, 0)
        from review_settle import review

        receipt = {"observed": {"revision": "A"}, "recordingCompleted": True, "scenario": "settle",
                   "recordingStatus": "completed", "scenarioStatus": "failed", "qualificationStatus": "not_qualified",
                   "runtime": {}, "checks": {"low_drift": False}, "metrics": {}, "telemetrySha256": "trace"}
        plan = {"revision": "A", "protocol": "vehicle.settle/v1", "repeats": 1}
        result = {"jobId": "job", "plan": plan, "state": "completed",
                  "repeats": [{"number": 1, "receipt": receipt, "sha256": "receipt"}]}
        row, = review(result, "job", "A")["repeats"]
        self.assertEqual(row["failedChecks"], ["low_drift"])
        self.assertEqual(row["pinnedLimitsForFailedChecks"], {})
        for other in ({"revision": "B"}, {"protocol": "vehicle.acceleration/v1"}, {"repeats": 2}):
            with self.subTest(other=other), self.assertRaises(ValueError):
                review(dict(result, plan=plan | other), "job", "A")
        with self.assertRaises(ValueError):
            review(dict(result, state="running"), "job", "A")
        receipt["observed"]["revision"] = "B"
        with self.assertRaises(ValueError):
            review(result, "job", "A")


class InGameVariantTests(unittest.TestCase):
    def test_parent_selection_and_receipt(self):
        import game_variant as variants
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            parents=[root/"B",root/"A"]
            for folder in parents:
                folder.mkdir()
                (folder/"capture-build.json").write_text(json.dumps(dict(revision=folder.name,zipSha256=folder.name)))
            baseline=dict(revision="A",snapshot="pinned",deviceId="rear",runtimeDevice="shaft",effectiveRatio=7)
            observed=dict(baseline,vehicleId=4,effectiveRatio=8)
            with patch.object(variants,"inspect_revision",return_value=({"zip_sha256":"A"},None,None,baseline)), \
                    patch.object(variants,"build_vehicle",return_value={"revision":"C"}) as build:
                self.assertEqual(variants.save(parents,observed,"capture","pinned",root/"C","python"),{"revision":"C"})
                self.assertEqual(build.call_args.kwargs["parent_revision"],"A")
                self.assertEqual(build.call_args.kwargs["ratio"],8)
                for bad in (dict(revision="unknown"),dict(deviceId="display name"),dict(effectiveRatio=-8),
                            dict(effectiveRatio=float("nan")),dict(vehicleId=None)):
                    with self.assertRaises(ValueError):
                        variants.save(parents,dict(observed,**bad),"capture","pinned",root/"C","python")
                self.assertEqual(build.call_count,1)

    def test_recover_built_variant_and_publish_bytes_once(self):
        import game_variant as variants
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mailbox = root / "mailbox"
            mailbox.mkdir()
            outputs = root / "outputs"
            child = outputs / "one"
            child.mkdir(parents=True)
            pin = dict(parentRevision="A", effectiveRatio=8, snapshot="capture", revision="C")
            (child / "capture-build.json").write_text(json.dumps(pin))
            archive = child / "vehicle.zip"
            archive.write_bytes(b"built package")
            build = {"zip_sha256": sha256(archive.read_bytes()).hexdigest()}
            manifest = b'{"model":"car","config":"base.pc"}'
            request = dict(version=1, id="one", observed={"revision":"A", "effectiveRatio":8})
            (mailbox / "request.json").write_text(json.dumps(request))
            with patch.object(variants, "resolve_parent", return_value={"revision":"A"}), \
                    patch.object(variants, "inspect_revision", return_value=(build, archive, manifest, {})), \
                    patch.object(variants, "save") as regenerate:
                args = (mailbox, [], None, "capture", outputs, None)
                self.assertTrue(variants.process(*args))
                self.assertFalse(variants.process(*args))
                regenerate.assert_not_called()
            self.assertEqual((mailbox / "C.zip").read_bytes(), archive.read_bytes())
            reply = json.loads((mailbox / "reply-one.json").read_bytes())
            self.assertEqual((reply["state"], reply["parent"], reply["revision"]), ("built","A","C"))
