"""Exercise shipped offline owners outside the repository and the public CLI argv boundary."""
import argparse
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/offline-experiments"


def staged_probe(root, repository):
    """Run in an isolated child; no production import may read the source checkout."""
    pipeline = root / "bundle/FramePipeline"
    inputs = root / "inputs"
    output = root / "output"
    output.mkdir()
    os.chdir(output)
    forbidden = os.path.normcase(os.path.realpath(repository))
    sys.path[:] = [str(pipeline)] + [entry for entry in sys.path
        if not (os.path.normcase(os.path.realpath(entry)) == forbidden
                or os.path.normcase(os.path.realpath(entry)).startswith(forbidden + os.sep))]
    denied = []

    def audit(event, arguments):
        if event in {"open", "os.listdir", "os.scandir", "os.chdir"} and arguments:
            path = arguments[0]
            if isinstance(path, (str, bytes, os.PathLike)):
                path = os.path.normcase(os.path.realpath(os.fsdecode(path)))
                if path == forbidden or path.startswith(forbidden + os.sep):
                    denied.append((event, path))
                    raise PermissionError("Repository read denied by packaging check: " + path)
        if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"}:
            raise AssertionError("Offline owner attempted process execution: " + event)

    sys.addaudithook(audit)
    try:
        (repository / "AGENTS.md").read_bytes()
    except PermissionError:
        pass
    else:
        raise AssertionError("Repository-read guard did not refuse its self-check")
    self_checks = len(denied)

    import numpy as np
    from mcap.writer import Writer
    import telemetry_import
    import experiment_authoring

    # Exercise the shipped importer's own CLI and read back its pinned artifact.
    response = io.StringIO()
    with contextlib.redirect_stdout(response):
        code = telemetry_import.main([
            "recording.importTelemetry", "--source", str(inputs / "replay-controls.csv"),
            "--mapping", str(inputs / "replay-mapping.json"), "--output", str(output / "csv")])
    assert code == 0, response.getvalue()
    imported = json.loads(response.getvalue())
    receipt, arrays = telemetry_import.load_recording(output / "csv", imported["receiptSha256"])

    # A real MCAP container exercises the optional reader dependency after relocation.
    with (inputs / "replay-controls.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    with (output / "controls.mcap").open("xb") as stream:
        writer = Writer(stream)
        writer.start(profile="", library="beamng.cad synthetic packaging fixture")
        schema = {"type": "object", "properties": {key: {"type": "number"} for key in rows[0]}}
        schema_id = writer.register_schema("SyntheticControls", "jsonschema", json.dumps(schema).encode())
        channel = writer.register_channel("/controls", "json", schema_id)
        for row in rows:
            stamp = int(row["time_ms"]) * 1_000_000
            data = json.dumps({key: float(value) for key, value in row.items()}).encode()
            writer.add_message(channel_id=channel, log_time=stamp, publish_time=stamp, data=data)
        writer.finish()
    mapping = json.loads((inputs / "replay-mapping.json").read_bytes())
    mapping.update(format="mcap-json", topic="/controls", time={"field": "log_time", "unit": "ns"})
    telemetry_import.import_recording(output / "controls.mcap", mapping, output / "mcap")
    _, mcap_arrays = telemetry_import.load_recording(output / "mcap")
    assert list(arrays) == list(mcap_arrays)
    for channel in arrays:
        np.testing.assert_array_equal(arrays[channel], mcap_arrays[channel])

    experiment = experiment_authoring.prepare_experiment(inputs / "authoring-experiment.json",
                                                        output=output / "experiment")
    assert experiment["request"]["plan"]["values"] == [7, 8, 9]
    assert [point["effectiveRatio"] for point in experiment["points"]] == [-7, -8, -9]
    assert not experiment["submitted"]
    assert experiment["qualificationStatus"] == "not_qualified"
    assert experiment["request"]["plan"] == json.loads((output / "experiment/plan.json").read_bytes())

    # JSON clients may send integral ratios as doubles; the existing owner still
    # revalidates the saved plan and preserves the originally pinned representation.
    import sweep_jobs
    args = argparse.Namespace(manifest=Path(experiment["request"]["manifest"]),
        snapshot=experiment["association"]["snapshot"], device="rearReduction", values=[7., 8., 9.],
        scenario="acceleration", repeats=2, no_ui=True, cgal=None, package=None, startup_timeout=None,
        game=output / "unlaunched-game", profile=output / "unused-profile")
    prepared = sweep_jobs.PreparedSweep.from_saved(args, experiment["request"]["plan"])
    assert json.loads(prepared.payload)["plan"] == experiment["request"]["plan"]

    replay_spec = dict(format="beamng.cad.replay-request", version=1,
        recording=dict(path="mcap", receiptSha256=hashlib.sha256((output / "mcap/reduction.json").read_bytes()).hexdigest()),
        association=mapping["association"], controls=["steer", "throttle", "brake", "clutch"],
        units=dict(t="s", steer="1", throttle="1", brake="1", clutch="1"))
    replay = experiment_authoring.prepare_replay(replay_spec, base_dir=output, output=output / "replay")
    np.testing.assert_allclose(replay["samples"],
                               [[0, 0, 0, 0, 1], [.1, .1, .2, 0, .5], [.2, -.1, .4, 0, 0], [.3, 0, 0, .7, 0]])
    assert replay["sampleCount"] == 4
    assert replay["nativeReplay"]["status"] == "unsupported"
    assert replay["coordinates"]["steer"] == "right"
    assert not replay["submitted"]
    assert replay["qualificationStatus"] == "not_qualified"
    assert receipt["provenance"]["kind"] == "synthetic"
    assert not list(root.rglob("jobs.sqlite3"))
    assert len(denied) == self_checks, denied
    for name, module in sys.modules.items():
        path = getattr(module, "__file__", None)
        if path:
            path = os.path.normcase(os.path.realpath(path))
            assert path != forbidden and not path.startswith(forbidden + os.sep), name
    for name in ("telemetry_import", "experiment_authoring", "sweep_jobs", "harness_jobs", "calibration_worker"):
        assert Path(sys.modules[name].__file__).resolve().is_relative_to(pipeline), name
    return dict(repositoryReads=0, guardSelfChecks=self_checks, csvMcapIdentical=True,
                sweepValues=[7, 8, 9], replaySamples=4, submitted=False)


class OfflinePackagingTests(unittest.TestCase):
    def test_registered_sidecars_work_without_repository_reads_or_execution(self):
        previous = sys.path[:]
        try:
            sys.path.insert(0, str(ROOT / "tools"))
            spec = importlib.util.spec_from_file_location("offline_packaging_inventory", ROOT / "tools/check-project-map.py")
            checker = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(checker)
        finally:
            sys.path[:] = previous
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
        paths = [path for path in paths if path]
        roles = checker.load_project_map(ROOT).roles_for(paths)
        inventory, errors = checker.runtime_inventory(roles, ROOT)
        self.assertEqual(errors, [])
        self.assertTrue({"FramePipeline/telemetry_import.py", "FramePipeline/experiment_authoring.py"} <= inventory)
        self.assertFalse(any(Path(path).name in {"offline_experiments.py", "recording_compare.py", "harness_mcp.py"}
                             for path in inventory))
        with tempfile.TemporaryDirectory(prefix="offline-package-") as temp:
            root = Path(temp).resolve()
            bundle = root / "bundle"
            for relative in inventory:
                if relative.startswith("FramePipeline/calibration/"):
                    source = ROOT / "dependencies/cad-calibration" / relative.removeprefix("FramePipeline/calibration/")
                else:
                    source = ROOT / "beamng.cad" / relative
                target = bundle / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            _, _, errors = checker.check_project(ROOT, paths, output=bundle)
            self.assertEqual(errors, [])
            shutil.copytree(FIXTURE, root / "inputs")
            probe = root / "staged probe.py"
            shutil.copyfile(__file__, probe)
            process = subprocess.run([sys.executable, "-E", "-B", str(probe), "--staged-probe", str(root), str(ROOT)],
                                     cwd=root, capture_output=True, text=True, timeout=60)
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
            result = json.loads(process.stdout)
            self.assertEqual(result, dict(repositoryReads=0, guardSelfChecks=1, csvMcapIdentical=True,
                                          sweepValues=[7, 8, 9], replaySamples=4, submitted=False))

    def test_external_json_cli_preserves_literal_argument_paths(self):
        # This checks the argv/JSON boundary used by ProcessBuilder clients. It
        # deliberately makes no claim to execute the MATLAB language adapter.
        with tempfile.TemporaryDirectory(prefix="offline-client-") as temp:
            root = Path(temp)
            source = root / "input's & $literal.csv"
            mapping = root / "mapping's & $literal.json"
            output = root / "output's & $literal"
            shutil.copyfile(FIXTURE / "replay-controls.csv", source)
            shutil.copyfile(FIXTURE / "replay-mapping.json", mapping)
            command = [sys.executable, "-B", str(ROOT / "tools/api_campaign/offline_experiments.py"),
                       "recording.importTelemetry", "--source", str(source), "--spec", str(mapping), "--output", str(output)]
            process = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
            self.assertEqual(process.stderr, "")
            receipt = json.loads(process.stdout)
            self.assertEqual(receipt["qualificationStatus"], "not_qualified")
            self.assertTrue((output / "channels.npz").is_file())
            original = (output / "reduction.json").read_bytes()
            refused = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
            self.assertIn("fresh", json.loads(refused.stdout)["error"])
            self.assertEqual((output / "reduction.json").read_bytes(), original)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--staged-probe":
        print(json.dumps(staged_probe(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())))
    else:
        unittest.main()
