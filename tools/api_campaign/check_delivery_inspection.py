"""Prepare two package revisions and independently check the delivery manager and API observations."""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RECEIPT = "static_frame_build.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(folder):
    sys.path.insert(0, str(ROOT / "tests"))
    from test_static_frame import fixture, fixture_package, pipeline
    folder.mkdir()
    fixture(folder / "prepared")
    fixture_package(folder / "prepared", folder / "legacy")
    identity = {"id": "e87a222198824b5897a93b72879be950", "namespace": "inspection_e87a2221"}
    project = dict(Version=3, Identity=identity, SourceDocument=str(folder / "fixture.SLDASM"),
                   LastBuildReceipt=str(folder / "A" / RECEIPT))
    for label in ("A", "B", "other"):
        vehicle = dict(project, LastBuildReceipt=str(folder / label / RECEIPT))
        save(folder / (label + ".selection.json"), vehicle)
        if label == "other":
            vehicle["Identity"] = dict(id="3169e808011541659d2b63f1c61299d9", namespace="other_3169e808")
        project_path = folder / (label + ".project.json")
        save(project_path, vehicle)
        profile = folder / (label + ".profile.json")
        save(profile, dict(Name="Revision " + label, Brand="Fixture", Author="", Description="", Configuration="CAD"))
        pipeline.customize(folder / "legacy" / RECEIPT, profile, folder / label, project_path)
    mods = folder / "mods"
    mods.mkdir()
    shutil.copyfile(folder / "A" / read(folder / "A" / RECEIPT)["zip_file"], mods / (identity["namespace"] + ".zip"))
    incomplete = folder / "missing-selector"
    record = read(folder / "B" / RECEIPT)
    archive = incomplete / record["zip_file"]
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("vehicles/" + identity["namespace"] + "/default.jpg", b"placeholder")
    save(incomplete / RECEIPT, dict(record, zip_sha256=digest(archive)))
    for caller in ("api", "ui"):
        root = folder / (caller + "-install")
        shutil.copytree(folder / "B", root / "build")
        shutil.copytree(mods, root / "mods")
        (root / "game").mkdir()
        (root / "game/BeamNG.drive.exe").write_bytes(b"Inert game marker")
        save(root / "project.json", dict(project, LastBuildReceipt=str(root / "build" / RECEIPT)))
        shutil.copyfile(folder / "B.profile.json", root / "project.json.profile.json")


def check_actions(folder, ui):
    row = ui.get("actions", {})
    if (row.get("disabledEntries") != 3 or row.get("buttonsDisabled") is not True
            or row.get("missingBuildRejected") is not True):
        raise ValueError("Apply, Install and refusal must run through the disabled parent state")
    action_root = folder / "actions"
    project_path = action_root / "project.json"
    profile_path = action_root / "project.json.profile.json"
    project, profile = read(project_path), read(profile_path)
    receipt = Path(row["appliedSelected"]).resolve()
    if (not receipt.is_relative_to((action_root / "builds").resolve()) or receipt.name != RECEIPT
            or any(Path(row[key]).resolve() != receipt for key in ("installedSelected", "rejectedSelected"))
            or Path(project["LastBuildReceipt"]).resolve() != receipt):
        raise ValueError("Apply, Install or refusal changed the selected/current revision unexpectedly")
    record = read(receipt)
    identity = read(folder / "B.selection.json")["Identity"]
    namespace = identity["namespace"]
    if (record["status"] != "succeeded" or record["zip_file"] != "work/dist/" + namespace + ".zip"
            or any(record["identity"][key] != identity[key] or project["Identity"][key] != identity[key]
                   for key in ("id", "namespace"))
            or Path(record["parent_receipt"]).resolve() != (folder / "B" / RECEIPT).resolve()):
        raise ValueError("Apply did not derive its metadata revision from the selected project build")
    archive = receipt.parent / record["zip_file"]
    installed = action_root / "mods" / (namespace + ".zip")
    archive_hash, installed_hash = digest(archive), digest(installed)
    with zipfile.ZipFile(archive) as package:
        info = json.loads(package.read("vehicles/" + namespace + "/info.json"))
    if (info["Name"] != profile["Name"] or info["Name"] != "Applied while inputs disabled"
            or archive_hash != record["zip_sha256"] or archive_hash != installed_hash
            or row["archiveSha256"] != archive_hash or row["installedSha256"] != installed_hash
            or row["projectSha256"] != digest(project_path) or row["profileSha256"] != digest(profile_path)
            or installed_hash == digest(folder / "mods" / (namespace + ".zip"))):
        raise ValueError("The completed actions disagree with the saved profile or installed archive")
    installation = read(receipt.parent / "installation.json")
    backup = Path(installation["backup_file"]).resolve()
    if (installation["action"] != "replaced" or installation["sha256"] != archive_hash
            or Path(installation["installed_file"]).resolve() != installed.resolve()
            or not backup.is_relative_to((action_root / "TrueMeshExporter-backups").resolve())
            or digest(backup) != digest(folder / "mods" / (namespace + ".zip"))
            or row["preservedFiles"] != sum(path.is_file() for path in action_root.rglob("*"))):
        raise ValueError("Install or inspection refusal did not preserve the independent fixture files")
    return dict(receiptSha256=digest(receipt), archiveSha256=archive_hash, installedSha256=installed_hash,
                projectSha256=digest(project_path), profileSha256=digest(profile_path),
                disabledEntries=row["disabledEntries"], buttonsDisabled=True,
                missingBuildRejected=True, preservedFiles=row["preservedFiles"])


def check_installations(folder, api, ui):
    """Reconstruct each action from the independent files and the worker's v1 receipt."""
    proof = {}
    source = folder / "B" / RECEIPT
    build = read(source)
    identity = build["identity"]
    previous = digest(folder / "mods" / (identity["namespace"] + ".zip"))
    current = digest(source.parent / build["zip_file"])
    if previous == current:
        raise ValueError("Installation fixture must start with a different revision")
    for caller, observation in (("api", api), ("ui", ui)):
        root = folder / (caller + "-install")
        project = root / "project.json"
        selected = root / "build" / RECEIPT
        installed = root / "mods" / (identity["namespace"] + ".zip")
        report = root / "build" / "installation.json"
        observed = observation["installation"]
        guards = (["invalid_review"] if caller == "api" else []) + ["stale_installation"]
        if (observed["refusals"] != guards or len(observed["receipts"]) != 3
                or digest(selected) != digest(source) or digest(installed) != current
                or digest(selected.parent / build["zip_file"]) != current
                or read(project) != dict(read(folder / "B.selection.json"), LastBuildReceipt=str(selected))
                or digest(root / "project.json.profile.json") != digest(folder / "B.profile.json")
                or digest(report) != digest(root / "reinstalled.json")):
            raise ValueError("Unexpected installation fixture, selection or refusals for " + caller)
        backups = set()
        for action, row in zip(("replaced", "unchanged", "reinstalled"), observed["receipts"]):
            snapshot = root / (action + ".json")
            record = read(snapshot)
            old = previous if action == "replaced" else current
            backup_hash = None if action == "unchanged" else old
            if backup_hash:
                backup = Path(record["backup_file"]).resolve()
                if backup.parent != (root / "TrueMeshExporter-backups").resolve() or digest(backup) != old:
                    raise ValueError("Backup must preserve the previous installed ZIP")
                backups.add(backup)
            elif record["backup_file"] is not None:
                raise ValueError("An unchanged installation must not back up the ZIP")
            if record != dict(format="truemesh-static-frame-install", version=1, installed_file=str(installed),
                              sha256=current, backup_file=record["backup_file"], game_directory=str(root / "game"),
                              action=action, reinstall_requested=action == "reinstalled"):
                raise ValueError("Unexpected worker installation record for " + action)
            review = row["Review"]
            expected = dict(Operation="package.install", Version=1, Action=action,
                            ReinstallRequested=record["reinstall_requested"], GameDirectory=record["game_directory"],
                            InstalledPath=str(installed), InstalledSha256=current, BackupPath=record["backup_file"],
                            BackupSha256=backup_hash, ReceiptPath=str(report), ReceiptSha256=digest(snapshot))
            inputs = dict(Operation="package.inspectDelivery", Version=1, ProjectPath=str(project),
                          ProjectId=identity["id"], ProjectSha256=digest(project), BuildProjectId=identity["id"],
                          VehicleNamespace=identity["namespace"], Selection="latest",
                          ReceiptPath=str(selected), ReceiptSha256=digest(selected),
                          ArchivePath=str(selected.parent / build["zip_file"]), ArchiveSha256=current,
                          InstalledPath=str(installed), InstalledSha256=old)
            if (any(row.get(k) != v or k not in row for k, v in expected.items())
                    or any(review.get(k) != v for k, v in inputs.items())):
                raise ValueError("Managed installation evidence differs from the reviewed files for " + action)
        if (len(backups) != 2 or set((root / "TrueMeshExporter-backups").iterdir()) != backups
                or list((root / "mods").iterdir()) != [installed]):
            raise ValueError("Installation left unexpected files in the fixture")
        proof[caller] = [row["ReceiptSha256"] for row in observed["receipts"]]
    return dict(operation="package.install", version=1, previous=previous, installed=current,
                project=identity["id"], namespace=identity["namespace"], receipts=proof)


def check(folder):
    api, ui = (read(folder / (caller + ".json")) for caller in ("api", "ui"))
    if ui["build"] != api["build"] or ui["guards"] != ["wrong_identity"] or set(api["guards"]) != {"wrong_identity", "stale_receipt"}:
        raise ValueError("Build or rejection observations differ")
    saved = read(folder / "A.project.json")
    missing = folder / "missing-selector" / RECEIPT
    incomplete = read(missing)
    archive = missing.parent / incomplete["zip_file"]
    with zipfile.ZipFile(archive) as package:
        if (incomplete["zip_sha256"] != digest(archive) or incomplete["identity"] != saved["Identity"]
                or "vehicles/" + saved["Identity"]["namespace"] + "/info.json" in package.namelist()):
            raise ValueError("Refusal fixture needs a matching ZIP and project without selector metadata")
    chosen = folder / "B" / RECEIPT
    if (api["selectionRefusal"] != "missing_selector" or ui["selectionRefusal"] != api["selectionRefusal"]
            or api["selectionPreserved"] != 12 or ui["selectionPreserved"] != 12
            or Path(ui["chosen"]) != chosen or ui["chosenText"] != api["chosen"]["Description"]
            or api["chosen"]["Operation"] != "package.inspectDelivery" or api["chosen"]["Version"] != 1
            or api["chosen"]["ProjectSha256"] != digest(folder / "A.selection.json")
            or api["chosen"]["ArchiveSha256"] != api["B"]["ArchiveSha256"]
            or api["chosen"]["Selection"] != "explicit" or api["chosen"]["ReceiptSha256"] != digest(chosen)
            or Path(read(folder / "chosen-project.json")["LastBuildReceipt"]) != chosen):
        raise ValueError("Explicit selection or selector refusal differs from the independent inspection")
    installed = folder / "mods" / (saved["Identity"]["namespace"] + ".zip")
    proof = {}
    for label, selection in (("A", "explicit"), ("B", "latest")):
        receipt = folder / label / RECEIPT
        record = read(receipt)
        archive = receipt.parent / record["zip_file"]
        row, display = api[label], ui[label]
        with zipfile.ZipFile(archive) as zip_file:
            prefix = "vehicles/" + record["identity"]["namespace"] + "/"
            info = json.loads(zip_file.read(prefix + "info.json"))
            preview = prefix + "default.jpg" in zip_file.namelist()
        title = (info["Brand"] + " " + info["Name"]).strip()
        state = "matching" if digest(installed) == digest(archive) else "different"
        if (row["Operation"] != "package.inspectDelivery" or row["Version"] != 1
                or row["Selection"] != selection or row["ReceiptSha256"] != digest(receipt)
                or row["ProjectId"] != saved["Identity"]["id"] or row["ProjectSha256"] != digest(folder / (label + ".selection.json"))
                or row["ArchiveSha256"] != digest(archive) or row["InstalledSha256"] != digest(installed)
                or row["InstallState"] != state or row["BuildProjectId"] != saved["Identity"]["id"]
                or row["VehicleNamespace"] != saved["Identity"]["namespace"] or row["HasPreview"] != preview
                or row["SelectorTitle"] != title or Path(display["selected"]) != receipt
                or display["text"] != row["Description"] or digest(archive) not in display["text"] or title not in display["text"]):
            raise ValueError("Mismatch in UI, API or ZIP evidence for revision " + label)
        proof[label] = dict(selection=selection, receipt=digest(receipt), archive=digest(archive), installed=digest(installed),
                            state=state, title=title, project=row["BuildProjectId"], namespace=row["VehicleNamespace"],
                            projectSha256=row["ProjectSha256"], preview=preview, uiTextSha256=hashlib.sha256(display["text"].encode()).hexdigest())
    if (proof["A"]["state"], proof["B"]["state"]) != ("matching", "different") or proof["A"]["title"] == proof["B"]["title"]:
        raise ValueError("The installed and latest revisions are not distinguishable")
    legacy = api["legacy"]
    if legacy["BuildProjectId"] is not None or legacy["VehicleNamespace"] != "mochi" or legacy["InstallState"] != "missing":
        raise ValueError("Legacy identity or missing installation mismatch")
    return dict(version=1, operation="package.inspectDelivery", cases=proof, legacy="unattributed",
                chosen=digest(chosen), selectionRefusal=api["selectionRefusal"], selectionPreserved=ui["selectionPreserved"],
                build=api["build"], guards={"api": api["guards"], "ui": ui["guards"]},
                preservation={"api": api["preserved"], "ui": ui["preserved"]}, run=folder.parent.name,
                actions=check_actions(folder, ui),
                installation=check_installations(folder, api, ui),
                raw={key:digest(folder / (key + ".json")) for key in ("api", "ui")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "check"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.mode == "prepare":
        prepare(folder)
    else:
        save(folder / "comparison.json", check(folder))
