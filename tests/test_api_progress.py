import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.api_campaign.report import ROOT as CAMPAIGN, report


class ApiProgressTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for directory in ("evidence", "receipts"):
            shutil.copytree(CAMPAIGN / directory, self.root / directory)
        shutil.copyfile(CAMPAIGN / "checkpoint.json", self.root / "checkpoint.json")

    def status(self, gate):
        checkpoint = json.loads((self.root / "checkpoint.json").read_bytes())
        rows = report(self.root)["snapshot"]["milestones"]
        return next(row["status"] for spec, row in zip(checkpoint["milestones"], rows) if spec["id"] == gate)

    def test_checkpoint_fits_the_dashboard_milestone_limits(self):
        snapshot = report(self.root)["snapshot"]
        self.assertLessEqual(len(snapshot["next"].encode("utf-16-le")) // 2, 400)
        checkpoint = json.loads((self.root / "checkpoint.json").read_bytes())
        self.assertEqual(len(snapshot["milestones"]), len(checkpoint["milestones"]))
        self.assertIn(len(snapshot["milestones"]), range(1, 1025))
        for row in snapshot["milestones"]:
            self.assertIn(len(row["label"].encode("utf-16-le")) // 2, range(1, 101))

    @unittest.skipUnless(shutil.which("node"), "Dashboard validator requires Node")
    def test_dashboard_accepts_the_full_checkpoint_and_roadmap(self):
        root = CAMPAIGN.parents[1]
        snapshots = [report(CAMPAIGN, inventory)["snapshot"] for inventory in (None, root)]
        subprocess.run(["node", "--input-type=module", "-e", """
            import {readFileSync} from 'node:fs';
            import {validMilestones} from './tools/mochi_campaign/dashboard/public/report-contract.js';
            for (const snapshot of JSON.parse(readFileSync(0, 'utf8'))) {
                if (!validMilestones(snapshot)) throw new Error('Dashboard refused API checkpoint');
            }
        """], cwd=root, input=json.dumps(snapshots), text=True, check=True)

    def test_delivery_inspection_distinguishes_selected_and_installed_revisions(self):
        gate_id = "package-inspect-delivery"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        original = path.read_bytes()
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        for mutation in ("installed latest", "different project", "unchanged selection"):
            with self.subTest(mutation=mutation):
                receipt = json.loads(original)
                first, latest = receipt["cases"]["A"], receipt["cases"]["B"]
                if mutation == "installed latest":
                    latest["installed"] = latest["archive"]
                    latest["state"] = "matching"
                elif mutation == "different project":
                    latest["project"] = "0" * 32
                else:
                    latest["receipt"] = first["receipt"]
                path.write_bytes(json.dumps(receipt).encode())
                gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                checkpoint_path.write_text(json.dumps(checkpoint))
                self.assertEqual(self.status(gate_id), "failed")

    def test_open_companion_requires_the_previous_project_to_activate_the_current_assembly(self):
        gate_id = "companion-open-linked"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["observations"]["previous-button"]["previous"]["assembly"] = "0"*64
        path.write_text(json.dumps(receipt))
        checkpoint = self.root / "checkpoint.json"
        state = json.loads(checkpoint.read_bytes())
        gate = next(row for row in state["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint.write_text(json.dumps(state))
        self.assertEqual(self.status(gate_id), "failed")

    def test_companion_verdict_rejects_ambiguous_reduced_observations(self):
        gate_id = "companion-open-linked"
        path = self.root / "receipts" / (gate_id + ".json")
        original = path.read_bytes()
        checkpoint = self.root / "checkpoint.json"
        state = json.loads(checkpoint.read_bytes())
        gate = next(row for row in state["milestones"] if row["id"] == gate_id)
        for case in ("duplicate", "boolean", "false guards", "repeated guard", "extra role",
                     "blank configuration", "loading configuration"):
            with self.subTest(case=case):
                receipt = json.loads(original)
                if case == "boolean":
                    receipt["version"] = True
                elif case == "false guards":
                    receipt["guards"] = dict.fromkeys(receipt["guards"], False)
                elif case == "repeated guard":
                    receipt["guards"].append("stale_receipt")
                elif case == "extra role":
                    receipt["observations"]["source-button"]["previous"] = {}
                elif case in ("blank configuration", "loading configuration"):
                    for roles in receipt["observations"].values():
                        for observed in roles.values():
                            observed["configuration"] = " " if case == "blank configuration" else "??Config??"
                raw = json.dumps(receipt).encode()
                if case == "duplicate":
                    raw = b'{"guards":false,' + raw[1:]
                path.write_bytes(raw)
                gate["receiptSha256"] = hashlib.sha256(raw).hexdigest()
                checkpoint.write_text(json.dumps(state))
                self.assertEqual(self.status(gate_id), "failed")

    def test_reopening_requires_the_correct_profile_and_source_on_each_route(self):
        path = self.root / "receipts/project-open-saved.json"
        receipt = json.loads(path.read_bytes())
        checkpoint = self.root / "checkpoint.json"
        state = json.loads(checkpoint.read_bytes())
        gate = next(m for m in state["milestones"] if m["id"] == "project-open-saved")
        self.assertEqual(self.status(gate["id"]), "verified")
        for client, route, field in (("ui", "resumeB", "document"), ("api", "explicitB", "profileSha256")):
            with self.subTest(route=route):
                changed = json.loads(json.dumps(receipt))
                changed["observations"][client][route][field] = receipt["fixtures"]["A"][field]
                raw = json.dumps(changed).encode()
                path.write_bytes(raw)
                gate["receiptSha256"] = hashlib.sha256(raw).hexdigest()
                checkpoint.write_bytes(json.dumps(state).encode())
                self.assertEqual(self.status(gate["id"]), "failed")

    def test_fresh_project_requires_native_and_independent_saved_outputs(self):
        # Schema fixture in the test's temporary campaign. No CAD acceptance evidence is published.
        gate_id = "project-create-from-cad"
        pins = {k: hashlib.sha256(k.encode()).hexdigest() for k in (
            "addInSha256", "documentSha256", "catalogSha256", "seedSha256", "seedProfileSha256")}
        evidence = dict(gate=gate_id, decision="passed", checks=["Reopen both clients' output for every mode."],
                        nativeRun="fixture", solidWorksRevision="fixture", **pins)
        receipt = dict(version=1, operation="project.createFresh", nativeRun="fixture", runtime="fixture",
                       hostProcess=10, guards=dict(process=11, blockers=["stale_document", "invalid_mode", "cancelled",
                       "stale_project", "stale_profile", "wrong_document", "invalid_layout"]),
                       contention=dict(occupiedRejected=True, partialProject=False, occupiedProfilePreserved=True,
                                       accepted=1, publishedPair=True), modes={}, **pins)
        for index, name in enumerate(("authored", "legacy", "layout")):
            clients = {}
            for offset, caller in enumerate(("button", "api")):
                identity = format(2 * index + offset + 1, "032x")
                client = dict(projectId=identity, profileSha256="a"*64, normalizedProjectSha256="b"*64,
                              projectSha256=hashlib.sha256(identity.encode()).hexdigest(),
                              receiptSha256=hashlib.sha256((identity + caller).encode()).hexdigest())
                clients[caller] = client
            receipt["modes"][name] = dict(clients=clients, roles=["frame"] if name=="authored" else ["frame", "engine"],
                                          choices={"front_suspension": "strut" if name=="layout" else "arm"})
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["evidence"] = f"evidence/{gate_id}.json"
        evidence_file = self.root / gate["evidence"]
        evidence_file.write_text(json.dumps(evidence))
        gate["evidenceSha256"] = hashlib.sha256(evidence_file.read_bytes()).hexdigest()

        def verify(payload):
            wire = json.dumps(payload).encode()
            (self.root / "receipts" / (gate_id + ".json")).write_bytes(wire)
            gate["receiptSha256"] = hashlib.sha256(wire).hexdigest()
            checkpoint_path.write_text(json.dumps(checkpoint))
            return self.status(gate_id)

        self.assertEqual(verify(receipt), "verified")
        for label in ("absent button", "different profile", "same process", "partial output", "reused identity", "stale input"):
            with self.subTest(case=label):
                altered = json.loads(json.dumps(receipt))
                clients = altered["modes"]["layout"]["clients"]
                if label == "absent button":
                    del clients["button"]
                elif label == "different profile":
                    clients["button"]["profileSha256"] = "0"*64
                elif label == "same process":
                    altered["guards"]["process"] = altered["hostProcess"]
                elif label == "partial output":
                    altered["contention"]["partialProject"] = True
                elif label == "reused identity":
                    clients["button"]["projectId"] = clients["api"]["projectId"]
                else:
                    altered["documentSha256"] = "1"*64
                self.assertEqual(verify(altered), "failed")

    def test_mount_capture_requires_matching_persisted_facts(self):
        gate_id = "component-mount-capture"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["apiFactsSha256"] = "0" * 64
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_archive_spawn_cannot_credit_the_wrong_revision(self):
        gate_id = "package-archive-spawn"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["mismatch"]["identityMatched"] = True
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_suite_gate_detects_concealed_live_threshold_difference(self):
        gate_id = "package-scenario-suite"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["differentLiveChecks"] = []
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_inspection_rejects_button_highlighting_physics_for_appearance(self):
        gate_id = "component-assignment-inspect"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        roles = receipt["roles"]
        roles["appearance"]["clients"]["button"]["bodyIds"] = roles["physical"]["expected"]
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_import_rejects_mismatched_fork_contents(self):
        gate_id = "project-import-template"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["clients"]["api"]["payloadSha256"] = "0" * 64
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_reset_requires_a_byte_identical_backup(self):
        gate_id = "project-reset-template"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["clients"]["api"]["backupSha256"] = receipt["clients"]["api"]["projectSha256"]
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_packaging_rejects_a_mismatched_physics_seal_after_repinning(self):
        gate_id = "component-package-appearances"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["clients"]["build-button"]["physicsSha256"] = "0" * 64
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_alignment_rejects_wrong_units_even_if_the_receipt_digest_is_updated(self):
        gate_id = "component-align-appearance"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["steps"][0]["transform"][3] *= 1000
        path.write_bytes(json.dumps(receipt).encode())
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_visual_assignment_rejects_a_reopened_physical_mesh_reported_as_appearance(self):
        gate_id = "component-visual-assignment"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        for client in receipt["clients"].values():
            client["reopened"]["appearance"]["bodyIds"] = sorted(receipt["physicalBodyIds"])
        path.write_bytes(json.dumps(receipt).encode())
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_named_group_creation_rejects_reuse_of_existing_identity(self):
        gate_id = "component-create-group"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        rows = receipt["steps"]
        rows[1]["clients"]["api"]["component"] = rows[0]["clients"]["api"]["component"]
        path.write_bytes(json.dumps(receipt).encode())
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_companion_recovery_preserves_source_and_both_clients_select_the_same_body(self):
        gate_id = "companion-body-exclusion"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        raw = path.read_bytes()
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        for mutation in ("wrong_body", "source_write"):
            with self.subTest(mutation=mutation):
                receipt = json.loads(raw)
                case = receipt["cases"]["recovery"]["api"]
                if mutation == "wrong_body":
                    case["removedSourceBody"] = "body_" + "0" * 24
                else:
                    case["pins"]["SavedSourceProjectSha256"] = "0" * 64
                path.write_bytes(json.dumps(receipt).encode())
                gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                checkpoint_path.write_text(json.dumps(checkpoint))
                self.assertEqual(self.status(gate_id), "failed")

    def test_assignment_rejects_changed_generation_method_and_incorrect_saved_bodies(self):
        gate_id = "component-physical-assignment"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        raw = path.read_bytes()
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        for field, value in (("method", "auto"), ("bodyIds", [])):
            with self.subTest(field=field):
                receipt = json.loads(raw)
                for client in ("button", "api"):
                    receipt["steps"][0]["clients"][client][field] = value
                path.write_text(json.dumps(receipt))
                gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                checkpoint_path.write_text(json.dumps(checkpoint))
                self.assertEqual(self.status(gate_id), "failed")

    def test_preview_rejects_a_visual_part_with_independent_collision(self):
        gate_id = "component-preview-cad"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        for client in ("solidworks", "api"):
            receipt["visual"][client]["counts"]["collision_triangles"] = 44
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_estimate_rejects_halfshaft_spacing_for_hood(self):
        gate_id = "component-estimate-cad"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        for client in ("api", "solidworks"):
            receipt[client]["result"]["spacing_m"] = 0.0858333386264007
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_refresh_receipt_rejects_changed_native_surface_area(self):
        gate_id = "tagged-cad-refresh"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        areas = receipt["solidworks"]["surfaceAreaM2"]
        areas[next(iter(areas))] += 0.001
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_attachment_receipt_rejects_reused_vehicle_evidence(self):
        gate_id = "package-attachment-checks"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        row = receipt["solidworks"]["attempts"][0]
        row["spawned"]["job_id"] = receipt["cli"]["attempts"][0]["jobId"]
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_calibration_receipt_requires_retained_original_bytes(self):
        gate_id = "build-vehicle-calibration"
        self.assertEqual(self.status(gate_id), "verified")
        path = self.root / "receipts" / (gate_id + ".json")
        receipt = json.loads(path.read_bytes())
        receipt["sidecarSha256"] = "0"*64
        path.write_text(json.dumps(receipt))
        checkpoint_path = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        gate = next(row for row in checkpoint["milestones"] if row["id"] == gate_id)
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint_path.write_text(json.dumps(checkpoint))
        self.assertEqual(self.status(gate_id), "failed")

    def test_scored_failure_can_be_a_verified_recording(self):
        self.assertEqual(self.status("recorded-sweep"), "verified")
        self.assertEqual(self.status("runtime-identity"), "verified")
        self.assertEqual(self.status("native-capture"), "reviewed")

    def test_authored_device_and_signed_ratio_must_match_pinned_build(self):
        def write(path, data):
            raw = json.dumps(data).encode()
            path.write_bytes(raw)
            return hashlib.sha256(raw).hexdigest()

        def apply_direction(value):
            if isinstance(value, list):
                for item in value:
                    apply_direction(item)
            elif isinstance(value, dict):
                if "runtimeDevice" in value or "compiledRatio" in value:
                    value["runtimeDevice"] = "drive_rearReduction"
                for key in ("effectiveRatio", "compiledRatio", "observedRatio"):
                    if key in value:
                        value[key] = -abs(value[key])
                for child in value.values():
                    apply_direction(child)

        checkpoint_file = self.root / "checkpoint.json"
        checkpoint = json.loads(checkpoint_file.read_bytes())
        for gate in checkpoint["milestones"]:
            if gate["id"] not in ("runtime-identity", "recorded-sweep"):
                continue
            with self.subTest(gate=gate["id"]):
                for revision in gate["buildReceipts"]:
                    build = self.root / "receipts/builds" / (revision + ".json")
                    data = json.loads(build.read_bytes())
                    apply_direction(data)
                    gate["buildReceipts"][revision] = write(build, data)
                receipt = self.root / "receipts" / (gate["id"] + ".json")
                evidence = self.root / gate["evidence"]
                for key, file in (("receiptSha256", receipt), ("evidenceSha256", evidence)):
                    data = json.loads(file.read_bytes())
                    apply_direction(data)
                    gate[key] = write(file, data)
                write(checkpoint_file, checkpoint)
                self.assertEqual(self.status(gate["id"]), "verified")
                # Re-pinning a different build field must invalidate the observation.
                data = json.loads(build.read_bytes())
                gate["buildReceipts"][revision] = write(build, dict(data, runtimeDevice="otherDevice"))
                write(checkpoint_file, checkpoint)
                self.assertEqual(self.status(gate["id"]), "failed")
                data["effectiveRatio"] = abs(data["effectiveRatio"])
                gate["buildReceipts"][revision] = write(build, data)
                write(checkpoint_file, checkpoint)
                self.assertEqual(self.status(gate["id"]), "failed")

    def test_passed_label_cannot_override_failed_identity_check(self):
        path = self.root / "evidence/runtime-identity.json"
        evidence = json.loads(path.read_bytes())
        evidence["checks"] = [{"name": "identity", "status": "failed"}]
        path.write_text(json.dumps(evidence))
        # Even an author who pins the new summary cannot override its failed identity check.
        checkpoint = self.root / "checkpoint.json"
        data = json.loads(checkpoint.read_bytes())
        gate = next(row for row in data["milestones"] if row["id"] == "runtime-identity")
        gate["evidenceSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint.write_text(json.dumps(data))
        self.assertEqual(self.status("runtime-identity"), "failed")

    def test_wrong_spawn_and_tampered_receipt_fail_closed(self):
        path = self.root / "evidence/runtime-identity.json"
        evidence = json.loads(path.read_bytes())
        evidence["recordings"][0]["observed"]["vehicleId"] += 1
        path.write_text(json.dumps(evidence))
        self.assertEqual(self.status("runtime-identity"), "failed")
        path = self.root / "receipts/recorded-sweep.json"
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(self.status("recorded-sweep"), "failed")
        path.unlink()
        self.assertEqual(self.status("recorded-sweep"), "failed")

    def test_runtime_child_requires_the_observed_parent(self):
        path = self.root / "receipts/runtime-ui.json"
        receipt = json.loads(path.read_bytes())
        self.assertEqual(self.status("runtime-ui"), "verified")
        receipt["childBuild"]["parentRevision"] = receipt["otherBuild"]["revision"]
        path.write_bytes(json.dumps(receipt).encode())
        checkpoint = self.root / "checkpoint.json"
        data = json.loads(checkpoint.read_bytes())
        gate = next(row for row in data["milestones"] if row["id"] == "runtime-ui")
        gate["receiptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        checkpoint.write_bytes(json.dumps(data).encode())
        self.assertEqual(self.status("runtime-ui"), "failed")
