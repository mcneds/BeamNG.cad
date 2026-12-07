"""Read the two-body SolidWorks fixture before and after a linked working-copy exclusion.

Run with the parity run containing the button and api fixture directories.
The CAD fixture checks mates and visible bodies in SolidWorks. This reader checks
the saved project and receipt independently using only Python's standard library.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def one(rows, predicate, label):
    matches = [row for row in rows if predicate(row)]
    check(len(matches) == 1, f"Expected exactly one {label}, found {len(matches)}")
    return matches[0]


def without(mapping, *fields):
    return {k: v for k, v in mapping.items() if k not in fields}


def source_body_id(key):
    return "body_" + sha(key.encode())[:24]


def saved_body_ids(component, occurrence_keys=()):
    selections = component["Selections"]
    if selections and all(s["Kind"] == "component" for s in selections):
        check(sorted(s["Reference"] for s in selections) == sorted(k.split("|")[0] for k in occurrence_keys),
              "Selected source occurrences disagree with the fixture body map")
        ids = sorted(map(source_body_id, occurrence_keys))
    else:
        check(all(s["Kind"] == "body" for s in selections), "Expected native body selections")
        ids = sorted(source_body_id(s["ComponentReference"] + "|" + s["Reference"]) for s in selections)
    check(ids == sorted(component["BodyIds"]), "Saved IDs disagree with native selection references")
    return ids


def component(rows, identity):
    return one(rows, lambda c: c["Id"] == identity, "matching component")


def compare(before, after, working):
    for k in ("SourceProject", "SourceDocument", "Assembly", "Project", "Configuration"):
        check(before[k] == after[k], f"Reviewed companion identity changed at {k}")
    check(working["SourceDocument"] == after["Assembly"], "Working project refers to a different assembly")
    group = one(before["Groups"], lambda g: g["Name"] == "Tabs", "Tabs group")
    group_id = group["Id"]
    edited = component(after["Groups"], group_id)
    copied = group["CopiedBodies"]
    source = group["SourceBodies"]
    check(len(set(copied)) == len(set(source)) == len(copied) == len(source) == 2,
          "The fixture requires two distinct bodies in the same occurrence")
    # Test-WorkingAssembly selects the second copied body in name order.
    retained, removed = sorted(copied)
    keys = dict(zip(copied, source))
    for k in ("Groups", "SourceComponents"):
        check([c for c in before[k] if c["Id"] != group_id] == [c for c in after[k] if c["Id"] != group_id],
              f"Unrelated {k} changed")
    check(without(group, "Scopes", "HiddenSourceBodies") == without(edited, "Scopes", "HiddenSourceBodies"),
          "Copied occurrence, part or mapping changed")
    scopes = lambda g: one(g["Scopes"], lambda scope: scope["Key"] == "cad", "CAD scope")["Value"]
    check(sorted(scopes(group)) == sorted(source) and scopes(edited) == [keys[retained]], "Wrong source body removed")
    check(not group.get("HiddenSourceBodies") and edited.get("HiddenSourceBodies") == [keys[removed]],
          "Hidden body disagrees with the CAD scope")
    old_source = component(before["SourceComponents"], group_id)
    new_source = component(after["SourceComponents"], group_id)
    check(saved_body_ids(old_source, source) == sorted(map(source_body_id, source)), "Input assignment disagrees with receipt")
    check(saved_body_ids(new_source) == [source_body_id(keys[retained])], "Source assignment retained the wrong body")
    local = component(working["Components"], group_id)
    local_ids = saved_body_ids(local)
    check(len(local_ids) == 1, "Expected one retained working body")
    pick, = local["Selections"]
    check(pick["ComponentReference"] == group["ComponentReference"] and pick["Name"].rsplit(" / ", 1)[-1] == retained,
          "Retained body belongs to a different occurrence or copied body")
    return dict(group=group_id, configuration=before["Configuration"], removedSourceBody=source_body_id(keys[removed]),
                retainedSourceBody=source_body_id(keys[retained]), retainedWorkingBody=local_ids[0],
                removedCopy=removed, retainedCopy=retained)


def verify_run(folder, recovery):
    current_path = folder / "working" / "working-assembly.json"
    backup_path, = folder.rglob("04-working-assembly.json")
    previous_path, = folder.rglob("previous-working-assembly.json")
    before_path, after_path = (previous_path, current_path) if recovery else (backup_path, previous_path)
    before, after = read(before_path), read(after_path)
    # Both modes save the two-body test assembly's working project directly under working/.
    project_path = current_path.parent / Path(after["Project"]).name
    result = compare(before, after, read(project_path))
    reviewed = read(folder / "exclusion-receipt.json")
    saved_receipt = read(folder / "companion-after.json")
    saved_working = read(folder / "working-after.json")
    check(compare(before, saved_receipt, saved_working) == result, "The reopened assignment differs from the commit")
    check(reviewed["Version"] == 1 and reviewed["Operation"] == "component.excludeCopiedBodies"
          and reviewed["ComponentId"] == result["group"] and reviewed["Document"] == before["Assembly"]
          and reviewed["Configuration"] == result["configuration"] and reviewed["Recovered"] == recovery,
          "The receipt describes a different request")
    source_ids = saved_body_ids(component(read(folder / "source-after.json")["Components"], result["group"]))
    check(reviewed["RemainingSourceBodyIds"] == source_ids == [result["retainedSourceBody"]]
          and reviewed["RemainingWorkingBodyIds"] == [result["retainedWorkingBody"]]
          and reviewed["RemovedSourceBodyIds"] == [result["removedSourceBody"]], "Receipt body identity mismatch")
    backup = backup_path.parent
    pins = {
        "InputReceiptSha256": backup_path,
        "InputSourceProjectSha256": backup / ("03-" + Path(before["SourceProject"]).name),
        "InputWorkingProjectSha256": backup / ("02-" + Path(before["Project"]).name),
        "SavedReceiptSha256": folder / "companion-after.json",
        "SavedSourceProjectSha256": folder / "source-after.json",
        "SavedWorkingProjectSha256": folder / "working-after.json",
    }
    for field, path in pins.items():
        check(reviewed[field] == sha(path.read_bytes()), f"{field} identifies different bytes")
    check(reviewed["InputPreviousReceiptSha256"] == (sha(previous_path.read_bytes()) if recovery else None),
          "Incorrect earlier receipt pin")
    check(sha(after_path.read_bytes()) == reviewed["SavedReceiptSha256"], "Historical companion receipt changed")
    newest = read(backup_path if recovery else current_path)
    check(newest["PreviousAssembly"] == after["Assembly"] and newest["Assembly"] != after["Assembly"],
          "Later revision does not name this previous working assembly")
    latest_group = component(newest["Groups"], result["group"])
    latest_source = component(newest["SourceComponents"], result["group"])
    check(not latest_group.get("HiddenSourceBodies"), "Unexpected exclusion on separate newer revision")
    current_source_path = folder / Path(after["SourceProject"]).name
    current_source = component(read(current_source_path)["Components"], result["group"])
    scope_keys = one(latest_group["Scopes"], lambda s: s["Key"] == "cad", "newer CAD scope")["Value"]
    check(saved_body_ids(current_source, scope_keys) == saved_body_ids(latest_source, scope_keys), "Restored or recovered source assignment drifted")
    if recovery:
        backup_source = backup_path.with_name("03-" + current_source_path.name)
        check(backup_source.read_bytes() == current_source_path.read_bytes(), "Recovery rewrote the original source project")
    else:
        check(len(saved_body_ids(current_source, scope_keys)) == 2, "Restoration did not recover both source bodies")
    log = (folder / "fixture.log").read_text(encoding="utf-8-sig").splitlines()
    native = ("hidden body and native identities persist after reopening", "native mate stays solved with both entities",
              "native 3D sketch relations stay external and resolved", "physical export contains only the retained body")
    check(all("PASS " + item in log for item in native), "Missing native CAD fixture observations")
    blockers = (("foreign owner rejected", "cancelled exclusion returned before saving", "different selected body rejected",
                 "stale source project rejected", "stale companion rejected",
                 "negative cases preserved source, working project, CAD and receipt")
                if (folder / "exclusion-client.txt").read_text().strip() == "api" else ())
    check(all("PASS " + item in log for item in blockers), "Missing native blocker observations")
    host = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", (folder / "capture-host.log").read_text().strip())
    check(host is not None, "Missing owning SolidWorks host identity")
    return dict(**result, nativeProcess=int(host[1]), addInSha256=sha(Path(host[2]).read_bytes()),
                pins={field: reviewed[field] for field in pins},
                receiptSha256=sha((folder / "exclusion-receipt.json").read_bytes()),
                recovered=reviewed["Recovered"], previousReceiptSha256=reviewed["InputPreviousReceiptSha256"],
                reopenedNativeChecks=list(native), blockers=list(blockers), fixtureLogSha256=sha((folder / "fixture.log").read_bytes()))


def reduce_run(run):
    result = {}
    for mode, recovery in (("exclusion", False), ("recovery", True)):
        cases = {}
        for client in ("button", "api"):
            folder = run / client / ("BodyRemovalRecoveryTest" if recovery else "BodyRemovalTest")
            cases[client] = verify_run(folder, recovery)
        keys = ("configuration", "removedSourceBody", "retainedSourceBody", "removedCopy", "retainedCopy")
        check(all(cases["button"][key] == cases["api"][key] for key in keys), "Clients selected different original bodies")
        result[mode] = cases
    return dict(version=1, operation="component.excludeCopiedBodies", nativeRun=run.name, cases=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes((json.dumps(reduce_run(args.run), indent=2) + "\n").encode())
