"""Prepare an appearance-only edit of a completed physical fixture and compare the two native clients."""
import argparse
import copy
import hashlib
import json
import math
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
import zipfile


TARGET = "6267b7cfea8d45a4b628e3fb1365b9f0"


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_bytes((json.dumps(data, indent=2) + "\n").encode())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hood(project):
    return next(group for group in project["Components"] if group["Id"] == TARGET)


def prepare(aligned, output):
    visual = read(aligned)
    baseline = Path(visual["LastBuildReceipt"]).resolve()
    project = read(baseline.parent / "project.snapshot.json")
    if project["Identity"] != read(baseline)["identity"] or Path(project["SourceDocument"]) != Path(visual["SourceDocument"]):
        raise ValueError("The archived physical snapshot and visual fixture must share the source assembly")
    saved, target = hood(visual), hood(project)
    if saved.get("AppearancePackageState") != "pending" or not saved["AppearanceSelections"] or not saved["AppearanceTransform"]:
        raise ValueError("The visual fixture must contain a saved, aligned replacement")
    for field in ("AppearanceSelections", "AppearanceSourceDocument", "AppearanceConfiguration", "AppearanceTransform", "AppearancePackageState"):
        target[field] = saved[field]
    target["AppearanceDirectory"] = None
    project["LastBuildReceipt"] = str(baseline)
    write(output, project)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def project_content(project):
    normalized = copy.deepcopy(project)
    del normalized["LastBuildReceipt"]
    # The .NET project writer omits null error fields on unaffected groups.
    for component in normalized["Components"]:
        if component.get("AppearancePackageError") is None:
            component.pop("AppearancePackageError", None)
    target = hood(normalized)
    for field in ("AppearanceDirectory", "AppearancePackageState", "AppearancePackageError"):
        target.pop(field, None)
    return normalized


def mesh_check(archive, manifest, component):
    """Lift the rigid prop's COLLADA vertices back to assembly space using its packaged reference node."""
    prefix = "vehicles/" + manifest["model"] + "/"
    name, = manifest["component_meshes"][TARGET]
    parts = json.loads(archive.read(prefix + manifest["main_jbeam"]))
    part, = (p for p in parts.values() if any(isinstance(row, list) and name in row for row in p.get("props", [])))
    prop, = (row for row in part["props"] if name in row)
    require(prop[0] == "constant" and prop[2:5] == manifest["rigid_render"][TARGET]["nodes"], "Unexpected prop binding")
    origin, = (row[1:4] for row in part["nodes"] if isinstance(row, list) and row[0] == prop[2])
    entry = prefix + "appearance_" + TARGET + ".dae"
    dae = archive.read(entry)
    root = ET.fromstring(dae)
    positions, = (s for s in root.findall(".//{*}mesh/{*}source") if s.get("id") == name + "-positions")
    actual = list(map(float, positions.find("{*}float_array").text.split()))
    captured = Path(component["AppearanceDirectory"])
    metadata = read(captured / "geometry.json")
    mesh, = metadata["Meshes"]
    source = manifest["appearance_inputs"][TARGET]
    stl = captured / mesh["File"]
    require(stl.resolve().parent == captured.resolve(), "Unexpected STL path")
    require(source["files"][stl.name] == digest(stl) and source["files"]["geometry.json"] == digest(captured / "geometry.json"), "Captured geometry hash mismatch")
    transform = component["AppearanceTransform"]
    require(sum(source["alignment"], []) == transform, "Incorrect alignment in manifest")
    raw = stl.read_bytes()
    count, = struct.unpack_from("<I", raw, 80)
    require(count > 0 and len(actual) == count * 9 and len(raw) == 84 + 50 * count, "Triangle count mismatch")
    expected = []
    for facet in struct.iter_unpack("<12fH", raw[84:]):
        for start in (3, 6, 9):
            x, y, z = facet[start:start + 3]
            for axis in range(3):
                a, b, c, offset = transform[4 * axis:4 * axis + 4]
                expected.append(a*x - b*z + c*y + offset - origin[axis])
    require(all(math.isfinite(v) for v in actual + expected), "Nonfinite mesh coordinate")
    error = max(abs(a - b) for a, b in zip(actual, expected))
    require(error <= 1e-8, f"Rendered mesh differs by {error} metres")
    return {"body": mesh["Id"], "vertices": count * 3, "maxErrorMetres": error,
            "referenceNode": prop[2], "daeSha256": hashlib.sha256(dae).hexdigest()}


def members(archive):
    names = archive.namelist()
    require(len(names) == len(set(names)), "Duplicate archive member")
    return {n: hashlib.sha256(archive.read(n)).hexdigest() for n in names}


def compare(run, output):
    seed = run / "native-project.json"
    initial = read(seed)
    baseline = Path(initial["LastBuildReceipt"])
    parent = read(baseline)
    parent_zip = baseline.parent / parent["zip_file"]
    parent_manifest = baseline.parent / "manifest.json"
    require(digest(parent_zip) == parent["zip_sha256"] and digest(parent_manifest) == parent["component_manifest_sha256"], "Baseline proof mismatch")
    require(parent["physics_sha256"] == read(parent_manifest)["physics_sha256"], "Baseline physical seal mismatch")
    with zipfile.ZipFile(parent_zip) as archive:
        original = members(archive)
        main = f"vehicles/{parent['identity']['namespace']}/{read(parent_manifest)['main_jbeam']}"
        original_jbeam = json.loads(archive.read(main))
    shared = None
    clients = {}
    for client in ("api", "button", "build-button", "recovery"):
        path = run / (client + "-project.json")
        project = read(path)
        receipt_path = run / (client + "-package-receipt.json")
        receipt = read(receipt_path)
        build = Path(receipt["BuildReceipt"])
        require(build.resolve().is_relative_to((run / "exports").resolve()) and Path(project["LastBuildReceipt"]) == build, "Incorrect selected package")
        require(project_content(project) == project_content(initial), "Unrelated project or physical assignment changed")
        target = hood(project)
        require(target["AppearancePackageState"] == "current" and not target.get("AppearancePackageError"), "Project did not select completed appearance")
        record = read(build)
        manifest_path = build.parent / "manifest.json"
        manifest = read(manifest_path)
        zip_path = build.parent / record["zip_file"]
        expected = {"Version": 1, "Operation": "component.packageAppearances", "ProjectId": initial["Identity"]["id"],
                    "Document": initial["SourceDocument"], "Configuration": "Default", "ComponentIds": [TARGET],
                    "SavedProjectSha256": digest(path), "BaselineReceiptSha256": digest(baseline),
                    "BaselineArchiveSha256": digest(parent_zip), "ManifestSha256": digest(manifest_path),
                    "BuildReceiptSha256": digest(build), "ArchiveSha256": digest(zip_path), "PhysicsSha256": parent["physics_sha256"]}
        expected["InputProjectSha256"] = read(run / "package-appearance-guards.json")["recoveryPin"] if client == "recovery" else digest(seed)
        require(all(receipt[k] == v for k, v in expected.items()), "Receipt mismatch for " + client)
        require(record["identity"] == parent["identity"] and manifest["physics_sha256"] == record["physics_sha256"] == parent["physics_sha256"]
                and record["zip_sha256"] == receipt["ArchiveSha256"] and record["component_manifest_sha256"] == receipt["ManifestSha256"], "Build seal mismatch")
        require(digest(build.parent / "provenance/baseline-receipt.json") == digest(baseline)
                and digest(build.parent / "provenance/baseline-manifest.json") == digest(parent_manifest), "Incorrect packaged parent")
        with zipfile.ZipFile(zip_path) as archive:
            hashes = members(archive)
            mesh = mesh_check(archive, manifest, target)
            current = json.loads(archive.read(main))
            old = copy.deepcopy(original_jbeam)
            require(old.keys() == current.keys(), "Part identity changed")
            for key in old:
                old[key].pop("props", None)
                current[key].pop("props", None)
            require(old == current, "JBeam outside prop rows changed")
        prefix = main.rsplit("/", 1)[0] + "/"
        changed = {n for n in original.keys() | hashes.keys() if hashes.get(n) != original.get(n)}
        require(changed == {main, prefix + "main.materials.json", prefix + "appearance_" + TARGET + ".dae"}, "Unexpected package member changed")
        require(shared is None or shared == hashes, "Package contents differ between clients")
        shared = hashes
        clients[client] = {"receiptSha256": digest(receipt_path), "archiveSha256": receipt["ArchiveSha256"],
                           "payloadSha256": hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
                           "physicsSha256": receipt["PhysicsSha256"], "projectSha256": digest(path), "mesh": mesh}
    guards = read(run / "package-appearance-guards.json")
    require(set(guards["blockers"]) == {"cancelled", "stale_project", "stale_baseline", "baseline_mismatch", "invalid_transform"}
            and guards["rootsAfter"] == guards["rootsBefore"], "Failure or disposal proof missing")
    require(not list((run / "exports").rglob("project-job-*.json")), "Temporary project job leaked")
    host = (run / "capture-host.log").read_text(encoding="utf-8-sig").splitlines()[0]
    pid, dll = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", host).groups()
    write(output, {"version": 1, "operation": "component.packageAppearances", "runtime": guards["runtime"],
                   "nativeRun": run.name, "hostProcess": int(pid), "addInSha256": digest(Path(dll)),
                   "inputSha256": digest(seed), "baselineReceiptSha256": digest(baseline), "baselinePhysicsSha256": parent["physics_sha256"],
                   "baselineArchiveSha256": digest(parent_zip), "components": len(initial["Components"]),
                   "members": len(shared), "guards": guards, "clients": clients})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "compare"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    (prepare if args.command == "prepare" else compare)(args.source, args.output)
