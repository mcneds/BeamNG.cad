"""Reduce the two native refresh outputs against the original CAD fixture."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def summarize(project_path, original):
    project = read(project_path)
    inventory_path = Path(str(project_path) + ".inventory.json")
    inventory = read(inventory_path)
    if project["Anchors"] != inventory["anchors"] or inventory.pop("project_path") != str(project_path):
        raise ValueError("Inventory is bound to another project or anchor set")
    geometry, areas = {}, {}
    for component in inventory["components"]:
        saved = next(c for c in project["Components"] if c["Id"] == component["id"])
        root = Path(component.pop("geometry_directory"))
        if str(root) != saved["GeometryDirectory"] or component["geometry_status"] != "exported":
            raise ValueError("A tagged group was not refreshed")
        for name, digest in component["files_sha256"].items():
            if Path(name).name != name or sha((root / name).read_bytes()) != digest:
                raise ValueError("Changed geometry file: " + name)
        index = read(root / "geometry.json")
        if index["Meshes"] != component["bodies"] or index["Configuration"] != "Default":
            raise ValueError("Inventory and geometry metadata differ")
        if sorted(body["Id"] for body in index["Meshes"]) != sorted(saved["BodyIds"]):
            raise ValueError("Geometry has a different owner")
        for body, inventory_body in zip(index["Meshes"], component["bodies"]):
            if "SurfaceAreaM2" in body:
                areas[body["Id"]] = body.pop("SurfaceAreaM2")
                del inventory_body["SurfaceAreaM2"]
        geometry[component["id"]] = canonical(index)
        del component["files_sha256"]["geometry.json"]
    anchors = {a["Id"]: a for a in original["Anchors"]}
    for anchor in project["Anchors"]:
        if anchor["Position"] != anchors[anchor["Id"]]["Position"] or anchor["Status"] != "resolved":
            raise ValueError("Unresolved or incorrect native mount " + anchor["Name"])
    return dict(inputSha256=sha(Path(str(project_path) + ".bak").read_bytes()),
                projectSha256=sha(project_path.read_bytes()), inventorySha256=sha(inventory_path.read_bytes()),
                inventoryFactsSha256=canonical(inventory), geometryFacts=geometry, surfaceAreaM2=areas,
                anchorCount=len(project["Anchors"]), bodyCount=sum(len(c["bodies"]) for c in inventory["components"]),
                meshFiles={k: v for c in inventory["components"] for k, v in c["files_sha256"].items() if k.endswith(".stl")},
                projectId=project["Identity"]["id"])


def prepare_input(source, destination):
    project = read(source)
    names = {"FL halfshaft / CV axle", "Hood"}
    project["Components"] = [c for c in project["Components"] if c["Name"] in names]
    if {c["Name"] for c in project["Components"]} != names:
        raise ValueError("Both reference components are required")
    owners = {c["Id"] for c in project["Components"]}
    project["Anchors"] = [a for a in project["Anchors"] if a["ComponentId"] in owners]
    project["Connections"] = []
    for field in ("Driveline", "JointWorkspace", "VehicleCalibration"):
        project.pop(field, None)
    for anchor in project["Anchors"]:
        anchor["Position"] = [99, 99, 99]
    for component in project["Components"]:
        component["GeometryDirectory"] = None
    with destination.open("xb") as output:
        output.write(json.dumps(project, separators=(",", ":")).encode())


def reduce_run(run, source):
    pin = (run / "input.json").read_bytes()
    pinned, original = json.loads(pin), read(source)
    if not pinned["Anchors"] or any(a["Position"] != [99, 99, 99] for a in pinned["Anchors"]):
        raise ValueError("Expected deliberately stale mount positions")
    host = (run / "capture-host.log").read_text(encoding="utf-8-sig")
    external = run / "external-sta.txt"
    wrong_thread = (external.read_text().strip() == "wrong_thread" if external.exists() else
                    "External STA received the owning-thread blocker." in (run / "native.log").read_text(encoding="utf-16"))
    if "; STA; branch assembly " not in host or not wrong_thread:
        raise ValueError("Missing owning-thread check")
    api = summarize(run / "api-project.json", original)
    ui = summarize(run / "native-project.json", original)
    receipt = read(run / "api-receipt.json")
    if (receipt["ProjectId"] != api["projectId"] or receipt["InputProjectSha256"] != sha(pin)
            or receipt["ResultProjectSha256"] != api["projectSha256"] or receipt["InventorySha256"] != api["inventorySha256"]
            or sha(Path(receipt["Inventory"]).read_bytes()) != api["inventorySha256"] or receipt["Issues"]):
        raise ValueError("Native receipt could not be verified")
    build_path = Path(original["LastBuildReceipt"])
    build = read(build_path)
    for project_path in (run / "api-project.json", run / "native-project.json"):
        if read(project_path)["LastBuildReceipt"] != str(build_path):
            raise ValueError("Refresh changed the selected historical build")
    zip_hash = sha((build_path.parent / build["zip_file"]).read_bytes())
    if zip_hash != build["zip_sha256"]:
        raise ValueError("Historical package failed its own build receipt")
    return dict(historicalBuildSha256=sha(build_path.read_bytes()), historicalZipSha256=zip_hash,
                version=receipt["Version"], operation=receipt["Operation"], configuration=receipt["Configuration"],
                inputSha256=sha(pin), sourceFixtureSha256=sha(source.read_bytes()),
                assemblySha256=sha(Path(receipt["Document"]).read_bytes()), nativeRun=run.name, externalStaBlocker="wrong_thread",
                api=api, solidworks=ui, blockers=read(run / "blockers.json"))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    commands = args.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser("prepare", help="Create a disposable two-component fixture")
    prepare.add_argument("source", type=Path)
    prepare.add_argument("output", type=Path)
    compare = commands.add_parser("compare", help="Verify and reduce a completed native run")
    compare.add_argument("run", type=Path)
    compare.add_argument("source", type=Path)
    compare.add_argument("output", type=Path)
    options = args.parse_args()
    if options.action == "prepare":
        prepare_input(options.source, options.output)
    else:
        result = reduce_run(options.run.resolve(), options.source)
        options.output.write_bytes((json.dumps(result, indent=2) + "\n").encode())
