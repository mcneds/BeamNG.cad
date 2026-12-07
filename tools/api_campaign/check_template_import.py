"""Reopen the template picker's fork and the independent offline caller's fork."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from check_template_reset import digest, groups, read, require, verified_members, write


def compare(run, build_dir, output):
    initial_path = run / "import-input.json"
    initial = read(initial_path)
    guards = read(run / "import-api-guards.json")
    template = Path(guards["template"])
    baseline = read(template)
    original_path = template.parent / "project.snapshot.json"
    original = read(original_path)
    original_archive = template.parent / baseline["zip_file"]
    manifest = template.parent / "manifest.json"
    require(not initial["Components"] and original["Components"], "Fixture must import into an empty project")
    require(digest(original_archive) == baseline["zip_sha256"] and digest(manifest) == baseline["component_manifest_sha256"], "Template changed")
    old, new = baseline["identity"]["namespace"], initial["Identity"]["namespace"]
    require(old != new, "Import must fork into the destination namespace")
    with zipfile.ZipFile(original_archive) as archive:
        jbeams = {n: json.loads(archive.read(n)) for n in archive.namelist() if n.endswith(".jbeam")}
    require(jbeams, "Template without JBeam")
    clients = {}
    payload = None
    for client in ("button", "api"):
        project_path = run / ("import-" + client + "-project.json")
        receipt_path = run / ("import-" + client + "-receipt.json")
        project, receipt = read(project_path), read(receipt_path)
        require(receipt["Operation"] == "project.importPhysicsTemplate" and receipt["Version"] == 1
                and receipt["InputProjectSha256"] == digest(initial_path) and receipt["SavedProjectSha256"] == digest(project_path)
                and receipt["TemplateSnapshotSha256"] == digest(original_path) and receipt["TemplateReceiptSha256"] == digest(template), "Import pin mismatch")
        require(groups(project) == groups(original) and project["MvpTemplates"] == original["MvpTemplates"]
                and project["Identity"] == initial["Identity"] and project["SourceDocument"] == initial["SourceDocument"]
                and project.get("Driveline") == initial.get("Driveline") and project.get("FrameBuildReceipt") == initial.get("FrameBuildReceipt")
                and Path(project["PhysicsTemplateReceipt"]) == template and not project["Anchors"] and not project["Connections"], "Wrong saved import")
        build = Path(receipt["BuildReceipt"])
        require(build.resolve().is_relative_to((run / "builds").resolve()) and receipt["BuildReceipt"] == project["LastBuildReceipt"] == project["PhysicsBuildReceipt"], "Incorrect selected fork")
        record = read(build)
        package = build.parent / record["zip_file"]
        require(receipt["BuildReceiptSha256"] == digest(build) and receipt["ArchiveSha256"] == digest(package) == record["zip_sha256"]
                and receipt["PhysicsSha256"] == record["physics_sha256"] and record["identity"] == initial["Identity"]
                and Path(record["parent_receipt"]) == template and digest(build.parent / "provenance/template-receipt.json") == digest(template), "Wrong package provenance")
        definition = Path(project["TemplateDefinitionPath"])
        require(receipt["DefinitionSha256"] == digest(definition) and read(definition) == read(manifest)["template_definition"], "Hardpoint definition differs")
        hashes = verified_members(package, jbeams, old, new)
        require(payload is None or hashes == payload, "Different ZIP members in the two forks")
        payload = hashes
        clients[client] = {"receiptSha256": digest(receipt_path), "projectSha256": digest(project_path),
                           "definitionSha256": digest(definition), "physicsSha256": receipt["PhysicsSha256"], "archiveSha256": digest(package),
                           "payloadSha256": hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()}
    require(set(guards["blockers"]) == {"stale_project", "stale_template", "stale_template_snapshot", "cancelled", "project_not_empty", "fork_failed"},
            "Missing failed import proof")
    owner = read(run / "owned-process.json")
    log = (run.parent / "result.log").read_bytes()
    log = log.decode("utf-16" if log.startswith(b"\xff\xfe") else "utf-8-sig")
    for message in ("dismissing the native picker preserves the project", "project edit during selection blocks the import"):
        require("PASS " + message in log, "Missing picker rejection")
    require(not list((run / "builds").glob("project-job-*.json")), "Temporary job file survived import")
    write(output, {"version": 1, "operation": "project.importPhysicsTemplate", "nativeRun": run.parent.name,
                   "runtime": (run / "import-runtime.txt").read_text().strip(), "solidWorksPid": owner["pid"],
                   "buttonProcess": owner["parent"], "automationProcess": guards["process"], "addInSha256": digest(build_dir / "beamng.cad.dll"),
                   "inputSha256": digest(initial_path), "templateSha256": digest(template), "snapshotSha256": digest(original_path),
                   "groups": len(original["Components"]), "members": len(payload), "blockers": guards["blockers"] + ["picker_dismissed", "picker_stale"],
                   "clients": clients})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("build_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.run, args.build_directory, args.output)
