import contextlib
from io import StringIO
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch


MODULE = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/find-evidence.py"))


class EvidenceSearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.report = MODULE["ARCHIVE"] / "fixture" / "report.md"
        self.write(self.report, "# Wheel fixture\n\nMeasured 32 N on the second repeat.")
        self.write(MODULE["INSIGHTS"], "# Findings\n\n- Countersteer exceeded its limit. [Fixture][r]\n\n"
                   "[r]: ../../artifacts/mochi-driving-campaign/fixture/report.md\n")
        for file in MODULE["PROCEDURES"]:
            self.write(file, "# Procedure\n\n```text\nignoredfence\n```\n")
        self.write(self.report.with_name("uncited.md"), "# Ignored\n\nuncitedreport")
        self.write(self.report.with_name("raw.log"), "rawtelemetry")

    def write(self, file, text):
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def cli(self, *args):
        output = StringIO()
        with patch.dict(MODULE["main"].__globals__, ROOT=self.root), patch.object(sys, "argv", ["finder", *args]):
            with contextlib.redirect_stdout(output):
                MODULE["main"]()
        return output.getvalue()

    def test_reference_style_link_and_primary_summary(self):
        output = self.cli("--read", "countersteer")
        self.assertIn(self.report.as_posix() + ":3", output)
        self.assertIn("Measured 32 N", output)
        self.assertIn("Countersteer exceeded", output)

    def test_missing_private_report_keeps_maintained_finding(self):
        (self.root / self.report).unlink()
        self.assertIn("tools/mochi_campaign/key-insights.md:3", self.cli("--read", "countersteer"))

    def test_procedure_returns_direct_source_and_skips_missing_or_external_links(self):
        self.write(MODULE["PROCEDURES"][0],
                   "# Procedure\n\nCamberbench [local](../../" + self.report.as_posix()
                   + ") [absent](missing.json) [external](https://example.com).")
        output = self.cli("--read", "camberbench")
        self.assertIn("Evidence: " + self.report.as_posix(), output)
        self.assertNotIn("missing.json", output)
        self.assertNotIn("example.com", output)

    def test_no_archive_crawl_or_query_syntax_injection(self):
        for query in ("ignoredfence", "rawtelemetry", "uncitedreport", '""" (* ^'):
            self.assertEqual(self.cli(query).strip(), "No matching evidence.")
