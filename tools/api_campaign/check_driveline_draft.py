"""Produce immutable draft requests, then compare the two independent STA processes."""
import argparse
import copy
import hashlib
import json
import re
from pathlib import Path


def save(file, value):
    file.write_text(json.dumps(value, indent=2), encoding="utf-8")


def read(file):
    return json.loads(file.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(root):
    return {p.name: digest(p.read_bytes()) for p in (root / "inputs").iterdir()}


def prepare(root):
    directory = root / "inputs"
    directory.mkdir(parents=True)
    groups = [("engine", "engine"), ("box", "rear_final_drive"), ("shaft", "drive_shaft"),
              ("diff", "front_diff"), ("other", "front_diff"), ("wheel", "fl_wheel")]
    save(directory / "project.json", dict(
        Version=4, Identity=dict(id="11223344556677889900aabbccddeeff", namespace="graph_11223344"),
        Components=[dict(Id=k, Name=k, MvpRole=role) for k, role in groups],
        JointWorkspace=dict(Mode="authored", Parameters=[dict(Key="rear_reduction", Value=6.5)])))

    def device(key, kind, owner, ends):
        return dict(id=key, type=kind, component=owner, ports=[
            dict(id=direction[:2] if direction == "input" else "out", direction=direction, index=1, endpoint=end)
            for direction, end in zip(("input", "output"), ends) if end])

    graph = dict(version=3, devices=[
        device("motor", "engine", "engine", (None, "a")),
        device("gear", "reduction", "box", ("b", "c")),
        device("next", "reduction", "box", ("d", "e")),
        device("hub", "wheel", "wheel", ("f", None))],
        endpoints=[dict(id=k, component=v) for k, v in zip("abcdef", ["engine"] + ["box"]*4 + ["wheel"])],
        connections=[dict(id="torque", a="a", b="b", kind="direct"),
                     dict(id="wheelWire", a="e", b="f", kind="direct")],
        shafts=[dict(id="gear", component="shaft", a="c", b="d", representation="fixed_axis", half_travel_m=.0125)])
    graph["devices"][1]["parameters"] = dict(gearRatio=3.5, direction=-1, retained=6)
    graph["devices"][3]["wheel"] = "FL"
    save(directory / "graph.json", graph)
    save(directory / "nested.json", dict(driveline=graph))
    scoped = copy.deepcopy(graph)
    scoped["devices"][1]["id"] = "device:part"
    scoped["devices"][2]["id"] = "part"
    for item in scoped["devices"][1:3]:
        item["ports"][0]["id"] = "IN"
        item["ports"][1]["id"] = "in"
    save(directory / "scoped.json", scoped)
    for index, direction in ((3, "output"), (2, "input")):
        wrong = copy.deepcopy(graph)
        wrong["devices"][index]["ports"][-1]["direction"] = direction
        save(directory / f"two-{direction}.json", wrong)
    graph["devices"][1]["component"] = "wrong"
    save(directory / "foreign.json", graph)
    ratios = dict(version=3, devices=[], endpoints=[], connections=[], shafts=[])
    for i, (name, labels) in enumerate([("Rear gearbox", ["Final reduction"]),
                                        ("Gearbox front output", ["Propshaft output"]),
                                        ("Front differential", ["FL output", "FR output"])]):
        ports = []
        for j, label in enumerate(["Input"] + labels):
            key = f"port{i}_{j}"
            ports.append(dict(id=key, name=label, endpoint=key, direction="input" if j == 0 else "output",
                              index=max(1, j)))
            ratios["endpoints"].append(dict(id=key))
        ratios["devices"].append(dict(id=f"gear{i}", name=name, ports=ports,
                                      type="reduction" if i < 2 else "differential"))
    ratios["devices"][2]["parameters"] = dict(gearRatio=1)
    save(directory / "ratios.json", ratios)
    ratios["devices"][0]["ports"][1]["name"] = "Custom"
    save(directory / "ambiguous.json", ratios)
    save(root / "before.json", snapshot(root))


def validate(row, name, pin):
    def require(condition, message):
        if not condition:
            raise ValueError(name + ": " + message)

    action = {"standalone": "import", "nested": "import"}.get(name, name.split("-")[0])
    operation = "prepareDraft" if action in ("import", "sample", "empty") else "editDraft"
    require(row["Operation"] == "driveline." + operation and row["Action"] == action and
            type(row["Version"]) is int and row["Version"] == 1 and row["ProjectSha256"] == pin and
            row["ProjectId"] == "11223344556677889900aabbccddeeff" and row["VehicleNamespace"] == "graph_11223344",
            "wrong operation or owner")
    require(row["GraphSha256"] == digest(row["GraphJson"].encode()), "incorrect draft hash")
    graph = json.loads(row["GraphJson"])
    require(graph["version"] == 3, "unsupported graph version")
    devices, ends = graph["devices"], graph["endpoints"]
    shafts, links = graph["shafts"], graph["connections"]
    ids = {e["id"] for e in ends}
    for group in (devices, ends, shafts, links, *(d["ports"] for d in devices)):
        require(len({item["id"] for item in group}) == len(group), "duplicate record ID")
    for device in devices:
        for port in device["ports"]:
            require(port["endpoint"] in ids and port["direction"] in ("input", "output"), "invalid socket")
    for link in shafts + links:
        require({link["a"], link["b"]} <= ids and link["a"] != link["b"], "broken route")

    selected = row["SelectionId"]
    expected = {"split": "endpoint", "clutch": "device", "add": "device", "settings": "device", "halfshaft": "shaft"}
    require(row["SelectionKind"] == expected.get(action) and (selected is not None) == (action in expected),
            "wrong selection kind")
    if action == "empty":
        require(not (devices or ends or links or shafts), "retained graph")
    if action == "sample":
        require(len(devices) == 12 and len(shafts) == 6 and all(s["component"] is None for s in shafts)
                and next(d for d in devices if d["name"] == "Front differential")["component"] is None
                and next(d for d in devices if d["name"] == "Rear gearbox")["parameters"]["gearRatio"] == 6.5,
                "ambiguous owner or incorrect ratio")
    if action == "ratios":
        require([d["parameters"]["gearRatio"] for d in devices] == [6.5, .125, 1], "changed explicit ratio")
    if action in ("settings", "add", "clutch", "halfshaft", "split", "import"):
        require(shafts[0]["id"] == "gear" and shafts[0]["half_travel_m"] == .0125, "lost shaft ID or travel")
    if action == "settings":
        device = devices[1]
        expected_id = "device:part" if name == "settings-scoped" else "gear"
        require(selected == device["id"] == expected_id and device["name"] == "Gear A" and
                [p["name"] for p in device["ports"]] == ["Entry", "Exit"] and
                device["parameters"] == {"retained": 6, "gearRatio": 2.75}, "wrong settings")
        if name == "settings-scoped":
            require(devices[2]["id"] == "part" and devices[2]["name"] != "Gear A" and
                    [port["id"] for port in device["ports"]] == ["IN", "in"], "ambiguous name or port")
    if action in ("add", "clutch"):
        device = devices[-1]
        kind, owner = ("clutch", "box") if action == "clutch" else ("differential", "diff")
        require((device["id"], device["type"], device["component"]) == (selected, kind, owner), "wrong device")
        if action == "clutch":
            incoming, outgoing = (p["endpoint"] for p in device["ports"])
            require({("a", incoming), (outgoing, "b")} <= {(c["a"], c["b"]) for c in links}, "clutch bypass")
    if action == "split":
        require(shafts[0]["b"] == selected == shafts[1]["a"] and shafts[1]["b"] == "d", "wrong shaft split")
    if action == "halfshaft":
        require(shafts[-1]["id"] == selected == "wheelWire" and shafts[-1]["representation"] == "ideal"
                and len(links) == 1, "wrong wheel connection")
    if action == "remove":
        require((len(devices), len(links), len(shafts)) == {
            "remove-device": (3, 1, 0), "remove-shaft": (4, 2, 0), "remove-connection": (4, 1, 1)
        }[name], "removed wrong record kind")

    # Only allocator-generated IDs may differ in this fixture. Assign a unique token
    # to each new record, then substitute the same token on every reference to it.
    allocated = {}
    for group in (devices, ends, links, shafts, *(d["ports"] for d in devices)):
        for item in group:
            key = item["id"]
            if re.fullmatch(r"(?:device|port|endpoint|section|connection)_[0-9a-f]{32}", key):
                require(key not in allocated, "reused new ID")
                allocated[key] = key.split("_")[0] + "_" + str(len(allocated))
    normalized = dict(row, GraphSha256=None)
    for key, token in allocated.items():
        normalized["GraphJson"] = normalized["GraphJson"].replace('"' + key + '"', '"' + token + '"')
    normalized["SelectionId"] = allocated.get(selected, selected)
    return normalized


def compare(root):
    a, b = (read(root / f"{caller}.json") for caller in ("client", "panel"))
    names = {"empty", "sample", "standalone", "nested", "add", "ratios", "settings", "clutch", "halfshaft",
             "split", "remove-shaft", "remove-device", "remove-connection", "settings-scoped"}
    if set(a) != names or set(b) != names:
        raise ValueError("Incomplete draft evidence")
    pin = snapshot(root)["project.json"]
    hashes = {}
    for key in sorted(names):
        if validate(a[key], key, pin) != validate(b[key], key, pin):
            raise ValueError("Editor and client differ for " + key)
        if key not in ("empty", "sample", "ratios", "settings-scoped") and a[key]["InputGraphSha256"] != a["standalone"]["GraphSha256"]:
            raise ValueError("Unexpected input graph for " + key)
        hashes[key] = [r[key]["GraphSha256"] for r in (a, b)]
    save(root / "comparison.json", dict(project=pin, hashes=hashes))
    print("Matched", len(hashes), "draft receipts, graph identities and input files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "preserve", "compare"])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.folder)
    else:
        if read(args.folder / "before.json") != snapshot(args.folder):
            raise ValueError("Changed project, layout or input file")
        if args.mode == "compare":
            compare(args.folder)
