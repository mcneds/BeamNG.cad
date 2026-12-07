"""Prepare the hood fixture and independently compare native button and API assignment edits."""
import argparse
import copy
import hashlib
import json
from pathlib import Path


HOOD = "6267b7cfea8d45a4b628e3fb1365b9f0"
TARGET = "26ecfbb6cd714a50a73292a605624bee"
OPERATION = "component.editPhysicalAssignment"
MODES = ("replace", "append", "remove", "clear", "wholeComponents", "replace")
FIELDS = {"BodyIds", "CadSourceDocument", "Configuration", "Selections"}


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def group(project, component):
    item, = (c for c in project["Components"] if c["Id"] == component)
    return item


def prepare(source, output):
    project = read(source)
    hood = group(project, HOOD)
    project["Anchors"] = [a for a in project["Anchors"] if a["ComponentId"] != HOOD]
    hood.update(Id=TARGET, Name="Walkthrough hood", Selections=[], BodyIds=[], Configuration=None,
                CadSourceDocument=None, GeometryDirectory=None, MvpRole="")
    output.write_bytes(json.dumps(project).encode())


def reduce_run(run):
    original = read(run / "input.json")
    pin = digest((run / "input.json").read_bytes())
    if digest((run / "native-project.json").read_bytes()) != pin:
        raise ValueError("The original test project changed")
    source = group(read(run / "pick-fixture.json"), HOOD)
    refs = source["Selections"]
    hood_ids = ["body_" + digest((s["ComponentReference"] + "|" + s["Reference"]).encode())[:24] for s in refs]
    occurrence = refs[0]["ComponentReference"]
    whole = read(run / "owning-body-ids.json")
    if len(set(whole)) != 13 or whole != sorted(whole) or not set(hood_ids) <= set(whole):
        raise ValueError("Expected the hood occurrence with its four tagged bodies and thirteen available bodies")
    selected = [[hood_ids[0]], [hood_ids[1]], [hood_ids[0]], [], whole, [hood_ids[2]]]
    expected = [selected[0], sorted(hood_ids[:2]), selected[1], [], whole, selected[5]]
    previous, previous_pin = [], pin
    rows = []
    for index, mode in enumerate(MODES):
        observations = {}
        for client in ("button", "api"):
            path = run / f"{client}-{index}-project.json"
            project = read(path)
            saved_pin = digest(path.read_bytes())
            receipt_path = run / f"{client}-{index}-receipt.json"
            receipt = read(receipt_path)
            saved = group(project, TARGET)
            properties = dict(Version=1, Operation=OPERATION, ProjectId=original["Identity"]["id"],
                              InputProjectSha256=previous_pin, SavedProjectSha256=saved_pin, ComponentId=TARGET,
                              Document=original["SourceDocument"], Configuration=source["Configuration"], Mode=mode,
                              PreviousBodyIds=previous, SelectedBodyIds=selected[index], BodyIds=expected[index],
                              SelectedItemCount=0 if mode=="clear" else 1)
            if any(receipt.get(k) != v for k, v in properties.items()) or sorted(saved["BodyIds"]) != expected[index]:
                raise ValueError(f"{client} {mode} returned or saved the wrong assignment")
            if mode == "wholeComponents":
                selection, = saved["Selections"]
                if selection["Kind"] != "component" or selection["Reference"] != occurrence:
                    raise ValueError("Whole-component assignment saved the wrong occurrence")
            else:
                persisted = sorted("body_" + digest((s["ComponentReference"] + "|" + s["Reference"]).encode())[:24]
                                   for s in saved["Selections"] if s["Kind"] == "body")
                if len(persisted) != len(saved["Selections"]) or persisted != expected[index]:
                    raise ValueError(f"{client} {mode} saved the wrong native references")
            if (saved.get("CadSourceDocument"), saved["Configuration"]) != (
                    (original["SourceDocument"], source["Configuration"]) if expected[index] else (None, None)):
                raise ValueError("The assignment uses a different document or configuration")
            baseline = copy.deepcopy(original)
            baseline_group = group(baseline, TARGET)
            baseline_group.update({k: saved[k] for k in FIELDS - {"CadSourceDocument"}})
            if "CadSourceDocument" in saved:
                baseline_group["CadSourceDocument"] = saved["CadSourceDocument"]
            else:
                baseline_group.pop("CadSourceDocument", None)
            # Loading this historical input materializes the empty legacy joint workspace on the first save.
            if "JointWorkspace" not in baseline:
                baseline["JointWorkspace"] = dict(Bindings=[], Joints=[], Mates=[], Members=[], Mode="legacy",
                    Parameters=[], Placements=[], ScanConfiguration=None, ScanDocument=None, ScanHash=None, ScanStamp=0)
            if project != baseline:
                raise ValueError(f"{client} {mode} modified unrelated project data")
            observations[client] = dict(projectSha256=saved_pin, receiptSha256=digest(receipt_path.read_bytes()),
                                        method=saved["Method"], bodyIds=sorted(saved["BodyIds"]))
        if observations["button"] != observations["api"]:
            raise ValueError(f"Different saved project or receipt for {mode}")
        rows.append(dict(mode=mode, previous=previous, selected=selected[index], expected=expected[index],
                         inputSha256=previous_pin, clients=observations))
        previous, previous_pin = expected[index], saved_pin
    return dict(nativeRun=run.name, operation=OPERATION, version=1, component=TARGET, inputSha256=pin,
                configuration=source["Configuration"], sourceBodyIds=hood_ids, owningBodyIds=whole,
                blockers=read(run / "edit-blockers.json"), steps=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "compare"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.source, args.output)
    else:
        args.output.write_bytes((json.dumps(reduce_run(args.source), indent=2) + "\n").encode())
