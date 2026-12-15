"""Compare Check graph against the independent client using the existing RWD test layout."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_driveline import fixed_axis_graph


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def prepare(root):
    root.mkdir()
    source = root / "example.SLDASM"
    source.write_bytes(b"Managed assembly")
    profile = ET.Element("BeamNGCadSettings", version="2")
    for key, value in dict(FrameOutput=root / "builds", CalibrationPythonExecutable=sys.executable,
                           CgalPythonExecutable=sys.executable).items():
        ET.SubElement(profile, key).text = str(value)
    ET.ElementTree(profile).write(root / "settings.xml", encoding="utf-8")
    for case in ("explicit", "generated", "disconnected", "invalid", "missing", "wrongconfiguration", "foreign", "reassigned", "unassigned", "stalecad", "stalejoint", "jointissue", "clutch"):
        graph = fixed_axis_graph("rwd", with_clutch=case != "clutch")
        for device in graph["devices"]:
            device["parameters"] = [{"Key": k, "Value": v} for k, v in device["parameters"].items()]
        owners = {e["component"]: e["component"] for e in graph["endpoints"]}
        owners.update({s["component"]: "drive_shaft" for s in graph["shafts"]})
        anchors = []
        if case in ("generated", "disconnected", "invalid", "reassigned", "unassigned", "stalecad", "stalejoint", "jointissue"):
            for name, x in (("centre", .25), ("axis", .75)):
                anchors.append(dict(Id=name, ComponentId="motor", GeneratedSource="joint_inference", GeometryHash="1"*64,
                                    Offset=[0, 0, 0], LocalPosition=[x, 0, 0], Position=[0, 0, 0], Status="resolved"))
            graph["endpoints"][0].update(anchor="centre", axis_anchor="axis")
            if case == "disconnected":
                graph["connections"].pop()
            if case == "invalid":
                anchors[0]["Offset"] = []
        groups = [dict(Id=k, Name=k, MvpRole=v, Configuration="Default") for k, v in sorted(owners.items())]
        if case == "wrongconfiguration":
            groups[0]["Configuration"] = "Other"
        motor = next(item for item in groups if item["Id"] == "motor")
        workspace = dict(Mode="authored")
        if anchors:
            workspace.update(Joints=[dict(Id="drive", Status="approved", Parent="motor", Child=next(g["Id"] for g in groups if g["Id"] != "motor"),
                                          SourceHash="1"*64)],
                             Bindings=[dict(Request=a["Id"], ComponentId="motor", AnchorId=a["Id"], Point="anchor",
                                            Status="resolved", JointId="drive", GeneratedSource="joint_inference")
                                       for a in anchors])
        if case == "foreign":
            motor.update(CadSourceDocument=str(root / "other.SLDASM"), Selections=[dict(Kind="component",Reference="AQ==")])
        if case in ("reassigned", "unassigned"):
            anchors[0].update(GeneratedSource=None, GeometryHash=None, BodyReferences=[], References=["Aw=="],
                              CoordinateSpace="assembly" if case == "unassigned" else "component",
                              ComponentReference=None if case == "unassigned" else "AQ==")
            motor["Selections"] = [] if case == "unassigned" else [dict(Kind="component", Reference="Ag==")]
        if case == "stalecad":
            anchors[0].update(GeneratedSource="auto_connect", GeometryHash="2"*64)
            export = root / "changed-export"
            export.mkdir()
            (export / "geometry.json").write_text(json.dumps(dict(SourceDocument=str(source), Meshes=[])))
            motor.update(CadSourceDocument=str(source), GeometryDirectory=str(export))
        if case == "jointissue":
            workspace["Joints"][0]["Issue"] = "Native mate contains no resolved owned geometry"
        if case == "stalejoint":
            workspace["Joints"][0]["SourceHash"] = "2"*64
        project = dict(Version=4, SourceDocument=str(source), Components=groups, Anchors=anchors,
                       Identity=dict(id="11223344556677889900aabbccddeeff", namespace="graph_11223344"),
                       JointWorkspace=workspace, Driveline=None if case == "missing" else graph)
        (root / (case + ".json")).write_text(json.dumps(project, indent=2), encoding="utf-8")


def normalized(graph):
    for d in graph["devices"]:
        d["parameters"] = {p["Key"]: p["Value"] for p in d["parameters"]}
    for link in graph["connections"]:
        link.setdefault("travel", 0)
    for row in graph["connections"] + graph["shafts"]:
        row.setdefault("name", row["id"])
    return json.dumps(graph, separators=(",", ":"), sort_keys=True).encode()


def compare(root):
    reports = set()
    evidence = {}
    expected = {
        ("motor", 1, "engagement", ()), ("engagement", 1, "variable", ()),
        ("variable", 1, "reduction", ()), ("reduction", 1, "final", ()),
        ("final", 1, "wheel_RL", ("drive_wheel_RL_input1",)),
        ("final", 2, "wheel_RR", ("drive_wheel_RR_input1",)),
    }
    for case in ("explicit", "generated"):
        original = root / (case + ".json")
        saved = root / (case + "-saved.json")
        graph = normalized(read(original)["Driveline"])
        if graph != normalized(read(saved)["Driveline"]):
            raise ValueError("The saved graph changed")
        if case == "generated":
            for file in ("generated-backup.json", "generated-button-backup.json"):
                if sha(root / file) != sha(original):
                    raise ValueError("Missing or incorrect backup")
            if {a["Id"]: a["Position"] for a in read(saved)["Anchors"]} != {
                    "centre": [.25, 0, 0], "axis": [.75, 0, 0]}:
                raise ValueError("Expected refreshed points in metres")
        elif sha(original) != sha(saved):
            raise ValueError("Unexpected project write without referenced anchors")
        for caller in ("button", "client"):
            receipt = read(root / (case + "-" + caller + ".json"))
            report = Path(receipt["ReportPath"])
            if report.parent != root / "builds" or report in reports:
                raise ValueError("Expected an independent report in the fixture directory")
            reports.add(report)
            data = read(report)
            paths = {(r["source"], r["port"], r["target"], tuple(r["shafts"])) for r in data["routes"]}
            if (data["status"], data["device_count"], data["shaft_count"], len(data["routes"]), paths) != (
                    "passed", 7, 2, 6, expected):
                raise ValueError("Unexpected torque routes or counts")
            expected_row = dict(Version=1, Operation="driveline.checkGraph", ProjectId=read(original)["Identity"]["id"],
                                VehicleNamespace="graph_11223344", Document=str(root / "example.SLDASM"),
                                Configuration="Default", UpdateStamp=0, InputProjectSha256=sha(original),
                                SavedProjectSha256=sha(saved), GraphSha256=hashlib.sha256(graph).hexdigest(),
                                RefreshedAnchorIds=["axis", "centre"] if case == "generated" else [],
                                ReportPath=str(report), ReportSha256=sha(report), DeviceCount=7, ShaftCount=2,
                                RouteCount=6, CleanupPending=[])
            if json.dumps(receipt, sort_keys=True) != json.dumps(expected_row, sort_keys=True):
                raise ValueError("Receipt does not describe the checked files for " + case + " " + caller)
            hashes = {k: v for k, v in receipt.items() if k.endswith("Sha256")}
            if evidence.setdefault(case, hashes) != hashes:
                raise ValueError("Approval or report differs between callers")
    if {p for p in (root / "builds").rglob("*") if p.is_file()} != reports:
        raise ValueError("Unexpected output after a check or refusal")
    (root / "comparison.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print("Verified both project and report pairs, all six torque routes and refreshed positions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "compare"])
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    (prepare if args.mode == "prepare" else compare)(args.root.resolve())
