"""Rebuild a pinned vehicle with original input opens blocked and record the result."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"))
from vehicle_capture import build_vehicle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("snapshot")
    parser.add_argument("output", type=Path)
    parser.add_argument("--source-project", type=Path, required=True)
    parser.add_argument("--cgal")
    args = parser.parse_args()
    bundle = args.manifest.parent
    data = json.loads(args.manifest.read_bytes())
    project = json.loads((bundle / "project.json").read_bytes())
    roots = set(data["vehicleBindings"]["geometry"]) | set(data["vehicleBindings"]["external"])
    roots.update([args.source_project, Path(project["FrameBuildReceipt"]).parent])
    for key in ("SourceDocument", "TemplateDefinitionPath", "LastBuildReceipt", "PhysicsBuildReceipt"):
        if project.get(key):
            roots.add(project[key])
    blocked = {os.path.normcase(os.path.abspath(p)) for p in roots}
    guard = args.output.with_name(args.output.name + "-audit")
    guard.mkdir()
    (guard / "roots.json").write_text(json.dumps(sorted(blocked)), encoding="utf-8")
    (guard / "sitecustomize.py").write_text("from relocation_guard import install\ninstall()\n", encoding="utf-8")
    os.environ["BEAMNG_CAPTURE_AUDIT"] = str(guard.resolve())
    os.environ["PYTHONPATH"] = os.pathsep.join([str(guard.resolve()), str(Path(__file__).resolve().parent),
                                               os.environ.get("PYTHONPATH", "")])
    import relocation_guard
    relocation_guard.install()
    result = build_vehicle(args.manifest, args.snapshot, args.output, args.cgal)
    events = [json.loads(row) for f in guard.glob("*.jsonl") for row in f.read_text().splitlines()]
    denied = [value for event, value in events if event == "denied"]
    children = [value for event, value in events if event == "child"]
    wrappers = [cmd for cmd in children if "cgal-wrap.py" in cmd]
    started = [v for k, v in events if k == "started"]
    # On Windows the interpreter can also query OS information via a shell.
    # Retain every command for review. Each geometry worker must have installed the guard.
    if denied or sum(Path(v).name == "cgal-wrap.py" for v in started) != len(wrappers):
        raise ValueError("Original inputs were accessed or a worker lacked the relocation guard")
    report = dict(result, deniedInputLocations=len(blocked), attemptedOriginalReads=denied,
                  auditedProcesses=len(started), geometryWorkers=len(wrappers),
                  otherCommands=[c for c in children if c not in wrappers])
    (args.output / "relocation-check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
