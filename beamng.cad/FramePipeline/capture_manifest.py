"""Publish or verify the exact bytes in a portable BeamNG.cad capture inventory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile


FORMAT = "beamng.cad.capture"
NAME = "capture.json"
ID = re.compile(r"[A-Za-z0-9_-]+")
SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
RESERVED = re.compile(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", re.I)


class CaptureError(ValueError):
    def __init__(self, code, target, action):
        self.diagnostic = dict(code=code, target=target, action=action)
        if code in {"missing_geometry", "wrong_configuration", "missing_binding"}:
            self.diagnostic["requiredOperation"] = "capture.native"
        super().__init__(f"{code}: {target}. {action}")


def fail(code, target, action="Publish a fresh capture from the source inventory"):
    raise CaptureError(code, target, action)


def check_path(relative):
    parts = relative.split("/") if isinstance(relative, str) else []
    if (not parts or relative.lower() == NAME or
            any(not SEGMENT.fullmatch(p) or p.endswith(".") or RESERVED.fullmatch(p) for p in parts)):
        fail("invalid_path", str(relative))
    return parts


def inventory(data):
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        fail("invalid_manifest", NAME)
    if type(data.get("version")) is not int or data["version"] != 1:
        fail("unsupported_version", NAME, "Use a reader supporting this capture version")
    project_id = data.get("projectId")
    if not isinstance(project_id, str) or not re.fullmatch(r"[a-f0-9]{32}", project_id):
        fail("invalid_project", NAME)
    if not isinstance(data.get("configuration"), str) or not data["configuration"].strip():
        fail("missing_configuration", NAME)
    files = data.get("files")
    if not isinstance(files, list) or not files:
        fail("missing_inputs", NAME)
    ids, paths = set(), set()
    for entry in files:
        if not isinstance(entry, dict):
            fail("invalid_artifact", NAME)
        for key in ("id", "kind"):
            if not isinstance(entry.get(key), str) or not ID.fullmatch(entry[key]):
                fail("invalid_artifact", key)
        check_path(entry.get("path"))
        path = entry["path"].lower()
        if entry["id"] in ids or path in paths:
            fail("duplicate_artifact", entry["id"])
        ids.add(entry["id"])
        paths.add(path)
        if not isinstance(entry.get("sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"]):
            fail("invalid_digest", entry["id"])
    return files


def artifact(root, name):
    path = root
    for part in check_path(name):
        path = path / part
        if not path.exists():
            fail("missing_artifact", name)
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            fail("invalid_path", name)
    if not path.is_file():
        fail("missing_artifact", name)
    return path


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path, expected=None):
    path = Path(path)
    if not path.is_file():
        fail("missing_manifest", NAME)
    raw = path.read_bytes()
    identity = hashlib.sha256(raw).hexdigest()
    if expected is not None and identity != expected:
        fail("snapshot_mismatch", NAME, "Select the pinned snapshot")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        fail("invalid_manifest", NAME)
    files = inventory(data)
    return raw, identity, files


def project_record(data, project_id, target):
    try:
        project = json.loads(data)
    except (ValueError, UnicodeError):
        fail("invalid_project", target)
    identity = project.get("Identity") if isinstance(project, dict) else None
    if not isinstance(identity, dict) or identity.get("id") != project_id:
        fail("project_mismatch", target)
    return project


def verify(path, expected=None):
    raw, identity, files = load_manifest(path, expected)
    project_id = json.loads(raw)["projectId"]
    root = Path(path).resolve().parent
    for entry in files:
        item = artifact(root, entry["path"])
        if entry["kind"] == "vehicle-project" or entry["path"] == "project.json":
            data = item.read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                fail("changed_artifact", entry["id"])
            project_record(data, project_id, entry["path"])
        elif digest(item) != entry["sha256"]:
            fail("changed_artifact", entry["id"])
    return dict(snapshot=identity, artifacts=len(files))


def publish(inventory_path, output, expected=None):
    raw, identity, files = load_manifest(inventory_path, expected)
    root = Path(inventory_path).resolve().parent
    output = Path(output).absolute()
    if output.exists():
        fail("output_exists", output.name, "Choose a fresh capture directory")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "capture"
        stage.mkdir()
        for entry in files:
            source = artifact(root, entry["path"])
            target = stage / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        (stage / NAME).write_bytes(raw)
        result = verify(stage / NAME, identity)
        # A concurrent publisher can only have installed a nonempty directory.
        os.rename(stage, output)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("verify")
    check.add_argument("manifest", type=Path)
    check.add_argument("--snapshot")
    pack = commands.add_parser("publish")
    pack.add_argument("manifest", type=Path)
    pack.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = publish(args.manifest, args.output) if args.command == "publish" else verify(args.manifest, args.snapshot)
    except CaptureError as error:
        print(json.dumps(error.diagnostic))
        return 1
    except OSError as error:
        print(json.dumps(dict(code="io_error", target=str(error.filename), action=str(error.strerror))))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
