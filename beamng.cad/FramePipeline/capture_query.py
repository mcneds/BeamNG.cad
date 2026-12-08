"""Inspect attributes or export exact body meshes from a pinned, resolved CAD capture."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

import capture_manifest as capture
from capture_validation import validate_geometry


class Inventory:
    def __init__(self, path, snapshot):
        raw, self.snapshot, files = capture.load_manifest(path, snapshot)
        self.root = Path(path).resolve().parent
        self.manifest = json.loads(raw)
        self.files = {entry["path"]: entry for entry in files}

    def read(self, name):
        entry = self.files.get(name)
        if entry is None:
            capture.fail("missing_binding", name)
        data = capture.artifact(self.root, name).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            capture.fail("changed_artifact", name)
        return data


def query(path, snapshot, attribute=None, component=None, body=None, output=None):
    source = Inventory(path, snapshot)
    if source.manifest.get("development") is not None:
        from capture_validation import validate_structure
        validate_structure(path, snapshot)
    project = capture.project_record(source.read("project.json"), source.manifest["projectId"], "project.json")
    config = source.manifest["configuration"]
    context = dict(snapshot=source.snapshot, configuration=config, document=project["SourceDocument"],
                   projectId=source.manifest["projectId"])
    def blocker(target):
        error = capture.CaptureError("missing_binding", target, "Resolve the selection in this assembly configuration and publish a new capture")
        error.diagnostic.update(context, componentId=component, bodyId=body)
        raise error

    components = project["Components"]
    if attribute:
        if component or body or output:
            raise ValueError("Select an attribute or a geometry export")
        if attribute == "templates":
            value = {"templates": project.get("MvpTemplates"), "definition": project.get("TemplateDefinitionPath")}
        elif attribute == "component-types":
            value = [{k: c.get(k) for k in ("Id", "Name", "Template", "MvpRole", "Representation")} for c in components]
            for record, component_data in zip(value, components):
                if component_data.get("Brake"):
                    record["Brake"] = component_data["Brake"]
        elif attribute == "seat-camera":
            value = {"enabled": bool(project.get("SeatCamera")), "settings": project.get("SeatCamera")}
        elif attribute == "attachments":
            value = {"connections": project.get("Connections", []), "anchors": project.get("Anchors", []),
                     "components": [{k: c[k] for k in ("Id","FrameAttachment","WeldSeams","WeldReviewFingerprint") if k in c}
                                    for c in components]}
            if project.get("LimitStraps"):
                value["limitStraps"] = project["LimitStraps"]
        elif attribute == "joints":
            value = project.get("JointWorkspace")
        elif attribute == "driveline":
            value = project.get("Driveline")
            if value is None and "definition.json" in source.files:
                definition = json.loads(source.read("definition.json"))
                value = {k: definition[k] for k in ("shafts","fixed_shafts","halfshafts","parameters","templates") if k in definition}
        else:
            raise ValueError("Unknown project attribute")
        if value is None:
            blocker(attribute)
        return dict(context, attribute=attribute, value=value)

    selected = [c for c in components if c["Id"] == component]
    if len(selected) != 1:
        blocker(component or "component ID")
    selected, = selected
    expected = selected.get("BodyIds") or []
    if body and body not in expected:
        blocker(body)
    group = source.manifest["vehicleBindings"]["geometry"].get(selected.get("GeometryDirectory"))
    if not group or not expected:
        blocker(component)
    index = json.loads(source.read(group + "/geometry.json"))
    validate_geometry(index, config, group + "/geometry.json", owner=selected,
                      document=selected.get("CadSourceDocument") or project["SourceDocument"],
                      assignment_id=component, expected_bodies=expected)
    wanted = {body} if body else set(expected)
    meshes = [mesh for mesh in index["Meshes"] if mesh["Id"] in wanted]
    if (index.get("Configuration") != config or len(meshes) != len(wanted)
            or {m["Id"] for m in meshes} != wanted):
        blocker(body or component)
    selected_files = []
    for mesh in meshes:
        name = mesh["File"]
        if Path(name).name != name or name.casefold() == "selection.json":
            raise ValueError("Invalid mesh filename")
        selected_files.append((mesh, name, group + "/" + name))
    if any(key not in source.files for _, _, key in selected_files):
        blocker(body or component)
    if len({name.casefold() for _, name, _ in selected_files}) != len(selected_files):
        blocker(body or component)
    result = dict(context, component=selected, bodyId=body, units=index["Units"], frame=index["CoordinateSystem"],
                  bodies=[dict(metadata=m, file=n, sha256=source.files[key]["sha256"]) for m,n,key in selected_files])
    if output is None:
        for _, _, key in selected_files:
            source.read(key)
        return result
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a fresh selection output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "selection"
        staging.mkdir()
        for _, name, key in selected_files:
            (staging / name).write_bytes(source.read(key))
        (staging / "selection.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        os.rename(staging, output)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--snapshot", required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--attribute", choices=["templates","attachments","component-types","seat-camera","joints","driveline"])
    choice.add_argument("--component")
    parser.add_argument("--body")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(query(args.manifest, args.snapshot, args.attribute, args.component, args.body, args.output)))
    except capture.CaptureError as exc:
        print(json.dumps(exc.diagnostic))
        raise SystemExit(1)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}))
        raise SystemExit(2)
