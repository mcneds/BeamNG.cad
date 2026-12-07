"""Production headless generation from complete, relocated synthetic captures."""
import contextlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "beamng.cad/FramePipeline"))

from capture_manifest import digest, publish, verify
from vehicle_capture import publish_vehicle
from portable_vehicle_fixture import CONFIGURATION, LIMITATION, MODEL, make_vehicle_inputs


def windows_origin(manifest):
    """Model a saved capture whose original Windows workstation is unavailable."""
    data = json.loads(manifest.read_bytes())
    bundle = manifest.parent
    project_path = bundle / "project.json"
    project = json.loads(project_path.read_bytes())
    workstation = PureWindowsPath("H:/Unavailable Workstation")
    project["SourceDocument"] = str(workstation / "source/fixture.SLDASM")
    bindings = data["vehicleBindings"]
    geometry_bindings = {}
    for component in project["Components"]:
        previous = component["GeometryDirectory"]
        component["GeometryDirectory"] = str(workstation / "geometry" / component["Id"])
        group = bindings["geometry"][previous]
        geometry_bindings[component["GeometryDirectory"]] = group
        path = bundle / group / "geometry.json"
        index = json.loads(path.read_bytes())
        index["SourceDocument"] = project["SourceDocument"]
        path.write_text(json.dumps(index), encoding="utf-8")
    bindings["geometry"] = geometry_bindings
    project["FrameBuildReceipt"] = str(workstation / "frame/static_frame_build.json")
    project["TemplateDefinitionPath"] = str(workstation / "definition.json")
    project_path.write_text(json.dumps(project), encoding="utf-8")
    receipt_path = bundle / "frame/receipt.json"
    receipt = json.loads(receipt_path.read_bytes())
    receipt["calibration"]["generation"] = str(workstation / "calibration-generation")
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    # The fixture has two external inputs: physical frame CAD and its material
    # snapshot. Preserve their bytes and bind their Windows source identities.
    bindings["external"] = {
        str(workstation / "calibration-generation/source" / Path(source).name): relative
        for source, relative in bindings["external"].items()
    }
    for entry in data["files"]:
        entry["sha256"] = digest(bundle / entry["path"])
    manifest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return verify(manifest)["snapshot"]


class PortableGenerationTests(unittest.TestCase):
    def test_windows_capture_relocates_and_reproduces_three_production_variants(self):
        with tempfile.TemporaryDirectory(prefix="portable vehicle ") as directory:
            root = Path(directory)
            original = root / "original workstation inputs"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                project = make_vehicle_inputs(original)
                publish_vehicle(project, CONFIGURATION, original / "capture")
            capture = original / "capture/capture.json"
            snapshot = windows_origin(capture)
            self.assertFalse(Path("H:/Unavailable Workstation/source/fixture.SLDASM").exists())
            control = self.build(capture, snapshot, root / "control", 8.)

            moved = root / "relocated inputs"
            self.assertEqual(publish(capture, moved, snapshot)["snapshot"], snapshot)
            shutil.rmtree(original)
            self.assertFalse(original.exists())
            moved_capture = moved / "capture.json"
            self.assertEqual(verify(moved_capture, snapshot)["snapshot"], snapshot)

            guard = root / "relocation audit"
            guard.mkdir()
            (guard / "roots.json").write_text(json.dumps([str(original)]), encoding="utf-8")
            (guard / "sitecustomize.py").write_text("from relocation_guard import install\ninstall()\n", encoding="utf-8")
            relocated = self.build(moved_capture, snapshot, root / "relocated-ratio-8", 8., guard)
            self.assertEqual(control["physicsSha256"], relocated["physicsSha256"])
            self.assertEqual(control["revision"], relocated["revision"])
            before = json.loads((root / "control/manifest.json").read_bytes())
            after = json.loads((root / "relocated-ratio-8/manifest.json").read_bytes())
            self.assertEqual(before["files"], after["files"])
            self.assertEqual(len(after["component_roles"]), 31)
            self.assertGreater(len(after["nodes"]), 100)
            self.assertIn(LIMITATION, after["frame_calibration"]["limitations"])
            self.assertFalse(after["frame_calibration"]["local_mount_reference_qualified"])

            variants = [relocated]
            for ratio in (7., 9.):
                variants.append(self.build(moved_capture, snapshot, root / f"relocated-ratio-{ratio:g}", ratio, guard))
            self.assertEqual(len({result["revision"] for result in variants}), 3)
            self.assertEqual({result["snapshot"] for result in variants}, {snapshot})
            self.assertEqual({result["effectiveRatio"] for result in variants}, {7., 8., 9.})
            from capture_variant import derive_capture
            edits = root / "edits.json"
            edits.write_text(json.dumps(dict(format="beamng.cad.capture-edits", version=1,
                parentSnapshot=snapshot, projectId="d" * 32, configuration=CONFIGURATION,
                changes=[dict(parameter="finalDriveRatio", deviceId="rearReduction", value=7.)])), encoding="utf-8")
            derived_a = derive_capture(moved_capture, snapshot, edits, root / "derived-a")
            derived_b = derive_capture(moved_capture, snapshot, edits, root / "derived-b")
            self.assertEqual(derived_a["snapshot"], derived_b["snapshot"])
            self.assertNotEqual(derived_a["snapshot"], snapshot)
            derived = self.build(root / "derived-a/capture.json", derived_a["snapshot"],
                                 root / "derived-ratio-7", 7., guard, override=False)
            self.assertEqual(derived["snapshot"], derived_a["snapshot"])
            # Derivation creates engineering inputs. Runtime observation markers
            # are attached only by the explicit variant build operation.
            part = self.part(root / "derived-ratio-7")
            self.assertFalse(any(row[0] == "cadApiRevision" for row in part.get("controller", [])[1:]))
            self.assertEqual(verify(moved_capture, snapshot)["snapshot"], snapshot)
            events = [json.loads(row) for path in guard.glob("*.jsonl") for row in path.read_text().splitlines()]
            self.assertGreaterEqual(sum(event == "started" for event, _ in events), 4)
            self.assertEqual([value for event, value in events if event == "denied"], [])

    def build(self, manifest, snapshot, output, ratio, guard=None, *, override=True):
        environment = dict(os.environ, OPENBLAS_NUM_THREADS="1", PYTHONHASHSEED="0")
        if guard is not None:
            environment["BEAMNG_CAPTURE_AUDIT"] = str(guard)
            environment["PYTHONPATH"] = os.pathsep.join([str(guard), str(ROOT / "tools/api_campaign")])
        command = [sys.executable, "-B", str(ROOT / "beamng.cad/FramePipeline/vehicle_capture.py"),
                   "build", str(manifest), "--snapshot", snapshot, "--output", str(output)]
        if override:
            command.extend(["--device", "rearReduction", "--ratio", str(ratio)])
        result = subprocess.run(command,
                                cwd=ROOT, env=environment, text=True, capture_output=True, timeout=180)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-6000:])
        receipt = json.loads((output / "capture-build.json").read_bytes())
        build = json.loads((output / "static_frame_build.json").read_bytes())
        self.assertEqual(build["recording_status"], "not_run")
        self.assertEqual(build["qualification_status"], "diagnostic")
        if override:
            self.assertEqual(receipt["effectiveRatio"], ratio)
        part = self.part(output)
        reduction = next(row for row in part["powertrain"][1:] if row[1] == "rearReduction")
        self.assertEqual(reduction[4]["gearRatio"], ratio)
        return receipt

    def part(self, output):
        build = json.loads((output / "static_frame_build.json").read_bytes())
        with zipfile.ZipFile(output / build["zip_file"]) as archive:
            return json.loads(archive.read(f"vehicles/{MODEL}/{MODEL}.jbeam"))[MODEL]


if __name__ == "__main__":
    unittest.main()
