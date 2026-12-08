"""Verify the saved native button and automation estimates against their pinned CAD input."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"))
from component_worker import estimate_component


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(project_path, pinned_path, target):
    project, pinned = read(project_path), read(pinned_path)
    reference = next(c for c in pinned["Components"] if c["Id"] == target)
    component = next(c for c in project["Components"] if c["Id"] == target)
    geometry = Path(component["GeometryDirectory"])
    receipt = read(geometry.parent / "receipt.json")
    estimate = Path(receipt["Estimate"])
    if (digest(Path(str(project_path) + ".bak")) != digest(pinned_path)
            or receipt["InputProjectSha256"] != digest(pinned_path) or receipt["ComponentId"] != target
            or receipt["ProjectId"] != pinned["Identity"]["id"] or receipt["Document"] != pinned["SourceDocument"]
            or receipt["Configuration"] != reference["Configuration"] or sorted(receipt["BodyIds"]) != sorted(reference["BodyIds"])
            or receipt["GeometrySha256"] != digest(geometry / "geometry.json") or receipt["EstimateSha256"] != digest(estimate)
            or estimate.parent != geometry.parent or Path(receipt["ReceiptPath"]) != geometry.parent / "receipt.json"):
        raise ValueError("Estimate receipt does not identify its input and retained output")
    if read(estimate) != estimate_component(project, target):
        raise ValueError("Saved estimate differs from replay")
    others = {c["Id"]: c.get("GeometryDirectory") for c in pinned["Components"] if c["Id"] != target}
    if any(c.get("GeometryDirectory") != others[c["Id"]] for c in project["Components"] if c["Id"] != target):
        raise ValueError("Estimate replaced another component's geometry")
    build = Path(project["LastBuildReceipt"])
    if str(build) != pinned["LastBuildReceipt"] or not build.is_file():
        raise ValueError("Historical build selection changed")
    return dict(operation=receipt["Operation"], version=receipt["Version"], inputSha256=digest(pinned_path),
                componentId=target, bodyIds=sorted(receipt["BodyIds"]), configuration=receipt["Configuration"],
                meshFiles={p.name: digest(p) for p in sorted(geometry.glob("*.stl"))}, estimateSha256=digest(estimate),
                result=read(estimate), historicalReceiptSha256=digest(build))


def reduce_run(run, negative):
    pin = run / "input.json"
    target = (run / "estimate-component.txt").read_text().strip()
    if (run / "native-project.json").read_bytes() != pin.read_bytes():
        raise ValueError("Blocked estimates changed the pinned input")
    successful = [p for p in (run / "exports").iterdir() if p.name != "scratch"]
    if len(successful) != 2 or not all((p / "receipt.json").is_file() for p in successful):
        raise ValueError("Unexpected retained export")
    scratch = run / "exports/scratch"
    if scratch.exists() and any(scratch.iterdir()):
        raise ValueError("Worker scratch remains")
    return dict(nativeRun=run.name, foreignGeometryRun=negative.name, api=inspect(run/"estimate-api.json",pin,target),
                solidworks=inspect(run/"estimate-ui.json",pin,target), blockers=read(run/"estimate-blockers.json"),
                workerBlockers=read(negative/"blockers.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "negative", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.write_bytes((json.dumps(reduce_run(args.run,args.negative), indent=2) + "\n").encode())
