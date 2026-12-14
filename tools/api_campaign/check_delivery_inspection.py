"""Prepare two package revisions and independently check the delivery manager and API observations."""
import argparse
import hashlib
import json
import shutil
import struct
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


def prepare(folder, preview=None):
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
    if preview is not None:
        # B is already built. The next Apply must add the pending image to both selectors.
        path = folder / "B.profile.json"
        local = folder / "pending.jpg"
        shutil.copyfile(preview, local)
        save(path, dict(read(path), PreviewImage=str(local)))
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
    actions = folder / "api-actions"
    shutil.copytree(mods, actions / "mods")
    (actions / "builds").mkdir()
    (actions / "game").mkdir()
    (actions / "game/BeamNG.drive.exe").write_bytes(b"Inert game marker")
    shutil.copyfile(folder / "B.selection.json", actions / "project.json")
    shutil.copyfile(folder / "B.profile.json", actions / "project.json.profile.json")
    for caller in ("api", "ui"):
        shutil.copytree(actions, folder / (caller + "-recovery"))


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


def revision_archive(path):
    # zipfile timestamps each new member at write time. Verify CRCs and compare
    # the complete ZIP, ignoring only the local and central DOS time fields.
    raw = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("Revision contains a corrupt ZIP member")
        central = archive.start_dir
        for entry in archive.infolist():
            local = entry.header_offset
            if raw[local:local+4] != b"PK\x03\x04" or raw[central:central+4] != b"PK\x01\x02":
                raise ValueError("Invalid revision ZIP directory")
            raw[local+10:local+14] = bytes(4)
            raw[central+12:central+16] = bytes(4)
            central += 46 + sum(struct.unpack_from("<HHH", raw, central + 28))
    return hashlib.sha256(raw).hexdigest()


def check_receipt_types(value):
    # Python equates True, 1 and 1.0. The managed and worker contracts do not.
    if isinstance(value, list):
        for item in value:
            check_receipt_types(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in ("version", "Version", "preserved", "selectionPreserved") and type(item) is not int:
                raise ValueError("Expected an integer for " + key)
            if key in ("ReinstallRequested", "reinstall_requested", "HasPreview") and type(item) is not bool:
                raise ValueError("Expected a boolean for " + key)
            check_receipt_types(item)


def check_install_request(row, worker, root, reinstall=False):
    check_receipt_types([row, worker])
    if (row["Version"] != 1 or worker["version"] != 1 or worker["format"] != "truemesh-static-frame-install"
            or row["Operation"] != "package.install" or row["ReinstallRequested"] is not reinstall
            or worker["reinstall_requested"] is not reinstall
            or Path(row["GameDirectory"]) != root / "game" or Path(worker["game_directory"]) != root / "game"):
        raise ValueError("Installation request or game directory differs from its worker receipt or fixture")


def check_revision_review(row, project, pin, owner, source, target, previous, selection):
    """Derive the complete inspection from this fixture's files, including the pre-install ZIP."""
    check_receipt_types(row)
    build = read(source)
    if build["identity"] != owner or read(project)["Identity"] != owner:
        raise ValueError("Wrong project or build owner")
    archive = source.parent / build["zip_file"]
    archive_hash = digest(archive)
    prefix = "vehicles/" + owner["namespace"] + "/"
    with zipfile.ZipFile(archive) as package:
        info = json.loads(package.read(prefix + "info.json"))
        preview = prefix + "base.jpg" in package.namelist()
    title = info["Brand"] + " " + info["Name"]
    matching = previous == archive_hash
    state = "Installed ZIP matches this build" if matching else "A different build is installed"
    image = "Preview included" if preview else "Missing preview"
    description = "\r\n".join((f"BeamNG vehicle: {title} | {image}", "Package: " + archive.name,
                                 "ZIP SHA-256: " + archive_hash, "Legacy build: no CAD calibration",
                                 state, str(target)))
    expected = dict(Operation="package.inspectDelivery", Version=1, Selection=selection,
                    ProjectPath=str(project), ProjectId=owner["id"], ProjectSha256=pin,
                    BuildProjectId=owner["id"], VehicleNamespace=owner["namespace"],
                    ReceiptPath=str(source), ReceiptSha256=digest(source),
                    ArchivePath=str(archive), ArchiveSha256=archive_hash,
                    InstalledPath=str(target), InstalledSha256=previous,
                    InstallState="matching" if matching else "different",
                    SelectorTitle=title, HasPreview=preview, Description=description,
                    Generation=None, Recording=None, Qualification=None)
    if row != expected:
        different = sorted(k for k in row.keys() | expected.keys()
                           if k not in row or k not in expected or row[k] != expected[k])
        raise ValueError("Incorrect reviewed revision for " + selection + ": " + ", ".join(different))


def check_revisions(folder, api, ui):
    check_receipt_types([api, ui])
    parent = folder / "B" / RECEIPT
    original = read(parent)
    owner = original["identity"]
    previous = digest(folder / "mods" / (owner["namespace"] + ".zip"))
    guards = ["invalid_review", "missing_project", "wrong_identity", "stale_project", "stale_profile",
              "stale_preview", "stale_receipt", "missing_python", "invalid_output", "cancelled"]
    if api["revision"]["refusals"] != guards:
        raise ValueError("Incomplete revision refusals")
    results, states = {}, {}
    for caller, observation, root in (("api", api, folder / "api-actions"), ("ui", ui, folder / "actions")):
        flow = observation["revision"]
        applied, selected, installed = flow["revision"], flow["selection"], flow["installation"]
        project = root / "project.json"
        profile = root / "project.json.profile.json"
        preview = folder / "pending.jpg"
        preview_hash = digest(preview) if preview.is_file() else None
        receipt = Path(read(project)["LastBuildReceipt"]).resolve()
        if receipt.name != RECEIPT or receipt.parent.parent != (root / "builds").resolve():
            raise ValueError("Expected a child in the caller's own output directory")
        child = read(receipt)
        archive = receipt.parent / original["zip_file"]
        archive_hash = digest(archive)
        with zipfile.ZipFile(archive) as package:
            prefix = "vehicles/" + owner["namespace"] + "/"
            for name in ("base.jpg", "default.jpg"):
                member = prefix + name
                if ((member in package.namelist()) != preview.is_file()
                        or preview.is_file() and package.read(member) != preview.read_bytes()):
                    raise ValueError("Unexpected selector image for " + caller)
        target = root / "mods" / (owner["namespace"] + ".zip")
        report = receipt.parent / "installation.json"
        worker = read(report)
        check_install_request(installed, worker, root)
        backup = Path(worker["backup_file"]).resolve()
        if (digest(root / "project.json.bak") != digest(folder / "B.selection.json")
                or read(project)["Identity"] != owner or child["identity"] != owner
                or Path(child["parent_receipt"]) != parent or child["customization"] != read(profile)
                or child["zip_sha256"] != archive_hash or child["status"] != "succeeded"
                or child["zip_file"] != original["zip_file"] or digest(target) != archive_hash
                or worker["action"] != "replaced" or worker["sha256"] != archive_hash
                or Path(worker["installed_file"]) != target or Path(worker["game_directory"]) != root / "game"
                or backup.parent != root / "TrueMeshExporter-backups" or digest(backup) != previous):
            raise ValueError("Unexpected revision lineage or installation for " + caller)
        if (applied["Operation"] != "package.applyProfile" or applied["Version"] != 1
                or applied["ProfileSha256"] != digest(profile) or Path(applied["ProfilePath"]) != profile
                or applied["PreviewSha256"] != preview_hash or selected["Review"] != applied["Child"]
                or selected["Operation"] != "package.selectBuild" or selected["Version"] != 1
                or Path(selected["PreviousReceiptPath"]) != parent or selected["ProjectSha256"] != digest(project)
                or selected["CleanupPending"] or installed["Operation"] != "package.install"
                or installed["Version"] != 1 or installed["Action"] != "replaced" or installed["ReinstallRequested"]
                or installed["InstalledSha256"] != archive_hash or installed["BackupSha256"] != previous
                or installed["ReceiptSha256"] != digest(report) or Path(installed["ReceiptPath"]) != report
                or Path(installed["InstalledPath"]) != target or Path(installed["BackupPath"]) != backup):
            raise ValueError("Revision, selection or installation receipt mismatch for " + caller)
        project_pin = digest(folder / "B.selection.json")
        for row, source, pin, mode in ((applied["Parent"], parent, project_pin, "latest"),
                                      (applied["Child"], receipt, project_pin, "explicit"),
                                      (installed["Review"], receipt, digest(project), "latest")):
            check_revision_review(row, project, pin, owner, source, target, previous, mode)
        results[caller] = dict(receipt=digest(receipt), archive=archive_hash, project=digest(project),
                               installation=digest(report))
        states[caller] = (dict(read(project), LastBuildReceipt=None), dict(child, zip_sha256=None),
                          digest(profile), revision_archive(archive))
        recovery = folder / (caller + "-recovery")
        retry = observation["recovery"]
        for directory, row in ((root, flow["profile"]), (recovery, retry["profile"])):
            saved = directory / "project.json.profile.json"
            previous_profile = digest(folder / "B.profile.json")
            if (row["Operation"] != "package.saveProfile" or row["Version"] != 1 or row["ProjectId"] != owner["id"]
                    or row["VehicleNamespace"] != owner["namespace"] or row["ProjectSha256"] != project_pin
                    or Path(row["ProfilePath"]) != saved or row["PreviousProfileSha256"] != previous_profile
                    or digest(Path(str(saved) + ".bak")) != previous_profile or digest(saved) != digest(profile)
                    or row["ProfileSha256"] != digest(saved) or row["PreviewSha256"] != preview_hash or row["CleanupPending"]
                    or any(row[key] != value for key, value in read(saved).items())):
                raise ValueError("Unexpected profile save for " + caller)
        results[caller]["profile"] = digest(profile)
        results[caller]["preview"] = preview_hash
        recovered = Path(retry["selected"]).resolve()
        final = retry["installation"]
        final_record = recovered.parent / "installation.json"
        final_worker = read(final_record)
        check_install_request(final, final_worker, recovery)
        final_zip = recovery / "mods" / target.name
        final_hash = digest(recovered.parent / child["zip_file"])
        final_backup = Path(final_worker["backup_file"]).resolve()
        recovered_project = recovery / "project.json"
        check_revision_review(final["Review"], recovered_project, digest(recovered_project), owner,
                              recovered, final_zip, previous, "explicit" if caller == "ui" else "latest")
        if (final["Action"] != "replaced" or final_worker["action"] != "replaced"
                or Path(final["InstalledPath"]) != final_zip or Path(final_worker["installed_file"]) != final_zip
                or final["InstalledSha256"] != final_hash or final_worker["sha256"] != final_hash
                or Path(final["ReceiptPath"]) != final_record or final["ReceiptSha256"] != digest(final_record)
                or Path(final["BackupPath"]) != final_backup or final_backup.parent != recovery / "TrueMeshExporter-backups"
                or final["BackupSha256"] != previous or digest(final_backup) != previous):
            raise ValueError("Recovered child installation differs from its reviewed revision")
        if (list((recovery / "builds").rglob(RECEIPT)) != [recovered]
                or read(recovered_project) != dict(read(project), LastBuildReceipt=str(recovered))
                or read(recovered)["zip_file"] != child["zip_file"]
                or read(recovered)["customization"] != read(profile) or read(recovered)["status"] != "succeeded"
                or digest(recovered) != retry["receipt"] or read(recovered)["identity"] != owner
                or Path(read(recovered)["parent_receipt"]) != parent or retry["previous"] != project_pin
                or digest(recovery / "project.json.bak") != project_pin or retry["installed"] != previous
                or digest(final_zip) != final_hash or read(recovered)["zip_sha256"] != final_hash
                or revision_archive(recovered.parent / child["zip_file"]) != states[caller][3]):
            raise ValueError("Blocked selection retry lost the original or produced another revision")
        results[caller]["recovered"] = retry["receipt"]
        results[caller]["recoveredInstallation"] = digest(final_record)
    if states["api"] != states["ui"]:
        raise ValueError("The project, child receipt, profile or ZIP bytes differ between callers")
    return dict(operation="package.applyProfile", version=1, callers=results, refusals=guards,
                profile=states["ui"][2], archiveWithoutTimestamps=states["ui"][3])


def check_installations(folder, api, ui):
    """Reconstruct each action from the independent files and the worker's v1 receipt."""
    check_receipt_types([api, ui])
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
            check_install_request(row, record, root, action == "reinstalled")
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
            check_revision_review(review, project, digest(project), identity, selected, installed, old, "latest")
            if any(row.get(k) != v or k not in row for k, v in expected.items()):
                raise ValueError("Managed installation evidence differs from the reviewed files for " + action)
        if (len(backups) != 2 or set((root / "TrueMeshExporter-backups").iterdir()) != backups
                or list((root / "mods").iterdir()) != [installed]):
            raise ValueError("Installation left unexpected files in the fixture")
        proof[caller] = [row["ReceiptSha256"] for row in observed["receipts"]]
    return dict(operation="package.install", version=1, previous=previous, installed=current,
                project=identity["id"], namespace=identity["namespace"], receipts=proof)


def check(folder):
    api, ui = (read(folder / (caller + ".json")) for caller in ("api", "ui"))
    check_receipt_types([api, ui])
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
                revisions=check_revisions(folder, api, ui),
                raw={key:digest(folder / (key + ".json")) for key in ("api", "ui")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "check"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--preview-jpeg", type=Path, help="Stage a selector image after packaging B")
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.mode == "prepare":
        prepare(folder, args.preview_jpeg)
    else:
        save(folder / "comparison.json", check(folder))
