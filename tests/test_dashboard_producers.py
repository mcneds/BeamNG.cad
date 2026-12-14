from contextlib import closing
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.api_campaign.roadmap import FINAL, final_review, inventory
from tools.mochi_campaign.dashboard.campaign_work import AREA, architecture, report, workflow


REVISION = "a" * 40
LANDING = "b" * 40
TREE = "c" * 40
OBSERVED = "2026-12-14T00:00:00Z"


class DashboardProducerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.database = self.root / "fixture.sqlite"
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executescript("""
                CREATE TABLE slices(branch TEXT, outcome TEXT, next TEXT, worktree TEXT,
                                    state TEXT, pr TEXT, landed TEXT, merged REAL, verified REAL, started REAL);
            """)
            connection.executemany("INSERT INTO slices VALUES(?,?,?,?,?,?,?,?,?,?)", [
                ("feature/private-branch", "Open H:/private/part.sldasm", "persistentReference=AAAABBBB",
                 "/mnt/secret/work", "blocked", "https://git.private/hidden/pull/10", "d" * 40, None, None, 45),
                ("fix/public-landing", "Read /tmp/secrets/result", r"Read \\private\share",
                 r"K:\private\project", "merged", "https://github.com/mcneds/BeamNG.cad/pull/42", "e" * 40, 200, 80, 10),
            ])
        self.files = {
            "ARCHITECTURE.md": "<!-- contracts: fixture -->",
            "tests/test_example.py": "",
            "beamng.cad/UI/button_help.json": json.dumps([{"coverage": "public"}]),
            AREA + "scenarios.json": json.dumps([{"id": "fixture", "rule": "Verify the declaration.",
                "counterexample": "Refuse incomplete inputs.", "owner": "ARCHITECTURE.md", "fixture": "tests/test_example.py",
                "operations": ["project.example"]}]),
            AREA + "offline-evidence.json": json.dumps({"protectedLanding": {
                "publicTreeMatchesReviewedHead": True, "merge": LANDING, "tree": TREE, "pr": 80,
            }}),
        }
        self.ancestor = True

    def git(self, *args):
        if args[0] == "rev-parse":
            return (TREE if args[-1].endswith("^{tree}") else REVISION) + "\n"
        if args[0] == "ls-tree":
            return "".join("100644 blob " + TREE + "\t" + path + "\0" for path in self.files)
        if args[0] == "merge-base":
            if not self.ancestor:
                raise subprocess.CalledProcessError(1, args)
            return ""
        if args[0] == "show" and args[1] == "-s":
            return "2026-12-14\n"
        if args[0] == "show":
            revision, path = args[1].split(":", 1)
            self.assertEqual(revision, REVISION)
            return self.files[path]
        self.fail(f"Unexpected Git arguments {args}")

    def test_work_report_reproducible_with_no_private_slice_columns(self):
        original = self.database.read_bytes()
        first = report(self.git, "fixture", self.database, OBSERVED)
        self.assertEqual(first, report(self.git, "fixture", self.database, OBSERVED))
        wire = json.dumps(first)
        for forbidden in ("private", "secret", "AAAABBBB", "eeeeee"):
            self.assertNotIn(forbidden, wire)
        flow = first["snapshot"]["workflow"]
        self.assertEqual((flow["active"], flow["merged"], flow["abandoned"]), (1, 1, 0))
        self.assertEqual(flow["queue"][0]["branch"], "Local slice")
        self.assertEqual(flow["recent"][0]["pr"], 42)
        self.assertEqual(flow["recent"][0]["minutes"], 2)
        self.assertEqual(self.database.read_bytes(), original)

    def test_refuses_missing_inputs_and_withholds_unmatched_historical_evidence(self):
        with self.assertRaises(sqlite3.OperationalError):
            workflow(self.root / "absent.sqlite")
        self.assertFalse((self.root / "absent.sqlite").exists())
        self.assertEqual(architecture(self.git, "fixture")["counts"]["operations"], 1)
        self.assertEqual(len(architecture(self.git, "fixture")["results"]), 1)
        self.ancestor = False
        self.assertEqual(architecture(self.git, "fixture")["results"], [])
        del self.files[AREA + "offline-evidence.json"]
        self.assertEqual(architecture(self.git, "fixture")["results"], [])
        del self.files["tests/test_example.py"]
        with self.assertRaisesRegex(ValueError, "Untracked architecture"):
            architecture(self.git, "fixture")

    def test_projects_admission_maps_into_the_existing_report_inventory(self):
        path = AREA + "scenarios.json"
        families = json.loads(self.files[path])
        scenario = families[0]
        scenario["operations"] = {"project.example": "BeamNG.Cad.Example.Open"}
        scenario["factories"] = {"Example.Open": None, "Example.Begin": "Commit"}
        self.files[path] = json.dumps(families)
        arch = architecture(self.git, "fixture")
        self.assertEqual(arch["families"][0]["operations"], ["project.example"])
        self.assertEqual(arch["families"][0]["factories"], ["Example.Open", "Example.Begin"])
        self.assertEqual(arch["counts"]["factories"], 2)
        scenario["operations"]["project.example"] = {"private": r"H:\secret\result"}
        self.files[path] = json.dumps(families)
        with self.assertRaisesRegex(ValueError, "bounded report text"):
            architecture(self.git, "fixture")

    def test_api_completion_requires_the_digest_inventory_and_independent_client(self):
        catalog = {"operations": [{"id": "project.example"}]}
        buttons = [
            {"id": "example", "group": "Workspace", "label": "Example", "description": "Run the fixture.",
             "coverage": "public", "operations": ["project.example"]},
            {"id": "read-help", "group": "Workspace", "label": "Read help", "description": "Open the guide.",
             "coverage": "interface"},
        ]
        wishlist = {"version": 1, "items": []}
        roadmap = inventory(buttons, catalog, wishlist)
        self.assertEqual(roadmap, inventory(buttons[::-1], catalog, wishlist))
        proof = {"version": 1, "inventorySha256": roadmap["inventorySha256"], "families": {"Workspace": {
            "routes": {"project.example": "fixture"},
            "independentClient": {"milestone": "fixture", "caller": "CLI", "matchedResult": "Saved inputs match."},
            "interfaceReview": {"read-help": "Documentation navigation"},
        }}}
        receipts = self.root / "receipts"
        receipts.mkdir()
        path = receipts / (FINAL + ".json")
        raw = json.dumps(proof).encode()
        gate = {"receiptSha256": hashlib.sha256(raw).hexdigest()}
        statuses = {"fixture": "verified"}
        self.assertFalse(final_review(self.root, gate, roadmap, statuses))
        path.write_bytes(raw)
        self.assertTrue(final_review(self.root, gate, roadmap, statuses))
        self.assertFalse(final_review(self.root, gate, {**roadmap, "inventorySha256": "0" * 64}, statuses))
        self.assertFalse(final_review(self.root, gate, roadmap, {"fixture": "failed"}))
        proof["families"]["Workspace"]["independentClient"]["milestone"] = FINAL
        changed = json.dumps(proof).encode()
        path.write_bytes(changed)
        self.assertFalse(final_review(self.root, gate, roadmap, statuses))
        self.assertFalse(final_review(self.root, {"receiptSha256": hashlib.sha256(changed).hexdigest()}, roadmap, statuses))
        buttons[0]["operations"] = ["project.missing"]
        with self.assertRaisesRegex(ValueError, "Unknown or missing"):
            inventory(buttons, catalog, wishlist)
        buttons[0]["operations"] = ["project.example"]
        buttons[0]["description"] = "Read /run/private/file"
        with self.assertRaisesRegex(ValueError, "private reference"):
            inventory(buttons, catalog, wishlist)

    def test_api_launcher_keeps_legacy_mode_and_requires_a_new_observation_for_roadmap(self):
        producer = importlib.import_module("tools.api_campaign.report")
        with patch.object(producer, "publish") as publish, redirect_stdout(io.StringIO()):
            producer.main(["--publish"])
            legacy = publish.call_args.args[0]
            self.assertNotIn("roadmap", legacy["snapshot"])
            publish.reset_mock()
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                producer.main(["--publish", "--roadmap"])
            publish.assert_not_called()
            producer.main(["--publish", "--roadmap", "--observed", OBSERVED])
            report = publish.call_args.args[0]
            self.assertEqual(report["observed"], OBSERVED)
            self.assertNotEqual(report["digest"], legacy["digest"])
            self.assertFalse(report["snapshot"]["roadmap"]["complete"])
