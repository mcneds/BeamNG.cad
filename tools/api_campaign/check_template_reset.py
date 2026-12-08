"""Exercise the template reset fixture on the real template and compare both saved forks."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import zipfile


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode())


def prepare(receipt, output):
    receipt = receipt.resolve()
    project = read(receipt.parent / "project.snapshot.json")
    project["Identity"] = {"id": "1292b61560204ddabaffed6ae3c2679f", "namespace": "reset_api_fixture"}
    project["PhysicsTemplateReceipt"] = str(receipt)
    project["LastBuildReceipt"] = str(receipt)
    engine, = (c for c in project["Components"] if c.get("MvpRole") == "engine")
    engine["Name"] = "Accidental CAD reassignment"
    engine["AppearanceDirectory"] = "wrong-appearance"
    project["Components"].append({"Id": "accidental", "Name": "Extra CAD group", "MvpRole": "accessory"})
    write(output, project)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def groups(project):
    return [{k: v for k, v in group.items() if v is not None} for group in project["Components"]]


def verified_members(package, original_jbeam, original_namespace, new_namespace):
    with zipfile.ZipFile(package) as archive:
        names = archive.namelist()
        hashes = {n: hashlib.sha256(archive.read(n)).hexdigest() for n in names}
        require(len(names) == len(hashes), "Duplicate ZIP entry")
        restored = {n.replace(new_namespace, original_namespace):
                    json.loads(archive.read(n).replace(new_namespace.encode(), original_namespace.encode()))
                    for n in names if n.endswith(".jbeam")}
        require(restored == original_jbeam, "Fork JBeam differs after reversing the namespace")
        return hashes


def compare(run, output):
    seed = run / "native-project.json"
    initial = read(seed)
    template = Path(initial["PhysicsTemplateReceipt"])
    baseline = read(template)
    snapshot = template.parent / "project.snapshot.json"
    original = read(snapshot)
    manifest_path = template.parent / "manifest.json"
    manifest = read(manifest_path)
    old = baseline["identity"]["namespace"]
    new = initial["Identity"]["namespace"]
    source_zip = template.parent / baseline["zip_file"]
    require(digest(source_zip) == baseline["zip_sha256"] and digest(manifest_path) == baseline["component_manifest_sha256"], "Imported package changed")
    with zipfile.ZipFile(source_zip) as archive:
        jbeams = {n: json.loads(archive.read(n)) for n in archive.namelist() if n.endswith(".jbeam")}
    require(jbeams and old != new and len(initial["Components"]) == len(original["Components"]) + 1 and initial["Anchors"] and initial["Connections"], "Fixture lacks local edits")
    clients = {}
    payload = None
    for client in ("api", "button"):
        project_path = run / ("reset-" + client + "-project.json")
        receipt_path = run / ("reset-" + client + "-receipt.json")
        project, receipt = read(project_path), read(receipt_path)
        build = Path(receipt["BuildReceipt"])
        require(build.resolve().is_relative_to((run / "exports").resolve()) and receipt["BuildReceipt"] == project["LastBuildReceipt"] == project["PhysicsBuildReceipt"], "Incorrect selected fork")
        require(receipt["Operation"] == "project.resetImportedTemplate" and receipt["Version"] == 1
                and receipt["InputProjectSha256"] == digest(seed) and receipt["SavedProjectSha256"] == digest(project_path)
                and receipt["TemplateSnapshotSha256"] == digest(snapshot) and receipt["TemplateReceiptSha256"] == digest(template), "Unpinned template or project")
        backup = Path(receipt["BackupPath"])
        require(backup.parent == Path(str(project_path) + ".template-reset-backups") and backup.read_bytes() == seed.read_bytes()
                and receipt["BackupSha256"] == digest(backup), "Backup does not restore the submitted bytes")
        require(groups(project) == groups(original) and project["Driveline"] == original["Driveline"]
                and project["MvpTemplates"] == original["MvpTemplates"] and project["FrameBuildReceipt"] == original["FrameBuildReceipt"]
                and project["Identity"] == initial["Identity"] and project["SourceDocument"] == initial["SourceDocument"]
                and project["PhysicsTemplateReceipt"] == initial["PhysicsTemplateReceipt"] and not project["Anchors"] and not project["Connections"], "Incorrect restored assignments")
        definition = Path(project["TemplateDefinitionPath"])
        require(receipt["DefinitionSha256"] == digest(definition) and read(definition) == manifest["template_definition"], "Hardpoint definition differs from template")
        record = read(build)
        package = build.parent / record["zip_file"]
        require(receipt["BuildReceiptSha256"] == digest(build) and receipt["ArchiveSha256"] == digest(package) == record["zip_sha256"]
                and receipt["PhysicsSha256"] == record["physics_sha256"] and record["identity"] == initial["Identity"]
                and Path(record["parent_receipt"]) == template
                and digest(build.parent / "provenance/template-receipt.json") == digest(template), "Wrong package provenance")
        hashes = verified_members(package, jbeams, old, new)
        require(payload is None or hashes == payload, "Fork contents differ")
        payload = hashes
        clients[client] = {"receiptSha256": digest(receipt_path), "projectSha256": digest(project_path), "backupSha256": digest(backup),
                           "definitionSha256": digest(definition), "physicsSha256": receipt["PhysicsSha256"], "archiveSha256": digest(package),
                           "payloadSha256": hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()}
    guards = read(run / "reset-api-guards.json")
    require(set(guards["blockers"]) == {"stale_project", "stale_template", "stale_template_snapshot", "cancelled", "concurrent_edit", "interrupted"}, "Missing reset rejection")
    host = (run / "capture-host.log").read_text(encoding="utf-8-sig").splitlines()[0]
    pid, dll = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", host).groups()
    require(int(pid) != guards["process"], "Offline test used the native host")
    require(not list((run / "exports").glob("project-job-*.json")), "Temporary job file survived reset")
    write(output, {"version": 1, "operation": "project.resetImportedTemplate", "nativeRun": run.name,
                   "runtime": (run / "reset-native-runtime.txt").read_text().strip(), "hostProcess": int(pid),
                   "addInSha256": digest(Path(dll)), "inputSha256": digest(seed), "templateSha256": digest(template),
                   "snapshotSha256": digest(snapshot), "groups": len(original["Components"]), "members": len(payload),
                   "priorAnchors": len(initial["Anchors"]), "priorConnections": len(initial["Connections"]), "guards": guards, "clients": clients})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "compare"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    (prepare if args.command == "prepare" else compare)(args.source, args.output)
