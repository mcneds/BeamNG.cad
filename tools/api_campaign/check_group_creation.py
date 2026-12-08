"""Compare saved group creation through the Components dialog and the offline managed client."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def reduce_run(run):
    project = read(run / "native-project.json")
    old = project["Components"]
    original_pin = digest(run / "native-project.json")
    host = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", (run / "capture-host.log").read_text().strip())
    if not host:
        raise ValueError("Missing owning STA record")
    binary = Path(host[2])
    catalog_pin = digest(binary.parent / "FramePipeline/template_catalog.json")
    examples = (("Door panel", "panel", "panel", "panel"), ("Door panel 2", "panel", "panel", "panel"),
                ("Unassigned trim", "", "", "auto"), ("Frame candidate", "frame", "", "auto"))
    previous = {client: original_pin for client in ("api", "button")}
    history = {client: [] for client in previous}
    steps = []
    for index, (name, requested, assigned, representation) in enumerate(examples):
        clients, definitions = {}, []
        for client in previous:
            path = run / f"{client}-group-{index}-project.json"
            receipt_path = run / f"{client}-group-{index}-receipt.json"
            saved, receipt = read(path), read(receipt_path)
            groups = saved["Components"]
            if groups[:-1] != old + history[client]:
                raise ValueError(f"{client} overwrote an existing group")
            group = groups[-1]
            if (not re.fullmatch(r"[a-f0-9]{32}", group["Id"]) or group["Id"] in {c["Id"] for c in groups[:-1]}
                    or group["BodyIds"] or group["Selections"] or group["Name"] != name or group["MvpRole"] != assigned
                    or group["Template"] != representation):
                raise ValueError(f"{client} created an incorrect group")
            actual_pin = digest(path)
            expected = dict(Version=1, Operation="component.createGroup", ProjectId=project["Identity"]["id"],
                            SavedProjectSha256=actual_pin, InputProjectSha256=previous[client], CatalogSha256=catalog_pin,
                            ComponentId=group["Id"], Name=name, RequestedRoleId=requested, AssignedRoleId=assigned,
                            Representation=representation)
            if receipt != expected:
                raise ValueError(f"{client} returned the wrong identity or outcome")
            metadata = {k: v for k, v in saved.items() if k != "Components"}
            baseline = {k: v for k, v in project.items() if k != "Components"}
            baseline.setdefault("JointWorkspace", dict(Bindings=[], Joints=[], Mates=[], Members=[], Mode="legacy",
                                Parameters=[], Placements=[], ScanConfiguration=None, ScanDocument=None, ScanHash=None, ScanStamp=0))
            if metadata != baseline:
                raise ValueError(f"{client} modified unrelated project data")
            definitions.append({k: v for k, v in group.items() if k != "Id"})
            clients[client] = dict(component=group["Id"], previousPin=previous[client], projectPin=actual_pin,
                                   receiptSha256=digest(receipt_path))
            previous[client] = actual_pin
            history[client].append(group)
        if definitions[0] != definitions[1]:
            raise ValueError("Clients saved different group definitions")
        steps.append(dict(name=name, requested=requested, assigned=assigned, representation=representation, clients=clients))
    guards = read(run / "offline-group-guards.json")
    offline_path = run / "unavailable-source-project.json"
    offline = read(offline_path)
    missing = run / "unavailable-source.SLDASM"
    saved_group = offline["Components"][-1]
    if (Path(offline["SourceDocument"]) != missing or missing.exists()
            or guards["offlineSavedSha256"] != digest(offline_path)
            or guards["offlineInputSha256"] != digest(offline_path.with_suffix(".json.bak"))
            or saved_group["Id"] != guards["group"] or saved_group["MvpRole"] != "panel"):
        raise ValueError("Offline creation did not preserve the missing-CAD fixture and its pinned save")
    return dict(version=1, operation="component.createGroup", nativeRun=run.name, inputSha256=original_pin,
                catalogSha256=catalog_pin, addInSha256=digest(binary), hostProcess=int(host[1]),
                blockers=read(run / "group-blockers.json"), offline=guards, steps=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes((json.dumps(reduce_run(args.run), indent=2) + "\n").encode())
