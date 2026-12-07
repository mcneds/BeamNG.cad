import sys
import unittest
from pathlib import Path
import json
import shutil
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/drive_profiling"))
from summarize import COLUMNS, FORMAT, summarize


class FrameProfileTests(unittest.TestCase):
    def setUp(self):
        self.rows = [[2, 8, .25], [2, 10, .5], [3, 12, 1], [4, 200, 15]]
        self.profile = dict(format=FORMAT, columns=COLUMNS, case="four moving", id="job", samples=self.rows)

    def test_selects_by_simulation_time_preserving_each_render_frame(self):
        result = summarize(self.profile, (2, 4))
        self.assertEqual(result["frames"], 3)
        self.assertEqual(result["frame_median_ms"], 10)
        self.assertAlmostEqual(result["frame_p95_ms"], 11.8)
        self.assertAlmostEqual(result["update_p95_ms"], .95)

    def test_original_strap_receipt_remains_readable(self):
        legacy = summarize(dict(id="original", count=4, samples=self.rows))
        self.assertEqual(legacy["case"], "4 straps")
        self.assertEqual(legacy["update_p95_ms"], summarize(self.profile)["update_p95_ms"])

    def test_rejects_unscorable_or_mislabeled_data(self):
        for change in (dict(columns=list(reversed(COLUMNS))), dict(format="future/v9"),
                       dict(samples=[[3, 10, 1], [2, 8, 1]]), dict(samples=[[2, 8, float('nan')]]),
                       dict(samples=[[2, 8, -1]]), dict(samples=[]), dict(id="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(self.profile | change)

    def test_cli_reads_file_run_or_archive_without_modifying_recordings(self):
        script = Path(__file__).resolve().parents[1] / "tools/drive_profiling/summarize.py"
        with tempfile.TemporaryDirectory(prefix="frame timings ") as temporary:
            archive = Path(temporary)
            run = archive / "trial"
            run.mkdir()
            profile = run / "perf.json"
            original = json.dumps(self.profile).encode()
            profile.write_bytes(original)
            for source in (profile, run, archive):
                with self.subTest(source=source):
                    result = subprocess.run([sys.executable, "-B", "-S", str(script), str(source),
                                             "--window", "2", "4"], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    rows = json.loads(result.stdout)
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(Path(rows[0]["source"]), profile)
                    self.assertEqual(rows[0]["job_id"], "job")
                    self.assertEqual(rows[0]["frames"], 3)
                    self.assertEqual(profile.read_bytes(), original)
                    self.assertEqual([p for p in archive.rglob("*") if p.is_file()], [profile])

    def test_cli_refuses_invalid_window_without_emitting_a_report(self):
        script = Path(__file__).resolve().parents[1] / "tools/drive_profiling/summarize.py"
        result = subprocess.run([sys.executable, "-B", "-S", str(script), "unused.json",
                                 "--window", "4", "2"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("finite increasing simulation-time window", result.stderr)
        self.assertEqual(result.stdout, "")

    @unittest.skipUnless(shutil.which("luajit") or shutil.which("lua"), "Lua interpreter unavailable")
    def test_sampler_calls_every_update_and_records_only_the_selected_window(self):
        sampler = Path(__file__).resolve().parents[1] / "tools/drive_profiling/frame_sampler.lua"
        script = """
local resets, calls = 0, 0
hptimer = function()
  return {stopAndReset = function() resets = resets + 1 end, stop = function() return .25 end}
end
local sampler = dofile(arg[1]).new('job', 'session', 'fixture', 2, 4)
local update = function() calls = calls + 1 end
sampler.measure(1, .02, update)
sampler.measure(2, .01, update)
sampler.measure(2, .012, update)
sampler.measure(4, .2, update)
local result = sampler.result()
assert(calls == 4 and resets == 4)
assert(result.id == 'job' and result.session_id == 'session' and result.case == 'fixture')
assert(#result.samples == 2 and result.samples[1][1] == result.samples[2][1])
assert(result.samples[1][2] == 10 and result.samples[2][2] == 12)
assert(result.samples[1][3] == .25 and result.columns[3] == 'update_ms')
"""
        result = subprocess.run([shutil.which("luajit") or shutil.which("lua"), "-", str(sampler)],
                                input=script, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
