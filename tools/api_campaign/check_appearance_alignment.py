"""Compare alignment receipts and reopened saves against independently rotated basis vectors."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re

from verdict import alignment_matrix_matches


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def group(project):
    return next(g for g in project["Components"] if g["Id"] == "6267b7cfea8d45a4b628e3fb1365b9f0")


def reduce_run(run):
    seed_path = run / "native-project.json"
    seed = read(seed_path)
    target = group(seed)
    if not target["AppearanceSelections"] or len(target["BodyIds"]) != 4:
        raise ValueError("Expected the hood fixture with saved mesh and physical assignments")
    previous = digest(seed_path)
    steps = []
    for index, (offset, angles) in enumerate((([120, -35, 7], [30, -45, 70]), ([0, 0, 0], [0, 0, 0]))):
        clients = {}
        for client in ("api", "button"):
            path = run / f"{client}-{index}-project.json"
            saved = read(path)
            receipt_path = run / f"{client}-{index}-receipt.json"
            receipt = read(receipt_path)
            matrix = group(saved)["AppearanceTransform"]
            if not alignment_matrix_matches(matrix, offset, angles):
                raise ValueError(f"{client} saved an incorrect absolute transform at step {index}")
            expected = copy.deepcopy(seed)
            g = group(expected)
            g.update(AppearanceTransform=matrix, AppearancePackageState="pending")
            g.pop("AppearancePackageError", None)
            if expected != saved:
                raise ValueError(f"{client} changed unrelated project state")
            if receipt != dict(Version=1, Operation="component.alignAppearance", InputProjectSha256=previous,
                               SavedProjectSha256=digest(path), ComponentId=g["Id"], ProjectId=seed["Identity"]["id"],
                               OffsetMm=offset, RotationDegrees=angles, Transform=matrix, PackageState="pending"):
                raise ValueError(f"{client} receipt differs from the reopened edit")
            clients[client] = dict(savedSha256=digest(path), receiptSha256=digest(receipt_path))
        if clients["button"] != clients["api"]:
            raise ValueError("UI and offline receipts or project bytes differ")
        steps.append(dict(offsetMm=offset, rotationDegrees=angles, transform=matrix, packageState="pending",
                          inputSha256=previous, clients=clients))
        previous = clients["button"]["savedSha256"]
    guards = read(run / "alignment-offline.json")
    other = run / "alignment-without-cad.json"
    missing = Path(read(other)["SourceDocument"])
    if (missing != run / "unavailable.SLDASM" or missing.exists() or guards["absentCadSave"] != digest(other)
            or guards["absentCadInput"] != digest(other.with_suffix(".json.bak"))
            or group(read(other))["AppearanceTransform"] != steps[0]["transform"]):
        raise ValueError("Missing or incorrect result for the absent CAD fixture")
    host = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", (run / "capture-host.log").read_text().strip())
    if not host:
        raise ValueError("Missing owned native host")
    runtime, *blockers = (run / "alignment-button.txt").read_text().strip().split(";")
    return dict(version=1, operation="component.alignAppearance", nativeRun=run.name, runtime=runtime,
                hostProcess=int(host[1]), addInSha256=digest(Path(host[2])), inputSha256=digest(seed_path),
                steps=steps, offline=guards, dialogBlockers=blockers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes((json.dumps(reduce_run(args.run), indent=2) + "\n").encode())
