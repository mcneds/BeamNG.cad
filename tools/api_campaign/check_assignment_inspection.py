"""Compare requested, returned and natively highlighted bodies for both assignment roles."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def reduce_run(run):
    pin = digest((run / "input.json").read_bytes())
    if digest((run / "native-project.json").read_bytes()) != pin:
        raise ValueError("Inspection changed the project")
    project = read(run / "input.json")
    target = (run / "assignment-component.txt").read_text().strip()
    component, = (c for c in project["Components"] if c["Id"] == target)
    observations = read(run / "assignment-observations.json")
    result = {}
    for role, field in (("appearance", "AppearanceSelections"), ("physical", "Selections")):
        selected = component[field]
        if not selected or any(s["Kind"] != "body" for s in selected):
            raise ValueError("Expected distinct saved body assignments in this fixture")
        expected = sorted("body_" + digest((s["ComponentReference"] + "|" + s["Reference"]).encode())[:24] for s in selected)
        clients = {}
        for client in ("button", "api"):
            path = run / f"{client}-{role}.json"
            receipt = read(path)
            observation, = (x for x in observations if x["role"] == role and x["client"] == client)
            if (receipt["ProjectId"] != project["Identity"]["id"] or receipt["InputProjectSha256"] != pin
                    or receipt["Document"] != project["SourceDocument"] or receipt["ComponentId"] != target
                    or receipt["Operation"] != "component.showAssignment" or receipt["Version"] != 1
                    or receipt["Configuration"] != component["AppearanceConfiguration" if role == "appearance" else "Configuration"]
                    or receipt["Role"] != role or receipt["SelectionNames"] != [s["Name"] for s in selected]
                    or receipt["ZoomRequested"] != (role == "appearance")
                    or receipt["BodyIds"] != expected or observation["bodyIds"] != expected):
                raise ValueError(f"{client} {role} selected different geometry or returned the wrong identity")
            clients[client] = dict(receiptSha256=digest(path.read_bytes()), bodyIds=observation["bodyIds"],
                                   scaleBefore=observation["scaleBefore"], scaleAfter=observation["scaleAfter"])
        result[role] = dict(expected=expected, clients=clients)
    return dict(nativeRun=run.name, operation="component.showAssignment", version=1, component=target,
                project=project["Identity"]["id"], inputSha256=pin, configuration=component["Configuration"],
                blockers=read(run / "assignment-blockers.json"), externalSta=(run / "external-sta.txt").read_text().strip(),
                roles=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes((json.dumps(reduce_run(args.run), indent=2) + "\n").encode())
