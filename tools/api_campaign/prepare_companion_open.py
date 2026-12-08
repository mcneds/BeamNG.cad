"""Relocate a small archived companion and its revision history into an isolated native fixture."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def prepare(receipt_file, output):
    history = json.loads(receipt_file.read_bytes())
    source = Path(history["SourceProject"])
    root = source.parent
    latest = Path(history["Assembly"])
    previous_file = latest.parent / "previous-working-assembly.json"
    previous = json.loads(previous_file.read_bytes())
    if previous["Assembly"] != history["PreviousAssembly"] or not latest.is_relative_to(root):
        raise ValueError("Select a companion with a genuine archived previous revision.")
    output.mkdir(parents=True, exist_ok=False)
    def relocate(path):
        return output / path.relative_to(root)
    def rewrite(value):
        if isinstance(value, dict):
            return {key:rewrite(item) for key, item in value.items()}
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        if isinstance(value, str) and Path(value).is_relative_to(root):
            return str(relocate(Path(value)))
        return value
    for path in root.rglob("*"):
        if (not path.is_file() or path.name.startswith("~$") or any("backup" in p.lower() for p in path.relative_to(root).parts)
                or not (path.suffix.lower() in {".sldasm", ".sldprt"} or path.name.endswith((
                    ".beamng-project.json", ".profile.json", ".companion.json", "working-assembly.json")))):
            continue
        dest = relocate(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() != ".json":
            shutil.copyfile(path, dest)
        else:
            data = rewrite(json.loads(path.read_bytes()))
            dest.write_text(json.dumps(data), encoding="utf-8")
    fixture = dict(source=str(relocate(source)), earlier=str(relocate(Path(previous["Project"]))),
                   target=str(relocate(Path(history["Project"]))), receipt=str(relocate(receipt_file)),
                   archiveSha256=hashlib.sha256(receipt_file.read_bytes()).hexdigest())
    relocated = json.loads(Path(fixture["receipt"]).read_bytes())
    if Path(relocated["Project"]) != Path(fixture["target"]) or Path(relocated["SourceProject"]) != Path(fixture["source"]):
        raise ValueError("Review path encoding in the archived fixture.")
    (output / "fixture.json").write_text(json.dumps(fixture), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.receipt.resolve(), args.destination.resolve())
