"""Check the Mochi evidence archive for new experiment scripts and raw logs."""
import argparse
import os
from pathlib import Path


ARCHIVE = Path(__file__).resolve().parents[2] / "artifacts/mochi-driving-campaign"
INVENTORY = ".historical-script-and-log-paths.txt"
RUN_EXTENSIONS = {".py", ".pyw", ".ps1", ".psm1", ".lua", ".sh", ".cmd", ".bat", ".log"}


def archived_work(root):
    def raise_error(error):
        raise error

    for folder, _, names in os.walk(root, onerror=raise_error):
        for name in names:
            if os.path.splitext(name)[1].lower() in RUN_EXTENSIONS:
                yield (Path(folder) / name).relative_to(root).as_posix()


def misplaced(root):
    if not root.exists():
        return []
    inventory = root / INVENTORY
    allowed = set(inventory.read_text(encoding="utf-8").splitlines()) if inventory.is_file() else set()
    return sorted(set(archived_work(root)) - allowed)


def message(paths):
    examples = ", ".join(paths[:3])
    return (f"{len(paths)} new campaign script/log paths in the evidence archive ({examples}). "
            "Move one-off work to the development run directory or promote reusable checks to tools with finder headers.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    paths = misplaced(parser.parse_args().archive)
    if paths:
        parser.exit(1, message(paths) + "\n")
    print("Campaign archive placement OK")
