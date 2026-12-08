"""Verify the visual edit against the original persistent body references and both reopened projects."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re


HOOD = "6267b7cfea8d45a4b628e3fb1365b9f0"
AXLE = "aeec4069f65c46499a9c181ee557d6fe"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def group(project, identity):
    return next(row for row in project["Components"] if row["Id"] == identity)


def bodies(refs):
    if any(row["Kind"] != "body" for row in refs):
        raise ValueError("The fixture must select individual bodies")
    return ["body_" + hashlib.sha256((row["ComponentReference"] + "|" + row["Reference"]).encode()).hexdigest()[:24]
            for row in refs]


def reduce_run(run):
    seed_path = run / "visual-input.json"
    seed = read(seed_path)
    target = group(seed, HOOD)
    visual = bodies(group(seed, AXLE)["Selections"])
    physical = bodies(target["Selections"])
    if (visual != group(seed, AXLE)["BodyIds"] or physical != target["BodyIds"] or set(physical) & set(visual)
            or target["AppearanceSelections"] != target["Selections"] or target["AppearancePackageState"] != "failed"
            or not all(target.get(k) for k in ("AppearanceDirectory", "AppearanceTransform", "AppearancePackageError"))):
        raise ValueError("The fixture does not distinguish new visual geometry, prior packaging and physical ownership")
    expected = copy.deepcopy(seed)
    expected.setdefault("JointWorkspace", dict(Bindings=[], Joints=[], Mates=[], Members=[], Mode="legacy",
                        Parameters=[], Placements=[], ScanConfiguration=None, ScanDocument=None, ScanHash=None, ScanStamp=0))
    clients = {}
    for client in ("button", "api"):
        saved_path = run / f"visual-{client}.json"
        receipt_path = run / f"visual-{client}-receipt.json"
        saved = read(saved_path)
        receipt = read(receipt_path)
        appearance = group(saved, HOOD)["AppearanceSelections"]
        if bodies(appearance) != visual or not all(s["Name"] for s in appearance):
            raise ValueError(f"{client} saved the wrong appearance references")
        reference = group(expected, HOOD)
        reference.update(AppearanceSelections=appearance, AppearanceDirectory=None, AppearanceTransform=None,
                         AppearancePackageState="pending", AppearanceSourceDocument=seed["SourceDocument"],
                         AppearanceConfiguration=target["Configuration"])
        reference.pop("AppearancePackageError", None)
        if saved != expected or digest(saved_path.with_suffix(".json.bak")) != digest(seed_path):
            raise ValueError(f"{client} changed unrelated project state or the backup")
        tags = dict(ProjectId=seed["Identity"]["id"], ComponentId=HOOD, Document=seed["SourceDocument"],
                    Configuration=target["Configuration"])
        expected_receipt = dict(tags, Version=1, Operation="component.saveVisualAssignment", InputProjectSha256=digest(seed_path),
                                SavedProjectSha256=digest(saved_path), PhysicalBodyIds=physical, VisualBodyIds=visual,
                                SelectionNames=[s["Name"] for s in appearance], PackageState="pending")
        if receipt != expected_receipt:
            raise ValueError(f"{client} receipt differs from the reopened save")
        reopened = {}
        for role, ids in (("appearance", visual), ("physical", physical)):
            raw = run / f"{client}-reopen-{role}.json"
            view = read(raw)
            fields = dict(tags, Version=1, Operation="component.showAssignment", Role=role, InputProjectSha256=digest(saved_path),
                          BodyIds=sorted(ids), ZoomRequested=False)
            if any(view[k] != v for k, v in fields.items()):
                raise ValueError(f"{client} reopened a different {role} assignment")
            reopened[role] = dict(bodyIds=view["BodyIds"], receiptSha256=digest(raw))
        clients[client] = dict(savedSha256=digest(saved_path), receiptSha256=digest(receipt_path), packageState=receipt["PackageState"],
                               reopened=reopened)
    if clients["button"] != clients["api"]:
        raise ValueError("Button and automation produced different results")
    host = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", (run / "capture-host.log").read_text().strip())
    if not host:
        raise ValueError("Missing owning STA record")
    return dict(version=1, operation="component.saveVisualAssignment", nativeRun=run.name,
                runtime=(run / "visual-runtime.txt").read_text().strip(), hostProcess=int(host[1]), addInSha256=digest(Path(host[2])),
                inputSha256=digest(seed_path), physicalBodyIds=physical, visualBodyIds=visual,
                clients=clients, blockers=read(run / "visual-blockers.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes((json.dumps(reduce_run(args.run), indent=2) + "\n").encode())
