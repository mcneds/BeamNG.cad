"""Exercise the shipped diagnostic core in independently killable .NET processes."""

import copy
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PROBE_PROJECT = ROOT / "tools/DiagnosticProbe/DiagnosticProbe.csproj"
ARTIFACT_ROOT = ROOT / "artifacts/persistent-diagnostics-tests"
MAX_SEGMENT_BYTES = 4096
DEFAULT_RETENTION_SECONDS = 14 * 24 * 60 * 60
SECRET = "PRIVATE-EXPORT-CUSTOMER-CAD-PATH"
RECORD_FIELDS = {
    "schema", "session_id", "sequence", "utc", "kind", "operation_id",
    "operation", "source", "stage", "call_id", "elapsed_ms",
    "component_index", "body_index", "error_code", "warning_code", "outcome",
    "appearance_index", "entity_index", "property_index",
    "exception_kind", "hresult", "frames", "assembly_version", "module_id",
    "commit", "os_version", "runtime_version", "host_revision", "process_bits",
}


class PersistentDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        candidate = os.environ.get("DOTNET") or shutil.which("dotnet")
        if not candidate:
            if os.environ.get("REQUIRE_DIAGNOSTIC_PROBE") == "1":
                raise RuntimeError("The diagnostic regression gate requires a .NET SDK; set DOTNET or PATH.")
            raise unittest.SkipTest("No .NET SDK executable; set DOTNET to run the process-level diagnostic tests.")
        cls.dotnet = str(candidate)
        cls.framework = os.environ.get("DIAGNOSTIC_PROBE_FRAMEWORK", "net472" if os.name == "nt" else "net8.0")
        if cls.framework not in {"net8.0", "net472"} or (cls.framework == "net472" and os.name != "nt"):
            raise RuntimeError("DIAGNOSTIC_PROBE_FRAMEWORK must be net8.0, or net472 on Windows.")
        ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
        cls.environment = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1",
                               DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1", DOTNET_NOLOGO="1")
        # A unique directory makes independent unittest invocations safe to run together.
        cls.build_directory = tempfile.TemporaryDirectory(prefix="build-", dir=ARTIFACT_ROOT)
        cls.addClassCleanup(cls.build_directory.cleanup)
        build = Path(cls.build_directory.name)
        command = [cls.dotnet, "build", str(PROBE_PROJECT), "--nologo",
                   "--disable-build-servers", "--ignore-failed-sources", "-c", "Release",
                   "-f", cls.framework, "-p:TargetFrameworks=" + cls.framework,
                   "-o", str(build / "bin"),
                   "-p:BaseIntermediateOutputPath=" + str(build / "obj") + os.sep]
        result = subprocess.run(command, cwd=ROOT, env=cls.environment,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=180)
        (ARTIFACT_ROOT / "build.log").write_text(result.stdout, encoding="utf-8")
        if result.returncode:
            raise RuntimeError("Diagnostic probe build failed:\n" + result.stdout[-8000:])
        cls.probe = build / ("bin/DiagnosticProbe.exe" if cls.framework == "net472" else "bin/DiagnosticProbe.dll")
        if not cls.probe.is_file():
            raise RuntimeError("Successful build did not produce " + cls.probe.name)
        cls.probe_command = [str(cls.probe)] if cls.framework == "net472" else [cls.dotnet, str(cls.probe)]

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="case-", dir=ARTIFACT_ROOT)
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "diagnostics"
        self.children = []
        self.addCleanup(self.stop_children)

    def stop_children(self):
        for process in self.children:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=10)

    def command(self, *args):
        return [*self.probe_command, *(str(arg) for arg in args)]

    def run_probe(self, *args):
        result = subprocess.run(self.command(*args), cwd=ROOT, env=self.environment,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def write(self, *, root=None, sessions=16, segments=4, size=1048576,
              retention=DEFAULT_RETENTION_SECONDS, calls=1):
        return self.run_probe("write", root or self.root, sessions, segments, size, retention, calls)

    def hold(self, *, root=None, sessions=16, segments=4, size=1048576,
             retention=DEFAULT_RETENTION_SECONDS, calls=0):
        marker = self.base / ("ready-" + uuid.uuid4().hex + ".json")
        process, ready = self.start_waiting_probe(
            ("hold", root or self.root, marker, sessions, segments, size, retention, calls), marker)
        self.assertTrue(ready["enabled"], "The writer disabled diagnostics before entering the native delegate")
        return process, ready

    def inspection_hold(self, directory):
        marker = self.base / ("inspection-ready-" + uuid.uuid4().hex + ".json")
        return self.start_waiting_probe(("inspection-hold", directory, marker), marker)[0]

    def start_waiting_probe(self, args, marker):
        process = subprocess.Popen(self.command(*args),
                                   cwd=ROOT, env=self.environment, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        self.children.append(process)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if marker.exists():
                try:
                    ready = json.loads(marker.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    time.sleep(0.01)
                    continue
                return process, ready
            if process.poll() is not None:
                stdout, stderr = process.communicate()
                self.fail("Probe exited before its readiness marker: " + stderr + stdout)
            time.sleep(0.02)
        self.fail("Probe did not write its readiness marker within 20 seconds")

    def kill(self, process):
        self.assertIsNone(process.poll(), "The writer must still be inside its native delegate")
        process.kill()
        process.communicate(timeout=10)
        self.assertNotEqual(process.returncode, 0)

    def summaries(self, root=None):
        return {row["id"]: row for row in self.run_probe("read", root or self.root)}

    def records(self, directory):
        rows = []
        for path in sorted(Path(directory).glob("events-*.jsonl")):
            if path.is_file():
                rows.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
        return rows

    def export(self, *, root=None):
        archive = self.base / ("export-" + uuid.uuid4().hex + ".zip")
        result = self.run_probe("export", root or self.root, archive)
        self.assertTrue(result["success"])
        with zipfile.ZipFile(archive) as bundle:
            entries = {name: bundle.read(name) for name in bundle.namelist()}
        rows = []
        for name, payload in entries.items():
            self.assertTrue(name == "summary.json" or
                            re.fullmatch(r"sessions/[0-9a-f]{32}/events\.jsonl", name), name)
            if name.endswith(".jsonl"):
                rows.extend(json.loads(line) for line in payload.decode("utf-8").splitlines())
        self.assertEqual(result["record_count"], len(rows))
        return result, entries, rows

    def append(self, directory, data):
        segment = sorted(Path(directory).glob("events-*.jsonl"))[-1]
        with segment.open("ab") as stream:
            stream.write(data)

    def make_symlink(self, target, link, *, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as error:
            self.skipTest("Host cannot create symbolic links: " + str(error))

    def make_directory_link(self, target, link):
        if os.name == "nt":
            # Junctions do not depend on the symbolic-link privilege. A Windows
            # regression in the real failing layout must fail instead of skipping.
            result = subprocess.run(
                [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "mklink", "/J", str(link), str(target)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, "Could not create fixture junction: " + result.stdout)
            self.assertEqual(link.lstat().st_reparse_tag, stat.IO_REPARSE_TAG_MOUNT_POINT)
        else:
            self.make_symlink(target, link, directory=True)
        self.addCleanup(self.remove_directory_link, link)

    @staticmethod
    def remove_directory_link(link):
        try:
            metadata = link.lstat()
        except FileNotFoundError:
            return
        if os.name == "nt":
            if metadata.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                link.rmdir()
        elif stat.S_ISLNK(metadata.st_mode):
            link.unlink()

    @staticmethod
    def tree_snapshot(root):
        return {
            str(path.relative_to(root)): (path.is_dir(), path.stat().st_mtime_ns,
                                          None if path.is_dir() else path.read_bytes())
            for path in [root, *sorted(root.rglob("*"))]
        }

    def assert_bound_session(self, observed, selected, *, enabled):
        expected = None if selected is None else str(selected)
        self.assertEqual(observed["before_start"], expected)
        self.assertEqual(observed["after_start"], expected)
        self.assertEqual(observed["enabled"], enabled)
        self.assertEqual((observed["calls"], observed["result"]), (2, 42))
        self.assertTrue(observed["same_exception"])
        self.assertTrue(observed["same_session"])
        if enabled:
            self.assertEqual(Path(observed["directory"]), selected / ("session-" + observed["id"]))
            self.assertTrue(Path(observed["directory"]).is_dir())
        else:
            self.assertIsNone(observed["directory"])

    def run_binding_cycle(self, local, phase, change):
        ready_path = self.base / ("binding-ready-" + uuid.uuid4().hex + ".json")
        continue_path = self.base / ("binding-continue-" + uuid.uuid4().hex)
        process, ready = self.start_waiting_probe(
            ("bound-cycle", local, ready_path, continue_path, phase), ready_path)
        change(ready)
        continue_path.write_text("continue", encoding="utf-8")
        stdout, stderr = process.communicate(timeout=30)
        self.assertEqual(process.returncode, 0, stderr or stdout)
        return ready, json.loads(stdout)

    def test_default_binding_keeps_normal_and_missing_local_storage(self):
        for state in ("missing", "normal"):
            with self.subTest(state=state):
                local = self.base / state
                if state == "normal":
                    (local / "BeamNG.cad").mkdir(parents=True)
                expected = local / "BeamNG.cad/Logs"
                legacy = self.write(root=expected) if state == "normal" else None
                result = self.run_probe("bound-write", local)
                self.assertEqual(result["selected"], str(expected))
                self.assertEqual(result["provider_calls"], 1)
                self.assert_bound_session(result["session"], expected, enabled=True)
                self.assertFalse((local / "BeamNG.cad.Diagnostics").exists())
                expected_ids = {result["session"]["id"]}
                if legacy is not None:
                    expected_ids.add(legacy["id"])
                summaries = self.summaries(expected)
                self.assertEqual(set(summaries), expected_ids)
                self.assertTrue(all(row["state"] == "Completed" for row in summaries.values()))
                _, _, rows = self.export(root=expected)
                self.assertEqual({row["session_id"] for row in rows}, expected_ids)

    def test_known_local_junction_uses_fallback_without_touching_its_target(self):
        local = self.base / "local"
        local.mkdir()
        target = self.base / "shared-cad"
        target.mkdir()
        foreign = self.write(root=target / "Logs")
        (target / "private-project.sldprt").write_text(SECRET, encoding="utf-8")
        before = self.tree_snapshot(target)
        self.make_directory_link(target, local / "BeamNG.cad")

        expected = local / "BeamNG.cad.Diagnostics/Logs"
        result = self.run_probe("bound-write", local)
        self.assertEqual(result["selected"], str(expected))
        self.assertEqual(result["provider_calls"], 1)
        self.assert_bound_session(result["session"], expected, enabled=True)
        self.assertEqual(set(self.summaries(expected)), {result["session"]["id"]})
        exported, entries, rows = self.export(root=expected)
        self.assertEqual(exported["session_count"], 1)
        self.assertEqual({row["session_id"] for row in rows}, {result["session"]["id"]})
        self.assertNotIn(foreign["id"], {row["session_id"] for row in rows})
        self.assertNotIn(SECRET, b"\n".join(entries.values()).decode("utf-8"))
        self.assertEqual(self.summaries(local / "BeamNG.cad/Logs"), {})
        denied_export = self.base / "linked-store-export.zip"
        self.assertFalse(self.run_probe("export", local / "BeamNG.cad/Logs", denied_export)["success"])
        self.assertFalse(denied_export.exists())
        self.assertEqual(self.tree_snapshot(target), before)

    def test_linked_fallback_parent_or_logs_leaf_remains_disabled(self):
        for linked_part in ("parent", "leaf"):
            with self.subTest(linked_part=linked_part):
                local = self.base / ("local-" + linked_part)
                local.mkdir()
                primary_target = self.base / ("primary-target-" + linked_part)
                primary_target.mkdir()
                self.make_directory_link(primary_target, local / "BeamNG.cad")
                target = self.base / ("fallback-target-" + linked_part)
                target.mkdir()
                (target / "untouched.txt").write_text(SECRET, encoding="utf-8")
                before = self.tree_snapshot(target)
                fallback = local / "BeamNG.cad.Diagnostics"
                if linked_part == "leaf":
                    fallback.mkdir()
                self.make_directory_link(target, fallback if linked_part == "parent" else fallback / "Logs")
                expected = fallback / "Logs"

                result = self.run_probe("bound-write", local)
                self.assertEqual(result["selected"], str(expected))
                self.assertEqual(result["provider_calls"], 1)
                self.assert_bound_session(result["session"], expected, enabled=False)
                self.assertEqual(self.summaries(expected), {})
                self.assertEqual(self.tree_snapshot(target), before)
                self.assertEqual(list(primary_target.iterdir()), [])

    def test_binding_does_not_bypass_a_linked_higher_ancestor(self):
        target = self.base / "outside-profile"
        target.mkdir()
        (target / "Local/BeamNG.cad").mkdir(parents=True)
        (target / "untouched.txt").write_text(SECRET, encoding="utf-8")
        before = self.tree_snapshot(target)
        profile = self.base / "profile-junction"
        self.make_directory_link(target, profile)
        local = profile / "Local"
        expected = local / "BeamNG.cad/Logs"
        result = self.run_probe("bound-write", local)
        self.assertEqual(result["selected"], str(expected))
        self.assert_bound_session(result["session"], expected, enabled=False)
        self.assertEqual(self.summaries(expected), {})
        self.assertEqual(self.tree_snapshot(target), before)

    def test_ordinary_file_at_primary_parent_does_not_trigger_fallback(self):
        local = self.base / "local"
        local.mkdir()
        blocker = local / "BeamNG.cad"
        blocker.write_text(SECRET, encoding="utf-8")
        expected = blocker / "Logs"
        result = self.run_probe("bound-write", local)
        self.assertEqual(result["selected"], str(expected))
        self.assert_bound_session(result["session"], expected, enabled=False)
        self.assertEqual(blocker.read_text(encoding="utf-8"), SECRET)
        self.assertFalse((local / "BeamNG.cad.Diagnostics").exists())

    def test_binding_pins_ui_directory_before_start_and_stop_reselects(self):
        local = self.base / "local"
        primary = local / "BeamNG.cad"
        primary.mkdir(parents=True)
        target = self.base / "shared-cad"
        target.mkdir()
        (target / "untouched.txt").write_text(SECRET, encoding="utf-8")
        before = self.tree_snapshot(target)
        expected = primary / "Logs"
        fallback = local / "BeamNG.cad.Diagnostics/Logs"

        def change(ready):
            self.assertEqual(ready["selected"], str(expected))
            self.assertEqual(ready["before_start"], str(expected))
            self.assertEqual(ready["provider_calls"], 1)
            self.assertIsNone(ready["initial"])
            self.assertEqual(list(primary.iterdir()), [])
            primary.rmdir()
            self.make_directory_link(target, primary)

        _, result = self.run_binding_cycle(local, "binding", change)
        self.assertEqual(result["pinned"], str(expected))
        self.assert_bound_session(result["after_change"], expected, enabled=False)
        self.assertEqual(result["after_stop_selected"], str(fallback))
        self.assert_bound_session(result["after_stop"], fallback, enabled=True)
        self.assertEqual((result["calls_before_stop"], result["calls_after_stop"]), (1, 2))
        self.assertEqual(self.tree_snapshot(target), before)

    def test_disabled_admission_is_cached_until_stop_after_blocker_is_removed(self):
        local = self.base / "local"
        primary = local / "BeamNG.cad"
        primary.mkdir(parents=True)
        expected = primary / "Logs"
        expected.write_text("Fixture blocks the log directory.", encoding="utf-8")

        def change(ready):
            self.assertEqual(ready["selected"], str(expected))
            self.assert_bound_session(ready["initial"], expected, enabled=False)
            expected.unlink()

        _, result = self.run_binding_cycle(local, "admission", change)
        self.assertEqual(result["pinned"], str(expected))
        self.assert_bound_session(result["after_change"], expected, enabled=False)
        self.assertTrue(result["same_admitted_session"])
        self.assertEqual(result["initial"]["id"], result["after_change"]["id"])
        self.assertEqual(result["after_stop_selected"], str(expected))
        self.assert_bound_session(result["after_stop"], expected, enabled=True)
        self.assertNotEqual(result["after_change"]["id"], result["after_stop"]["id"])
        self.assertEqual((result["calls_before_stop"], result["calls_after_stop"]), (1, 2))
        self.assertFalse((local / "BeamNG.cad.Diagnostics").exists())

    def test_null_provider_and_selection_errors_are_pinned_until_stop(self):
        for failure in ("null", "empty", "throw", "invalid"):
            with self.subTest(failure=failure):
                local = self.base / failure
                result = self.run_probe("bound-provider", local, failure)
                self.assertIsNone(result["selected"])
                self.assertIsNone(result["repeated"])
                self.assert_bound_session(result["first"], None, enabled=False)
                self.assertEqual(result["calls_before_stop"], 1)
                expected = local / "BeamNG.cad/Logs"
                self.assertEqual(result["after_stop_selected"], str(expected))
                self.assert_bound_session(result["after_stop"], expected, enabled=True)
                self.assertEqual(result["calls_after_stop"], 2)
                self.assertFalse((local / "BeamNG.cad.Diagnostics").exists())

    def test_completed_session_records_numeric_return_codes_and_correlation(self):
        writer = self.write(calls=2)
        self.assertTrue(writer["enabled"])
        self.assertEqual(writer["calls"], 2)
        self.assertRegex(writer["id"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(writer["id"], writer["operation_id"])
        summary = self.summaries()[writer["id"]]
        self.assertEqual(summary["state"], "Completed")
        rows = self.records(writer["directory"])
        self.assertEqual(rows[0]["kind"], "session_start")
        self.assertEqual(rows[-1]["kind"], "session_end")
        sequences = [row["sequence"] for row in rows]
        self.assertEqual(sequences, sorted(set(sequences)))
        entries = [row for row in rows if row["kind"] == "native_enter"]
        returns = [row for row in rows if row["kind"] == "native_return"]
        self.assertEqual(len(entries), 2)
        self.assertEqual({row["call_id"] for row in entries}, {row["call_id"] for row in returns})
        self.assertTrue(all(row["operation_id"] == writer["operation_id"] for row in entries + returns))
        self.assertTrue(all(row["elapsed_ms"] >= 0 for row in returns))
        self.assertTrue(all((row["component_index"], row["body_index"]) == (2, 3) for row in entries))
        codes = [row for row in rows if row["kind"] == "return_code"]
        self.assertEqual(len(codes), 1)
        self.assertEqual((codes[0]["error_code"], codes[0]["warning_code"]), (31, 7))
        self.assertEqual(codes[0]["operation_id"], writer["operation_id"])

    def test_forced_termination_preserves_last_attempted_native_stage(self):
        process, writer = self.hold()
        live = self.summaries()[writer["id"]]
        self.assertEqual(live["state"], "Active")
        self.assertEqual(live["last_stage"], "HostVersion")
        # Read while the process is still alive: this checks the pre-call flush,
        # independently of any flush the OS might perform during process exit.
        before_kill = self.records(writer["directory"])
        self.assertEqual(before_kill[-1]["kind"], "native_enter")
        self.assertEqual(before_kill[-1]["operation_id"], writer["operation_id"])
        self.assertEqual((before_kill[-1]["component_index"], before_kill[-1]["body_index"]), (17, 23))
        self.kill(process)
        recovered = self.summaries()[writer["id"]]
        self.assertEqual(recovered["state"], "Interrupted")
        self.assertEqual(recovered["last_stage"], "HostVersion")
        self.assertEqual(recovered["last_operation_id"], writer["operation_id"])
        self.assertEqual(self.records(writer["directory"]), before_kill)

    def test_forced_termination_identifies_appearance_attachment_and_registration(self):
        for stage in ("AddAppearanceEntity", "RegisterRenderMaterial"):
            with self.subTest(stage=stage):
                root = self.root / stage
                marker = self.base / (stage + "-ready.json")
                process, writer = self.start_waiting_probe(
                    ("appearance-hold", root, marker, stage), marker)
                self.assertTrue(writer["enabled"])
                live = self.summaries(root)[writer["id"]]
                self.assertEqual((live["state"], live["last_stage"]), ("Active", stage))
                # Observe the entry before killing the process: no shutdown flush
                # or exception handler can supply the durable boundary we need.
                before_kill = self.records(writer["directory"])
                last = before_kill[-1]
                self.assertEqual((last["kind"], last["stage"]), ("native_enter", stage))
                self.assertEqual(last["operation_id"], writer["operation_id"])
                self.assertEqual((last["component_index"], last["appearance_index"]), (17, 5))
                if stage == "AddAppearanceEntity":
                    self.assertEqual(last["entity_index"], 23)
                else:
                    self.assertNotIn("entity_index", last)
                properties = [row for row in before_kill if row.get("stage") == "SetAppearanceProperty"]
                self.assertEqual([row["kind"] for row in properties], ["native_enter", "native_return"])
                self.assertTrue(all(row["property_index"] == 7 for row in properties))
                self.kill(process)
                recovered = self.summaries(root)[writer["id"]]
                self.assertEqual((recovered["state"], recovered["last_stage"]), ("Interrupted", stage))
                self.assertEqual(recovered["last_operation_id"], writer["operation_id"])
                self.assertEqual(self.records(writer["directory"]), before_kill)
                _, entries, exported = self.export(root=root)
                self.assertEqual(exported, before_kill)
                manifest = json.loads(entries["summary.json"])
                self.assertEqual(manifest["sessions"][0]["state"], "Interrupted")
                self.assertEqual(manifest["sessions"][0]["last_stage"], stage)

    def test_appearance_indices_survive_returns_errors_and_export(self):
        writer = self.run_probe("appearance-context", self.root)
        self.assertTrue(writer["same_exception"])
        local = self.records(writer["directory"])
        _, _, exported = self.export()
        self.assertEqual(local, exported)
        properties = [row for row in exported if row.get("stage") == "SetAppearanceProperty"]
        self.assertEqual([row["kind"] for row in properties], ["native_enter", "native_return"])
        self.assertTrue(all((row["component_index"], row["appearance_index"], row["property_index"])
                            == (17, 5, 0) for row in properties))
        entities = [row for row in exported if row.get("stage") == "AddAppearanceEntity"]
        self.assertEqual([(row["kind"], row["entity_index"]) for row in entities],
                         [("native_enter", 23), ("native_return", 23),
                          ("native_enter", 24), ("native_error", 24)])
        self.assertTrue(all((row["component_index"], row["appearance_index"]) == (17, 5) for row in entities))
        self.assertEqual(entities[-1]["hresult"], -2147024891)
        self.assertEqual(entities[-1]["call_id"], entities[-2]["call_id"])
        registration = [row for row in exported if row.get("stage") == "RegisterRenderMaterial"]
        self.assertEqual([row["kind"] for row in registration], ["native_enter", "native_return"])
        for row in registration:
            self.assertTrue({"component_index", "body_index", "appearance_index", "entity_index", "property_index"}.isdisjoint(row),
                            "Negative ordinals must be omitted before writing diagnostic records")
        self.assertNotIn("PRIVATE-CAD-DOCUMENT", json.dumps(exported))

    def test_native_returns_preserve_objects_without_inspecting_private_payloads(self):
        writer = self.run_probe("return-values", self.root)
        self.assertEqual(writer["preserved"], [True] * 9)
        self.assertEqual((writer["format_calls"], writer["property_reads"]), (0, 0))
        local = self.records(writer["directory"])
        _, entries, exported = self.export()
        for rows in (local, exported):
            returns = [row for row in rows if row["kind"] == "native_return"]
            self.assertEqual([row["component_index"] for row in returns], list(range(9)))
            self.assertEqual([row["outcome"] for row in returns],
                             ["returned"] * 5 + ["null", "true", "false", "returned"])
            self.assertTrue(all("error_code" not in row for row in returns[:-1]))
            self.assertEqual(returns[-1]["error_code"], -31)
            self.assertTrue(all("host_revision" not in row for row in rows))
        payload = json.dumps(local) + b"\n".join(entries.values()).decode("utf-8")
        for secret in ("PRIVATE-CAD-DOCUMENT", "SensitiveCustomer", "PRIVATE-PROBE-CREDENTIAL",
                       "1234567.890123", "9876543.210987", "2468135.791357",
                       "dfeacb98765443219abc0123456789ab", "dfeacb98-7654-4321-9abc-0123456789ab",
                       "[207,183,199,157,241,223]", "z7fHnfHf"):
            self.assertNotIn(secret, payload.replace(" ", ""))

    def test_native_delegates_complete_inline_on_the_owner_thread(self):
        result = self.run_probe("owner-thread", self.root)
        self.assertEqual(result["owner_id"], result["callback_id"])
        for name in ("callback_scope", "completed_before_return", "same_result", "same_exception", "failure_scope"):
            self.assertTrue(result[name], name)

    def test_export_remains_valid_while_an_independent_writer_rotates(self):
        ready = self.base / "rotation-ready.json"
        stop = self.base / "rotation-stop"
        process, writer = self.start_waiting_probe(("rotate", self.root, ready, stop), ready)
        self.assertTrue(writer["enabled"])
        observed_records = 0
        try:
            for _ in range(6):
                self.assertIsNone(process.poll(), "The writer must keep running during export")
                _, entries, rows = self.export()
                observed_records += len(rows)
                sequences = [row["sequence"] for row in rows]
                self.assertEqual(sequences, sorted(set(sequences)))
                self.assertTrue(all(row["session_id"] == writer["id"] and set(row) <= RECORD_FIELDS for row in rows))
                manifest = json.loads(entries["summary.json"])
                for summary in manifest["sessions"]:
                    self.assertEqual(summary["state"], "Active")
                    self.assertTrue(summary["truncated"], "The writer rotated before becoming ready")
        finally:
            stop.write_text("stop", encoding="utf-8")
        stdout, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, stderr or stdout)
        finished = json.loads(stdout)
        self.assertTrue(finished["enabled"], "Concurrent inspection must not disable the writer")
        self.assertGreater(finished["calls"], writer["calls"])
        self.assertGreater(finished["segment"], writer["segment"])
        self.assertGreater(observed_records, 0)
        segments = list(Path(writer["directory"]).glob("events-*.jsonl"))
        self.assertLessEqual(len(segments), 2)
        self.assertTrue(all(path.stat().st_size <= MAX_SEGMENT_BYTES for path in segments))
        self.assertEqual(self.summaries()[writer["id"]]["state"], "Completed")

    def test_long_operation_rotates_without_losing_its_latest_native_entry(self):
        process, writer = self.hold(segments=2, size=MAX_SEGMENT_BYTES, calls=600)
        files = list(Path(writer["directory"]).glob("events-*.jsonl"))
        self.assertLessEqual(len(files), 2)
        self.assertGreater(len(files), 0)
        self.assertTrue(all(path.stat().st_size <= MAX_SEGMENT_BYTES for path in files))
        rows = self.records(writer["directory"])
        self.assertGreater(rows[0]["sequence"], 1, "This fixture must actually rotate away old records")
        self.assertEqual(rows[-1]["kind"], "native_enter")
        self.assertEqual(rows[-1]["operation_id"], writer["operation_id"])
        self.kill(process)
        recovered = self.summaries()[writer["id"]]
        self.assertEqual((recovered["state"], recovered["last_stage"]), ("Interrupted", "HostVersion"))
        self.assertEqual(recovered["last_operation_id"], writer["operation_id"])

    def test_concurrent_inspectors_do_not_make_closed_sessions_appear_active(self):
        completed = self.write()
        process, interrupted = self.hold()
        self.kill(process)
        expected = {completed["id"]: "Completed", interrupted["id"]: "Interrupted"}
        inspectors = [self.inspection_hold(writer["directory"]) for writer in (completed, interrupted)]
        observed = self.summaries()
        self.assertEqual({key: value["state"] for key, value in observed.items()}, expected)
        _, entries, _ = self.export()
        manifest = json.loads(entries["summary.json"])
        self.assertEqual({row["session_id"]: row["state"] for row in manifest["sessions"]}, expected)
        self.assertTrue(all(inspector.poll() is None for inspector in inspectors),
                        "State must be read while the independent inspection leases are still held")

    def test_session_count_retention_removes_oldest_closed_sessions(self):
        sessions = [self.write(sessions=3) for _ in range(8)]
        remaining = self.summaries()
        self.assertLessEqual(len(remaining), 3)
        self.assertIn(sessions[-1]["id"], remaining)
        self.assertNotIn(sessions[0]["id"], remaining)
        directories = list(self.root.glob("session-*"))
        self.assertLessEqual(len(directories), 3)
        self.assertEqual(set(remaining), {path.name.removeprefix("session-") for path in directories})

    def test_retention_reclaims_empty_session_directories_left_before_lease_creation(self):
        self.root.mkdir()
        orphans = [self.root / ("session-" + uuid.uuid4().hex) for _ in range(3)]
        for directory in orphans:
            directory.mkdir()
        unrelated = self.root / "customer-project"
        unrelated.mkdir()
        writer = self.write(sessions=1)
        self.assertTrue(writer["enabled"], "Empty interrupted-admission directories must not exhaust the session quota")
        self.assertTrue(all(not directory.exists() for directory in orphans))
        self.assertTrue(unrelated.is_dir())
        self.assertEqual(set(self.summaries()), {writer["id"]})

    def test_retention_preserves_nonempty_session_directory_without_a_lease(self):
        unrelated = self.root / ("session-" + uuid.uuid4().hex)
        unrelated.mkdir(parents=True)
        private_file = unrelated / "customer-evidence.txt"
        private_file.write_text(SECRET, encoding="utf-8")
        writer = self.write(sessions=1)
        self.assertFalse(writer["enabled"], "Unknown nonempty content must not be deleted to admit a new logger")
        self.assertEqual(writer["calls"], 1)
        self.assertEqual(private_file.read_text(encoding="utf-8"), SECRET)
        self.assertEqual({path.name for path in unrelated.iterdir()}, {"customer-evidence.txt"})

    def test_age_retention_preserves_an_old_live_session(self):
        stale = self.write(sessions=8)
        process, active = self.hold(sessions=8)
        old_time = time.time() - 3 * 24 * 60 * 60
        for writer in (stale, active):
            directory = Path(writer["directory"])
            for path in directory.glob("events-*.jsonl"):
                os.utime(path, (old_time, old_time))
            os.utime(directory, (old_time, old_time))
        fresh = self.write(sessions=8, retention=24 * 60 * 60)
        remaining = self.summaries()
        self.assertNotIn(stale["id"], remaining)
        self.assertFalse(Path(stale["directory"]).exists())
        self.assertIn(fresh["id"], remaining)
        self.assertEqual(remaining[active["id"]]["state"], "Active")
        self.assertIsNone(process.poll())
        self.assertTrue(Path(active["directory"]).is_dir())

    def test_retention_does_not_remove_concurrent_active_writers(self):
        active = [self.hold(sessions=3) for _ in range(3)]
        for _ in range(5):
            extra = self.write(sessions=3)
            self.assertFalse(extra["enabled"], "All retained session slots are owned by live writers")
            self.assertEqual(extra["calls"], 1, "A full diagnostic store must still execute the requested work")
        remaining = self.summaries()
        self.assertEqual(len(remaining), 3)
        for process, writer in active:
            self.assertIsNone(process.poll())
            self.assertTrue(Path(writer["directory"]).is_dir())
            self.assertEqual(remaining[writer["id"]]["state"], "Active")

    def test_unavailable_store_keeps_native_results_and_exception_identity(self):
        self.root.write_text("A file blocks creation of the diagnostic directory.", encoding="utf-8")
        result = self.run_probe("disabled", self.root)
        self.assertFalse(result["enabled"])
        self.assertEqual((result["calls"], result["result"]), (2, 42))
        self.assertTrue(result["same_exception"])
        self.assertTrue(self.root.is_file())

    def test_post_start_write_failure_does_not_skip_or_replace_native_behavior(self):
        result = self.run_probe("write-failure", self.root)
        self.assertTrue(result["initially_enabled"])
        self.assertFalse(result["enabled_after"], "The fixture must reach the injected rotation failure")
        self.assertEqual(result["calls"], 101)
        self.assertTrue(result["same_exception"])

    def test_exception_records_keep_codes_and_tokens_without_sensitive_text(self):
        writer = self.run_probe("errors", self.root)
        self.assertTrue(writer["same_exception"])
        rows = self.records(writer["directory"])
        text = json.dumps(rows)
        self.assertNotIn("PRIVATE-CAD-DOCUMENT", text)
        self.assertNotIn("SensitiveCustomer", text)
        self.assertNotIn("sensitive-customer", text)
        errors = [row for row in rows if row["kind"] == "native_error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["exception_kind"], "com")
        self.assertEqual(errors[0]["hresult"], -2147024891)
        self.assertGreater(len(errors[0]["frames"]), 0)
        for frame in errors[0]["frames"]:
            self.assertEqual(set(frame), {"module_id", "token", "il_offset"})
            self.assertRegex(frame["module_id"], r"^[0-9a-f]{32}$")
            self.assertGreater(frame["token"], 0)
            self.assertGreaterEqual(frame["il_offset"], -1)
        ends = [row for row in rows if row["kind"] == "operation_end"]
        self.assertEqual({row["outcome"] for row in ends}, {"failed", "cancelled"})
        self.assertEqual(len({row["operation_id"] for row in ends}), 2)
        _, _, exported = self.export()
        self.assertNotIn("PRIVATE-CAD-DOCUMENT", json.dumps(exported))

    def test_handled_outcomes_finish_once_after_native_cleanup(self):
        writer = self.run_probe("cleanup-outcomes", self.root)
        expected = {
            "failed": "failed", "cancelled": "cancelled", "cleanup_failed": "failed",
            "failed_cleanup_failed": "failed", "cancelled_cleanup_failed": "failed",
            "cleanup_cancelled": "cancelled",
        }
        self.assertEqual(writer["work_calls"], len(expected))
        self.assertEqual(writer["cleanup_calls"], len(expected))
        self.assertEqual({row["name"] for row in writer["operations"]}, set(expected))
        self.assertEqual(len({row["operation_id"] for row in writer["operations"]}), len(expected))
        records = self.records(writer["directory"])
        for scenario in writer["operations"]:
            with self.subTest(scenario=scenario["name"]):
                rows = [row for row in records if row.get("operation_id") == scenario["operation_id"]]
                ends = [row for row in rows if row["kind"] == "operation_end"]
                self.assertEqual(len(ends), 1)
                self.assertEqual(ends[0]["outcome"], expected[scenario["name"]])
                cleanup = [row for row in rows if row.get("stage") == "RestoreWorkflowUi"]
                self.assertEqual(len(cleanup), 2)
                self.assertEqual(cleanup[0]["kind"], "native_enter")
                self.assertEqual(cleanup[1]["kind"], "native_error" if "cleanup_" in scenario["name"] else "native_return")
                self.assertEqual(cleanup[0]["call_id"], cleanup[1]["call_id"])
                self.assertLess(cleanup[-1]["sequence"], ends[0]["sequence"])
                self.assertEqual(rows[-1], ends[0])
                self.assertTrue(scenario["cleanup_exception_preserved"])
        summary = self.summaries()[writer["id"]]
        self.assertEqual(summary["state"], "Completed")
        self.assertEqual(summary["unfinished_operations"], 0)
        _, entries, _ = self.export()
        manifest = json.loads(entries["summary.json"])
        self.assertEqual(manifest["sessions"][0]["unfinished_operations"], 0)

    def test_late_telemetry_does_not_resurrect_a_terminal_operation(self):
        writer = self.write()
        rows = self.records(writer["directory"])
        ended = next(index for index, row in enumerate(rows) if row["kind"] == "operation_end")
        call_id = uuid.uuid4().hex
        late = [dict(next(row for row in rows if row["kind"] == kind),
                     stage="RestoreWorkflowUi", call_id=call_id)
                for kind in ("native_enter", "native_return")]
        # Preserve a valid historical stream shape: UI cleanup telemetry followed
        # a handled outcome, and the session subsequently closed normally.
        rows[ended + 1:ended + 1] = late
        for sequence, row in enumerate(rows, 1):
            row["sequence"] = sequence
        segment = next(Path(writer["directory"]).glob("events-*.jsonl"))
        segment.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        summary = self.summaries()[writer["id"]]
        self.assertEqual(summary["state"], "Completed")
        self.assertEqual(summary["unfinished_operations"], 0)
        _, entries, exported = self.export()
        self.assertEqual(len(exported), len(rows), "The historical telemetry is valid and should remain inspectable")
        manifest = json.loads(entries["summary.json"])
        self.assertEqual(manifest["sessions"][0]["unfinished_operations"], 0)

    def test_lifecycle_observer_preserves_thread_errors_and_shutdown(self):
        disabled = self.base / "occupied"
        disabled.touch()
        for directory in (self.root, disabled):
            result = self.run_probe("observe", directory)
            self.assertEqual(result, dict(original=True, inline=True, detached=True, stopped=True))
        _, entries, rows = self.export()
        self.assertNotIn(b"SensitiveCustomer", b"".join(entries.values()))
        self.assertEqual([r["stage"] for r in rows if r["kind"] == "stage"], ["RegisterCommands", "Disconnect"])
        self.assertEqual([r["outcome"] for r in rows if r["kind"] == "operation_end"], ["failed", "completed"])
        self.assertEqual(rows[-1]["kind"], "session_end")

    def test_package_output_requires_a_nonempty_receipt(self):
        receipt = self.base / "static_frame_build.json"
        self.assertIsNone(self.run_probe("receipt", self.base)["receipt"])
        receipt.touch()
        self.assertIsNone(self.run_probe("receipt", self.base)["receipt"])
        receipt.write_text("{}", encoding="utf-8")
        self.assertEqual(self.run_probe("receipt", self.base)["receipt"], str(receipt))

    @unittest.skipUnless(os.name == "nt", "The production worker uses Windows job objects")
    def test_worker_exit_cancellation_and_progress_failure_are_attributed(self):
        folder = self.base / SECRET
        folder.mkdir()
        script = folder / "component_worker.py"
        for mode, code, result, terminal, exit_code in (
            ("broken", "for i in range(1000): print('private')", "returned", "completed", 0),
            ("crash", "import os; os._exit(37)", "failed", "failed", 37),
            ("cancel", "import time; time.sleep(60)", "cancelled", "cancelled", 1),
            ("missing", "", "launch_error", "failed", None),
        ):
            with self.subTest(mode=mode):
                script.write_text(f"import sys\nprint('{SECRET}', file=sys.stderr)\n{code}\n", encoding="utf-8")
                python = sys.executable if mode != "missing" else folder / "absent.exe"
                reply = self.run_probe("worker", self.root, python, script, mode)
                self.assertEqual(reply["result"], result)
                _, entries, rows = self.export()
                self.assertNotIn(SECRET.encode(), b"".join(entries.values()))
                events = [r for r in rows if r["session_id"] == reply["id"] and r.get("operation_id")]
                self.assertEqual(len({r["operation_id"] for r in events}), 1)
                self.assertTrue(all(r["operation"] == "WorkerProcess" for r in events))
                self.assertEqual(events[1]["stage"], "ComponentWorker")
                self.assertEqual([r["outcome"] for r in events if r["kind"] == "operation_end"], [terminal])
                self.assertEqual([r["error_code"] for r in events if r.get("stage") == "WorkerExit"],
                                 [] if exit_code is None else [exit_code])
                self.assertEqual(sum(r.get("stage") == "ProgressFailed" for r in events), int(mode == "broken"))
                self.assertEqual(any(r.get("stage") == "WorkerRunning" for r in events), mode != "missing")

    @unittest.skipUnless(os.name == "nt", "The production worker uses Windows job objects")
    def test_cooperative_cancellation_bounds_orphan_pipe_drain(self):
        script = self.base / "calibration_worker.py"
        script.write_text("""
from pathlib import Path
import subprocess, sys, time
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(45)'],
                 stdout=sys.stdout, stderr=sys.stderr)
Path(__file__ + '.ready').write_text(str(child.pid))
while not Path(__file__ + '.cancel').exists():
    time.sleep(0.02)
""", encoding="utf-8")
        started = time.monotonic()
        result = self.run_probe("worker", self.root, sys.executable, script, "grace")
        self.assertEqual(result["result"], "cancelled")
        self.assertLess(time.monotonic() - started, 29, "Child kept the worker pipes past cancellation grace")
        import ctypes
        child_pid = int(Path(str(script) + ".ready").read_text())
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, child_pid)  # SYNCHRONIZE
        if handle:
            try:
                self.assertEqual(kernel.WaitForSingleObject(ctypes.c_void_p(handle), 2000), 0)
            finally:
                kernel.CloseHandle(ctypes.c_void_p(handle))
        else:
            self.assertEqual(ctypes.get_last_error(), 87)  # PID already released
        _, _, events = self.export()
        self.assertEqual([r["outcome"] for r in events if r["kind"] == "operation_end"], ["cancelled"])
        self.assertEqual([r["error_code"] for r in events if r.get("stage") == "WorkerExit"], [0])

    @unittest.skipUnless(os.name == "nt", "The production worker uses Windows job objects")
    def test_worker_interruption_retains_running_stage(self):
        script = self.base / (SECRET + ".py")
        marker = self.base / "ready.json"
        script.write_text(f"from pathlib import Path\nimport time\nPath({str(marker)!r}).write_text('{{}}')\ntime.sleep(60)",
                          encoding="utf-8")
        process, _ = self.start_waiting_probe(("worker", self.root, sys.executable, script, "hold"), marker)
        process.kill()
        process.communicate(timeout=10)
        _, entries, rows = self.export()
        summary, = json.loads(entries["summary.json"])["sessions"]
        self.assertEqual(summary["state"], "Interrupted")
        self.assertEqual(summary["last_stage"], "WorkerRunning")
        self.assertEqual(summary["unfinished_operations"], 1)
        self.assertEqual(rows[-1]["operation_id"], summary["last_operation_id"])
        self.assertNotIn(SECRET.encode(), b"".join(entries.values()))

    def test_incomplete_shutdown_cannot_mask_interruption(self):
        writer = self.write()
        rows = self.records(writer["directory"])
        self.assertEqual(rows[-1]["kind"], "session_end")
        for key in ("outcome", "stage"):
            with self.subTest(key=key):
                damaged = copy.deepcopy(rows)
                del damaged[-1][key]
                segment = next(Path(writer["directory"]).glob("events-*.jsonl"))
                segment.write_text("".join(json.dumps(row) + "\n" for row in damaged), encoding="utf-8")
                self.assertEqual(self.summaries()[writer["id"]]["state"], "Interrupted")
                _, entries, exported = self.export()
                summary = json.loads(entries["summary.json"])["sessions"][0]
                self.assertEqual(summary["state"], "Interrupted")
                self.assertEqual(summary["skipped_records"], 1)
                self.assertNotEqual(exported[-1]["kind"], "session_end")

    def test_export_reconstructs_only_allowlisted_fields_and_safe_values(self):
        writer = self.write()
        injected = copy.deepcopy(self.records(writer["directory"])[0])
        injected.update({
            "sequence": 9001, "message": SECRET, "path": SECRET, "stack": SECRET,
            "document_name": SECRET, "operation_id": SECRET, "operation": SECRET,
            "source": SECRET, "stage": SECRET, "call_id": SECRET, "outcome": SECRET,
            "exception_kind": SECRET, "assembly_version": SECRET, "module_id": SECRET,
            "commit": SECRET, "os_version": SECRET, "runtime_version": SECRET,
            "host_revision": SECRET,
            "appearance_index": -1, "entity_index": -2, "property_index": -3,
            "appearance_name": SECRET, "entity_name": SECRET, "property_name": SECRET, "property_value": SECRET,
            "frames": [
                {"module_id": uuid.uuid4().hex, "token": 123, "il_offset": 0,
                 "method": SECRET, "file_name": SECRET},
                {"module_id": SECRET, "token": 12, "il_offset": 0},
            ],
        })
        self.append(writer["directory"], (json.dumps(injected) + "\n").encode("utf-8"))
        for sequence, field in enumerate(("appearance_index", "entity_index", "property_index"), 9002):
            malformed = dict(injected, sequence=sequence)
            malformed[field] = SECRET
            self.append(writer["directory"], (json.dumps(malformed) + "\n").encode("utf-8"))
        result, entries, rows = self.export()
        self.assertEqual(result["session_count"], 1)
        self.assertGreaterEqual(result["skipped_count"], 3)
        self.assertGreater(len(rows), 0)
        sanitized = next(row for row in rows if row["sequence"] == 9001)
        self.assertTrue({"appearance_index", "entity_index", "property_index"}.isdisjoint(sanitized))
        self.assertNotIn(SECRET, b"\n".join(entries.values()).decode("utf-8"))
        for row in rows:
            self.assertLessEqual(set(row), RECORD_FIELDS)
            self.assertEqual(row["session_id"], writer["id"])
            for frame in row.get("frames", []):
                self.assertLessEqual(set(frame), {"module_id", "token", "il_offset"})

    def test_export_skips_corrupt_oversized_and_unrelated_input(self):
        writer = self.write()
        original = self.records(writer["directory"])
        invalid = dict(original[0], schema=999, message=SECRET)
        payload = ((json.dumps(invalid) + "\n") +
                   '{"kind":"' + SECRET + '"}\n' +
                   '{"message":"' + SECRET * 100000 + '"}\n' +
                   '{"schema":1,"message":"' + SECRET)
        self.append(writer["directory"], payload.encode("utf-8"))
        (Path(writer["directory"]) / "raw-stack.txt").write_text(SECRET, encoding="utf-8")
        (self.root / "customer-project.sldprt").write_text(SECRET, encoding="utf-8")
        result, entries, rows = self.export()
        self.assertGreaterEqual(result["skipped_count"], 3)
        self.assertEqual(len(rows), len(original))
        self.assertNotIn(SECRET, b"\n".join(entries.values()).decode("utf-8"))
        self.assertEqual(self.summaries()[writer["id"]]["state"], "Completed")

    def test_export_does_not_traverse_a_symlinked_session_directory(self):
        valid = self.write()
        outside = self.base / "outside"
        outside.mkdir()
        foreign = self.write(root=outside)
        link = self.root / ("session-" + foreign["id"])
        self.make_symlink(Path(foreign["directory"]), link, directory=True)
        foreign_segment = next(Path(foreign["directory"]).glob("events-*.jsonl"))
        before = foreign_segment.read_bytes()
        result, entries, rows = self.export()
        self.assertEqual(result["session_count"], 1)
        self.assertEqual({row["session_id"] for row in rows}, {valid["id"]})
        self.assertNotIn(foreign["id"], self.summaries())
        self.assertEqual(foreign_segment.read_bytes(), before)
        self.assertTrue(link.is_symlink())

    def test_export_does_not_traverse_a_symlinked_event_segment(self):
        writer = self.write()
        source = sorted(Path(writer["directory"]).glob("events-*.jsonl"))[-1]
        external = self.base / "private-records.jsonl"
        poison = dict(self.records(writer["directory"])[0], sequence=987654321)
        external.write_text(json.dumps(poison) + "\n", encoding="utf-8")
        before = external.read_bytes()
        link = Path(writer["directory"]) / "events-99999999.jsonl"
        self.make_symlink(external, link)
        _, _, rows = self.export()
        self.assertNotIn(987654321, [row["sequence"] for row in rows])
        self.assertEqual(external.read_bytes(), before)
        self.assertTrue(source.is_file())

    def test_symlinked_storage_root_does_not_write_to_its_target(self):
        target = self.base / "outside"
        target.mkdir()
        self.make_symlink(target, self.root, directory=True)
        result = self.run_probe("disabled", self.root)
        self.assertFalse(result["enabled"])
        self.assertEqual(result["calls"], 2)
        self.assertTrue(result["same_exception"])
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual(self.summaries(), {})

    def test_missing_storage_root_below_symlink_does_not_create_target_directories(self):
        target = self.base / "outside"
        target.mkdir()
        self.make_symlink(target, self.root, directory=True)
        linked_root = self.root / "new-logs"
        result = self.run_probe("disabled", linked_root)
        self.assertFalse(result["enabled"])
        self.assertEqual(result["calls"], 2)
        self.assertTrue(result["same_exception"])
        self.assertFalse((target / "new-logs").exists())
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual(self.summaries(linked_root), {})

    def test_retention_does_not_follow_symlinked_session_paths(self):
        self.root.mkdir()
        foreign = self.write(root=self.base / "outside")
        link = self.root / ("session-" + foreign["id"])
        self.make_symlink(Path(foreign["directory"]), link, directory=True)
        before = {path.name: path.read_bytes() for path in Path(foreign["directory"]).iterdir() if path.is_file()}
        for _ in range(4):
            self.write(sessions=1)
        after = {path.name: path.read_bytes() for path in Path(foreign["directory"]).iterdir() if path.is_file()}
        self.assertEqual(after, before)

    def test_unrelated_directories_are_neither_exported_nor_pruned(self):
        self.root.mkdir()
        unrelated = self.root / "session-customer-project"
        unrelated.mkdir()
        private_file = unrelated / "events-00000001.jsonl"
        private_file.write_text(SECRET, encoding="utf-8")
        for _ in range(4):
            self.write(sessions=1)
        self.assertEqual(private_file.read_text(encoding="utf-8"), SECRET)
        result, entries, rows = self.export()
        self.assertEqual(result["session_count"], 1)
        self.assertGreater(len(rows), 0)
        self.assertNotIn(SECRET, b"\n".join(entries.values()).decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
