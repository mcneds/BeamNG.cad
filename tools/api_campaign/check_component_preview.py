"""Verify the SolidWorks button and API previews, then replay each retained worker input."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def files(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*") if p.is_file()}


def component(project, target):
    match, = (c for c in project["Components"] if c["Id"] == target)
    return match


def inspect(project_path, pin_path, target, archive, worker, destination):
    pinned, saved = read(pin_path), read(project_path)
    owner = component(saved, target)
    original = component(pinned, target)
    geom = Path(owner["GeometryDirectory"])
    root = geom.parent
    receipt = read(root / "receipt.json")
    snapshot = root / "preview-input.json"
    output = root / "preview"
    inputs = files(root)
    for name in list(inputs):
        if name == "receipt.json" or name.startswith("preview/"):
            del inputs[name]
    require(digest(Path(str(project_path) + ".bak")) == digest(pin_path) == receipt["InputProjectSha256"]
            and receipt["ProjectId"] == pinned["Identity"]["id"]
            and receipt["ComponentId"] == target and receipt["Document"] == pinned["SourceDocument"]
            and receipt["Configuration"] == original["Configuration"] and Path(receipt["GeometryDirectory"]) == geom
            and Path(receipt["ReceiptPath"]) == root / "receipt.json" and Path(receipt["WorkerInput"]) == snapshot
            and Path(receipt["OutputDirectory"]) == output and receipt["WorkerInputSha256"] == digest(snapshot)
            and receipt["GeometrySha256"] == digest(geom / "geometry.json")
            and inputs == receipt["InputHashes"] and files(output) == receipt["OutputHashes"], "Receipt integrity")
    request = read(snapshot)
    selected = component(request, target)
    require(selected == owner and all(selected.get(k) == original.get(k) for k in (
        "Method", "Template", "Thickness", "MassPolicy", "CustomMassKg", "Hull", "Spacing", "Representation",
        "VisualParentId", "SurfaceMassMode", "BodyIds")), "Pinned generation settings or ownership changed")
    index = read(geom / "geometry.json")
    bodies = sorted(m["Id"] for m in index["Meshes"])
    require(bodies == sorted(original["BodyIds"]) == sorted(receipt["BodyIds"])
            and index["SourceDocument"] == receipt["Document"] and index["Configuration"] == receipt["Configuration"]
            and index["Assignment"]["Id"] == target and index["Units"] == "metres", "Geometry assignment")
    bindings = read(root / "texture-bindings.json")
    require(set(bindings) == {g["Appearance"]["TextureFile"] for m in index["Meshes"]
            for g in m.get("AppearanceGroups", []) if g["Appearance"].get("TextureFile")}
            and all(name in inputs and (root / name).resolve().parent == root / "textures" for name in bindings.values()),
            "Captured texture bindings")
    positions = {a["Id"]: a["Position"] for a in archive["Anchors"]}
    require(all(a["Position"] == [99, 99, 99] for a in pinned["Anchors"])
            and request["Anchors"] == saved["Anchors"]
            and {a["Id"] for a in request["Anchors"]} == {a["Id"] for a in pinned["Anchors"]}
            and all(a["Position"] == positions[a["Id"]] and a["Status"] == "resolved" for a in request["Anchors"])
            and sorted(receipt["ResolvedAnchorIds"]) == sorted(a["Id"] for a in request["Anchors"] if a["ComponentId"] == target),
            "Native mount resolution")
    staged_parent = {}
    for c in pinned["Components"]:
        if c["Id"] == target:
            continue
        require(component(saved, c["Id"])["GeometryDirectory"] == c["GeometryDirectory"], "Other component changed")
        if selected["Representation"] == "visual_only" and c["Id"] == selected["VisualParentId"]:
            folder = Path(component(request, c["Id"])["GeometryDirectory"])
            require(folder == root / "visual-parent", "Parent capture escapes preview")
            staged_parent = files(folder)
            require(all(digest(Path(c["GeometryDirectory"]) / name) == fingerprint
                        for name, fingerprint in staged_parent.items()), "Parent capture changed")
    build = Path(saved["LastBuildReceipt"])
    prior = read(build)
    require(str(build) == pinned["LastBuildReceipt"] and digest(build.parent / prior["zip_file"]) == prior["zip_sha256"],
            "Historical package changed")
    subprocess.run([sys.executable, "-B", str(worker), "preview", "--project", str(snapshot), "--component", target,
                    "--output", str(destination), "--texture-bindings", str(root / "texture-bindings.json")], check=True)
    replayed = files(destination)
    require(replayed == receipt["OutputHashes"], "Saved preview differs from exact-input replay")
    report = read(output / "report.json")
    jbeam = read(output / "component.jbeam")
    require(set(jbeam) == {target} and jbeam[target]["slotType"] == target, "Wrong preview part")
    with (output / "preview.off").open(encoding="ascii") as stream:
        require(stream.readline().strip() == "OFF", "Missing preview mesh")
        vertices, faces, _ = map(int, stream.readline().split())
    return dict(operation=receipt["Operation"], version=receipt["Version"], projectPin=digest(pin_path),
                workerInputSha256=digest(snapshot), receiptSha256=digest(root / "receipt.json"),
                component=target, bodies=bodies, configuration=receipt["Configuration"],
                surfaceAreaM2={m["Id"]: m["SurfaceAreaM2"] for m in index["Meshes"] if "SurfaceAreaM2" in m},
                mountCount=len(receipt["ResolvedAnchorIds"]), parent=report.get("visual_parent"), parentFiles=staged_parent,
                textures=sorted(inputs[name] for name in bindings.values()), outputs=receipt["OutputHashes"], replay=replayed,
                counts={k: report[k] for k in ("nodes", "beams", "collision_triangles")}, off=[vertices, faces],
                actualMassKg=report["mass"]["actual_mass_kg"], massFitAccepted=report["mass"]["accepted"],
                qualification=report["qualification"], buildReceiptSha256=digest(build), buildZipSha256=prior["zip_sha256"])


def verify(run, archive, worker, destination):
    pin = run / "input.json"
    target = (run / "preview-component.txt").read_text().strip()
    require(digest(run / "native-project.json") == digest(pin), "Failed attempt changed input")
    successful = [p for p in (run / "exports").iterdir() if p.name != "scratch"]
    scratch = run / "exports/scratch"
    require(len(successful) == 2 and all((p / "receipt.json").is_file() for p in successful)
            and (not scratch.exists() or not any(scratch.iterdir())), "Unowned or incomplete export retained")
    return dict(nativeRun=run.name, blockers=read(run / "preview-blockers.json"),
                externalSta=(run / "external-sta.txt").read_text().strip(),
                api=inspect(run / "preview-api.json", pin, target, archive, worker, destination / "api"),
                solidworks=inspect(run / "preview-ui.json", pin, target, archive, worker, destination / "ui"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("physical", "visual", "archive", "worker", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    archive = read(args.archive)
    result = {kind: verify(getattr(args, kind), archive, args.worker, args.output / kind) for kind in ("physical", "visual")}
    result.update(workerSha256=digest(args.worker), mountReferenceSha256=digest(args.archive))
    (args.output / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
