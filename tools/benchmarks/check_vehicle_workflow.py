"""Verify Analytic Roadster through the shipped offline CLI and registered sidecars.

Run from a clean checkout with requirements.txt installed. Every check is required;
missing dependencies, absent operations, skipped tests and refused builds fail.
No native application is launched, and the original fixture is never modified.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import unittest
import zipfile

import vehicle_benchmark as benchmark


ROOT = Path(__file__).resolve().parents[2]
REFERENCE = Path(__file__).with_name("current-baseline.json")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def numerical_environment():
    """Observe the active libraries in the interpreter used to launch every build."""
    import math
    import platform
    from importlib.metadata import version
    import numpy as np
    import scipy.linalg
    from threadpoolctl import threadpool_info

    def library(path):
        return dict(file=Path(path).name, sha256=benchmark.digest(Path(path)))

    backends = [item for item in threadpool_info() if item["user_api"] == "blas"]
    for backend in backends:
        backend["library"] = library(backend.pop("filepath"))
    host = dict(system=platform.system(), machine=platform.machine(),
                libc=list(platform.libc_ver()) if sys.platform == "linux" else [])
    if sys.platform == "win32":
        host["windows_build"] = sys.getwindowsversion().build
    return dict(
        python=platform.python_version(), platform=host,
        packages={name: version(name) for name in ("numpy", "scipy", "Pillow", "matplotlib", "threadpoolctl")},
        native_modules=dict(python_executable=library(Path(sys.base_prefix) / "python312.dll" if sys.platform == "win32" else sys.executable),
                            python_math=library(math.__file__) if hasattr(math, "__file__") else {},
                            numpy_umath=library(np._core._multiarray_umath.__file__),
                            scipy_flapack=library(scipy.linalg._flapack.__file__)),
        blas=backends)


def fingerprint(environment):
    modules = environment["native_modules"]
    return dict(python=environment["python"].split()[0], packages=environment["packages"],
                platform=environment["platform"],
                interpreter=modules["python_executable"]["sha256"], math=modules["python_math"].get("sha256"),
                numpy=modules["numpy_umath"]["sha256"], scipy=modules["scipy_flapack"]["sha256"],
                blas=sorted([dict(library=b["library"]["sha256"], architecture=b["architecture"],
                                  threads=b["num_threads"], version=b["version"])
                             for b in environment["blas"]], key=lambda b: b["library"]))


def select_producer(catalog, observed):
    matches = [p for p in catalog["producers"] if p["fingerprint"] == observed]
    require(len(matches) == 1, "Unknown or ambiguous numerical producer. Review receipts/producer.json")
    return matches[0]


def exact_reference(golden, reference, producer):
    """Change only the reviewed numerical outputs. All other entries come from the original."""
    if "outputs" not in producer:
        require(producer["id"] == "linux-skylakex", "Missing exact producer outputs")
        return golden, reference
    outputs = producer["outputs"]
    expected = copy.deepcopy(golden)
    build = expected["build"]
    jbeam, = (path for path in build["files"] if path.endswith(".jbeam"))
    build["files"][jbeam] = outputs["jbeam_sha256"]
    for key in ("payload_sha256", "generated_mass_kg", "numerical_support_mass_kg"):
        build[key] = outputs[key]
    build["physics_sha256"] = outputs["restored_mass_physics_sha256"]
    return expected, dict(reference, physics_sha256=outputs["physics_sha256"])


def physics_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def check_physics_transition(snapshot, golden, reference):
    """Allow only the separately pinned source-mass sum result, with exact seals."""
    value = snapshot["value"]
    require(physics_digest(value) == snapshot["sha256"] == reference["physics_sha256"],
            "Current physics snapshot does not match the reviewed integration baseline")
    delta = reference["physical_snapshot_difference"]
    require(delta["path"] == "/contract/cad_dry_mass_kg", "Unexpected integration exception")
    require(type(value["contract"]["cad_dry_mass_kg"]) is float
            and value["contract"]["cad_dry_mass_kg"] == delta["current"],
            "Current source-mass sum differs from the exact reviewed value")
    original = copy.deepcopy(value)
    original["contract"]["cad_dry_mass_kg"] = delta["historical"]
    require(physics_digest(original) == golden["build"]["physics_sha256"],
            "Physics differs from the historical reference beyond the reviewed mass sum")


def check_baseline(directory, golden, reference):
    summary = benchmark.packaged_summary(directory)
    frame = benchmark.read(directory / "manifest.json")["frame_calibration"]
    require(frame["qualification_status"] == "diagnostic" and frame["local_mount_reference_qualified"] is False,
            "The synthetic frame's local physical reference must remain unqualified")
    require(summary["files"] == golden["build"]["files"], "Exact producer package entry bytes changed")
    for field in ("payload_sha256", "explicit_nodes", "explicit_beams", "wheels", "joints",
                  "generated_mass_kg", "numerical_support_mass_kg", "recording_status", "qualification_status"):
        require(summary[field] == golden["build"][field], "Exact producer baseline differs: " + field)
    snapshot = benchmark.read(directory / "physics.snapshot.json")
    check_physics_transition(snapshot, golden, reference)
    require(summary["physics_sha256"] == snapshot["sha256"], "Package receipt and physical snapshot differ")
    return summary


# The launcher starts outside the checkout. The staged worker cannot import source
# files, and every guard proves its own refusal before invoking the public CLI.
LAUNCHER = r'''
import json, os, runpy, sys
from pathlib import Path
worker, report, denied_json, arguments = sys.argv[1:]
denied = [Path(path).resolve() for path in json.loads(denied_json)]
attempts = []
def guard(event, args):
    if event not in ("open", "os.listdir", "os.scandir") or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    path = Path(os.fsdecode(args[0])).resolve()
    if any(path == root or root in path.parents for root in denied):
        attempts.append(str(path))
        raise PermissionError("Benchmark access guard refused an original or source path")
sys.addaudithook(guard)
probes = 0
for root in denied:
    try:
        open(root / "benchmark-guard-probe", "rb")
    except PermissionError:
        probes += 1
if probes != len(denied):
    raise AssertionError("Access guard did not reject every self-probe")
attempts.clear()
sys.path.insert(0, str(Path(worker).parent))
sys.argv = [worker, *json.loads(arguments)]
try:
    runpy.run_path(worker, run_name="__main__")
finally:
    imports = sorted({str(Path(module.__file__).resolve().relative_to(Path(worker).parent))
                      for module in list(sys.modules.values())
                      if getattr(module, "__file__", None) and Path(worker).parent in Path(module.__file__).resolve().parents})
    Path(report).write_text(json.dumps(dict(selfProbesRejected=probes, unexpectedReads=attempts,
                                         workerImports=imports), indent=2) + "\n")
'''


class Workflow:
    def __init__(self, output, pipeline):
        self.output, self.pipeline = output.resolve(), pipeline.resolve()
        self.output.mkdir(parents=True, exist_ok=False)
        (self.output / "logs").mkdir()
        (self.output / "receipts").mkdir()
        self.cwd = self.output / "isolated working directory"
        self.cwd.mkdir()
        self.environment = dict(os.environ, OPENBLAS_NUM_THREADS="1", PYTHONHASHSEED="0",
                                PYTHONDONTWRITEBYTECODE="1", MPLBACKEND="Agg")
        self.environment.pop("PYTHONPATH", None)
        self.worker = self.pipeline / "beamng.cad/FramePipeline/vehicle_capture.py"
        self.denied = []
        self.refusals = {}
        self.completed_builds = []

    def command(self, label, arguments, *, expected=None, worker=None, denied=None):
        audit = self.output / "receipts" / (label + "-access.json")
        forbidden = self.denied if denied is None else denied
        command = [sys.executable, "-B", "-c", LAUNCHER, str(worker or self.worker), str(audit),
                   json.dumps([str(path) for path in forbidden]), json.dumps([str(arg) for arg in arguments])]
        completed = subprocess.run(command, cwd=self.cwd, env=self.environment, text=True,
                                   capture_output=True, timeout=300)
        log = self.output / "logs" / (label + ".log")
        log.write_text(completed.stdout + completed.stderr, encoding="utf-8")
        try:
            result = json.loads(completed.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError) as error:
            raise AssertionError(f"{label} returned no CLI receipt; see {log}") from error
        access = benchmark.read(audit)
        require(access["selfProbesRejected"] == len(forbidden) and not access["unexpectedReads"],
                f"{label} read an unavailable input or failed its access guard")
        if expected is None:
            require(completed.returncode == 0, f"{label} failed: {result}; see {log}")
        else:
            require(completed.returncode != 0 and result.get("code") == expected,
                    f"{label} did not reject the requested defect with {expected}: {result}")
            self.refusals[label] = result["code"]
        benchmark.write(self.output / "receipts" / (label + ".json"), result)
        return result

    def build(self, label, manifest, snapshot, ratio=None, *, worker=None, denied=None):
        target = self.output / label
        arguments = ["build", manifest, "--snapshot", snapshot, "--output", target]
        if ratio is not None:
            arguments += ["--device", "rearReduction", "--ratio", ratio]
        result = self.command(label, arguments, worker=worker, denied=denied)
        require(result == benchmark.read(target / "capture-build.json"), "CLI and saved build receipts differ")
        summary = benchmark.packaged_summary(target)
        frame = benchmark.read(target / "manifest.json")["frame_calibration"]
        require(result["snapshot"] == snapshot and summary["recording_status"] == "not_run"
                and summary["qualification_status"] == "diagnostic"
                and frame["qualification_status"] == "diagnostic" and frame["local_mount_reference_qualified"] is False,
                "Build identity or qualification changed")
        if ratio is not None:
            require(result["requestedRatio"] == ratio == result["effectiveRatio"], "Variant ratio differs")
        self.completed_builds.append(label)
        return result, summary

    def stage_runtime(self):
        sys.path.insert(0, str(self.pipeline / "tools"))
        checker = runpy.run_path(str(self.pipeline / "tools/check-project-map.py"))["check_project"]
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=self.pipeline).decode().split("\0")
        _, registered, errors = checker(self.pipeline, filter(None, paths))
        require(not errors, "Runtime registration failed: " + "; ".join(errors))
        stage, hashes = self.output / "staged runtime", {}
        for relative in sorted(registered):
            prefix = "FramePipeline/calibration/"
            source = (self.pipeline / "dependencies/cad-calibration" / relative.removeprefix(prefix)
                      if relative.startswith(prefix) else self.pipeline / "beamng.cad" / relative)
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            hashes[relative] = benchmark.digest(source)
            require(benchmark.digest(target) == hashes[relative], "Staged bytes differ: " + relative)
        _, _, errors = checker(self.pipeline, filter(None, paths), stage)
        require(not errors, "Staged inventory differs: " + "; ".join(errors))
        benchmark.write(self.output / "receipts/staged-files.json", hashes)
        return stage / "FramePipeline/vehicle_capture.py", len(hashes)

    def reject_build(self, label, manifest, snapshot, code, extra=()):
        target = self.output / label
        self.command(label, ["build", manifest, "--snapshot", snapshot, "--output", target, *extra], expected=code)
        require(not target.exists(), "Refused build published an output: " + label)


def run(output, pipeline):
    work = Workflow(output, pipeline)
    golden_path = benchmark.FIXTURE / "golden.json"
    golden, reference = benchmark.read(golden_path), benchmark.read(REFERENCE)
    require(benchmark.digest(golden_path) == reference["historical_golden_sha256"], "Historical receipt changed")
    require(reference["capture_snapshot"] == golden["snapshot"]
            and reference["historical_physics_sha256"] == golden["build"]["physics_sha256"]
            and reference["payload_sha256"] == golden["build"]["payload_sha256"]
            and reference["unchanged_package_entries"] == len(golden["build"]["files"]),
            "Current reference does not identify the original fixture and baseline")
    require(benchmark.digest(benchmark.FIXTURE / "capture.zip") == golden["capture_archive_sha256"], "Capture archive changed")
    observed = fingerprint(numerical_environment())
    benchmark.write(work.output / "receipts/producer.json", observed)
    catalog = benchmark.read(REFERENCE.with_name("producer-references.json"))
    producer = select_producer(catalog, observed)
    expected, selected_reference = exact_reference(golden, reference, producer)
    operations = work.command("describe", ["describe"])
    ids = {operation["id"] for operation in operations["operations"]}
    require({"capture.inspect", "capture.validate", "capture.relocate", "capture.derive", "variant.build"} <= ids,
            "The selected runtime lacks a required portable operation")

    os.environ["BEAMNG_CAD_BENCHMARK_PIPELINE_ROOT"] = str(work.pipeline)
    with (work.output / "logs/unit-tests.log").open("w") as log:
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test_vehicle_benchmark.py")
        tests = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    require(tests.testsRun > 0 and tests.wasSuccessful() and not tests.skipped,
            "Benchmark unit checks failed or skipped; see logs/unit-tests.log")

    baseline = work.output / "baseline"
    with (work.output / "logs/baseline.log").open("w") as log:
        completed = subprocess.run([sys.executable, "-B", str(Path(benchmark.__file__).resolve()),
            "--pipeline-root", str(work.pipeline), "run", str(benchmark.FIXTURE / "capture.zip"), str(baseline)],
            cwd=work.cwd, env=work.environment, stdout=log, stderr=subprocess.STDOUT, timeout=600)
    require(completed.returncode == 0, "Complete benchmark failed; see logs/baseline.log")
    baseline_result = benchmark.read(baseline / "result.json")
    snapshot = golden["snapshot"]
    require(baseline_result["snapshot"] == snapshot, "Built a different capture")
    for name in ("first", "second"):
        check_baseline(baseline / name, expected, selected_reference)

    original = baseline / "relocated input with spaces/capture"
    manifest = original / "capture.json"
    inspect = work.command("inspect", ["inspect", manifest, "--snapshot", snapshot])
    require(inspect["fullVehicle"] and inspect["components"] == 33 and inspect["artifacts"] == 149,
            "Inspection did not cover the complete Roadster capture")
    selected = work.command("inspect-engine", ["inspect", manifest, "--snapshot", snapshot, "--component", "engine"])
    require(selected["component"]["Id"] == "engine" and len(selected["bodies"]) == 1,
            "Component inspection returned the wrong owner")
    validate = work.command("validate", ["validate", manifest, "--snapshot", snapshot])
    require(validate["frameCompatible"] and validate["geometryInputs"] == 33
            and all(validate[key] is False for key in ("generationExecuted", "nativeCaptureExecuted", "runtimeExecuted")),
            "Preflight did not preserve its engineering and execution scope")
    moved = work.output / "moved capture with spaces"
    relocated = work.command("relocate", ["relocate", manifest, "--snapshot", snapshot, "--output", moved])
    require(relocated["snapshot"] == snapshot, "Relocation changed capture identity")
    shutil.rmtree(original)
    shutil.rmtree(baseline / "capture input")
    work.denied = [original, baseline / "capture input", baseline / "original input stage"]
    require(all(not path.exists() for path in work.denied), "An original input remains available")
    manifest = moved / "capture.json"
    work.command("relocated-validate", ["validate", manifest, "--snapshot", snapshot])

    staged_worker, staged_count = work.stage_runtime()
    staged_denied = [*work.denied, work.pipeline]
    work.build("staged-baseline", manifest, snapshot, worker=staged_worker, denied=staged_denied)
    check_baseline(work.output / "staged-baseline", expected, selected_reference)

    variants = {}
    for ratio in (7., 8., 9.):
        receipt, summary = work.build(f"variant-{ratio:g}", manifest, snapshot, ratio)
        require(compiled_ratio(work.output / f"variant-{ratio:g}") == ratio, "Compiled reduction differs")
        variants[str(int(ratio))] = dict(receipt=receipt, summary=summary)
    require(len({value["receipt"]["revision"] for value in variants.values()}) == 3, "Distinct variants share a revision")
    repeated, repeated_summary = work.build("staged-variant-8", manifest, snapshot, 8., worker=staged_worker, denied=staged_denied)
    require(repeated["revision"] == variants["8"]["receipt"]["revision"]
            and repeated_summary == variants["8"]["summary"], "Repeated staged variant changed physics or archive bytes")

    edits = work.output / "edits.json"
    request = dict(format="beamng.cad.capture-edits", version=1, parentSnapshot=snapshot,
        projectId=inspect["projectId"], configuration=inspect["configuration"],
        changes=[dict(parameter="finalDriveRatio", deviceId="rearReduction", value=7.)])
    benchmark.write(edits, request)
    children = []
    for label in ("derived-a", "derived-b"):
        children.append(work.command(label, ["derive", manifest, "--snapshot", snapshot, "--edits", edits,
                        "--edits-sha256", benchmark.digest(edits), "--output", work.output / label]))
    require(children[0]["snapshot"] == children[1]["snapshot"] != snapshot, "Derivation was not deterministic")
    child = work.output / "derived-a/capture.json"
    work.command("derived-validate", ["validate", child, "--snapshot", children[0]["snapshot"]])
    derived, _ = work.build("derived-build", child, children[0]["snapshot"])
    require(compiled_ratio(work.output / "derived-build") == 7., "Derived reduction was not compiled")
    require(derived["development"]["parentSnapshot"] == snapshot
            and derived["development"]["editsSha256"] == benchmark.digest(edits), "Derived lineage differs")

    work.reject_build("wrong-pin", manifest, "0" * 64, "snapshot_mismatch")
    work.reject_build("invalid-ratio", manifest, snapshot, "invalid_ratio", ["--device", "rearReduction", "--ratio", "0"])
    for label, relative, mutate, code in (
        ("foreign-project", "project.json", lambda value: value["Identity"].update(id="e" * 32), "project_mismatch"),
        ("foreign-owner", "geometry/1/geometry.json", lambda value: value["Assignment"].update(Id="foreign"), "geometry_owner_mismatch"),
        ("undeclared-edit", "definition.json", lambda value: value["parameters"].update(rear_reduction=9.), "unrecorded_edit"),
    ):
        bad = work.output / "refusal inputs" / label
        shutil.copytree(child.parent if label == "undeclared-edit" else moved, bad)
        value = benchmark.read(bad / relative)
        mutate(value)
        benchmark.write(bad / relative, value)
        inventory = benchmark.read(bad / "capture.json")
        next(entry for entry in inventory["files"] if entry["path"] == relative)["sha256"] = benchmark.digest(bad / relative)
        benchmark.write(bad / "capture.json", inventory)
        work.reject_build(label, bad / "capture.json", benchmark.digest(bad / "capture.json"), code)
    bad_edits = work.output / "foreign-edits.json"
    benchmark.write(bad_edits, request | dict(configuration="ForeignConfiguration"))
    rejected_child = work.output / "foreign-derived"
    work.command("foreign-edits", ["derive", manifest, "--snapshot", snapshot, "--edits", bad_edits,
                 "--output", rejected_child], expected="edit_context_mismatch")
    require(not rejected_child.exists(), "Refused edits published a capture")
    work.command("final-input-check", ["inspect", manifest, "--snapshot", snapshot])
    require(benchmark.digest(benchmark.FIXTURE / "capture.zip") == golden["capture_archive_sha256"], "Original fixture changed")
    completed_builds = ["baseline/first", "baseline/second", *work.completed_builds]
    require(len(completed_builds) == 8, "The complete production build schedule did not execute")

    result = dict(format="beamng.cad.benchmark-workflow", version=1, passed=True,
        pipeline_revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work.pipeline, text=True).strip(),
        snapshot=snapshot, tests=dict(executed=tests.testsRun, skipped=len(tests.skipped)),
        required_checks=["analytic-and-refusal-tests", "production-baseline", "guarded-relocation", "inspection",
            "preflight", "registered-sidecars", "staged-baseline", "three-variants", "repeated-staged-variant",
            "deterministic-derivation", "derived-generation", "invalid-and-foreign-refusals"],
        complete_builds=len(completed_builds), build_outputs=completed_builds,
        producer=producer["id"], matched_producer_package_entries=len(expected["build"]["files"]),
        matched_historical_package_entries=sum(expected["build"]["files"][k] == v
                                               for k, v in golden["build"]["files"].items()),
        restored_mass_physics_sha256=expected["build"]["physics_sha256"],
        historical_physics_sha256=golden["build"]["physics_sha256"], current_physics_sha256=selected_reference["physics_sha256"],
        physical_snapshot_difference=reference["physical_snapshot_difference"], staged_files=staged_count,
        source_relocated_staged_physics_and_payload_equal=True, original_input_directories_removed=True,
        variants={ratio: value["receipt"] for ratio, value in variants.items()},
        derived_snapshot=children[0]["snapshot"], refusals=work.refusals,
        qualification="diagnostic", local_mount_reference_qualified=False, native_execution=False,
        scope="Offline Python source and registered sidecar parity; compiled add-in, simulator and physical checks not run")
    benchmark.write(work.output / "result.json", result)
    return result


def compiled_ratio(directory):
    receipt = benchmark.read(directory / "static_frame_build.json")
    with zipfile.ZipFile(directory / receipt["zip_file"]) as archive:
        model = benchmark.IDENTITY["namespace"]
        part = json.loads(archive.read(f"vehicles/{model}/{model}.jbeam"))[model]
    return next(row[4]["gearRatio"] for row in part["powertrain"][1:] if row[1] == "rearReduction")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fresh output directory for packages, logs and receipts")
    parser.add_argument("--pipeline-root", type=Path, default=ROOT)
    args = parser.parse_args()
    result = run(args.output, args.pipeline_root)
    print(json.dumps(dict(passed=result["passed"], complete_builds=result["complete_builds"],
                          tests=result["tests"], result=str(args.output / "result.json"))))


if __name__ == "__main__":
    if os.environ.get("OPENBLAS_NUM_THREADS") != "1" or os.environ.get("PYTHONHASHSEED") != "0":
        environment = dict(os.environ, OPENBLAS_NUM_THREADS="1", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        raise SystemExit(subprocess.call([sys.executable, "-B", *sys.argv], env=environment))
    main()
