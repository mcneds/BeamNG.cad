"""Check the canonical project map, generated reference and packaged runtime files."""

import argparse
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from project_map import ROOT, load_project_map, render_markdown

APP = "beamng.cad/"
PIPELINE = APP + "FramePipeline/"
HARNESS = "dependencies/cad-calibration/Test Harness/"
WIZARD = "dependencies/cad-calibration/Vehicle Wizard/"
REFERENCE = HARNESS + "examples/4130-reference.json"
REPLAY = HARNESS + "frame_harness/replay.html"


def runtime_inventory(roles, root=ROOT):
    tree = ET.parse(root / APP / "RuntimeFiles.props")
    entries = [node.attrib["Include"].replace("\\", "/") for node in tree.iter("CadRuntimeFile")]
    registered = {APP + entry for entry in entries}
    errors = []
    if len(registered) != len(entries):
        errors.append("RuntimeFiles.props has duplicate entries.")

    expected = {
        path for path, role in roles.items()
        if role == "add-in" and path.startswith(PIPELINE) and (path.endswith((".py", ".json", ".lua"))
                or (path.startswith(PIPELINE + "game_ui/") and path.endswith(".js")))
    }
    errors += [f"Add this file to RuntimeFiles.props: {path}" for path in sorted(expected - registered)]
    errors += [f"Remove this untracked or source-only entry from RuntimeFiles.props: {path}"
               for path in sorted(registered - expected)]

    output = {path.removeprefix(APP) for path in expected}
    for asset, label in ((REFERENCE, "packaged reference"), (REPLAY, "replay template")):
        output.add("FramePipeline/calibration/" + asset.removeprefix("dependencies/cad-calibration/"))
        if roles.get(asset) != "add-in":
            errors.append(f"The {label} must be tracked and mapped as add-in: {asset}")
    for prefix, extensions in ((HARNESS + "frame_harness/", (".py", ".lua")),
                               (WIZARD + "vehicle_wizard/", (".py",))):
        output.update(
            "FramePipeline/calibration/" + path.removeprefix("dependencies/cad-calibration/")
            for path, role in roles.items()
            if role == "add-in" and path.startswith(prefix) and path.endswith(extensions)
        )
    return output, errors


def check_project(root, paths, output=None):
    project_map = load_project_map(root)
    roles = project_map.roles_for(paths)
    errors = [f"Register this path in project-map.json: {path}"
              for path, role in roles.items() if role is None]
    expected, runtime_errors = runtime_inventory(roles, root)
    errors += runtime_errors

    reference = root / "PROJECT_MAP.md"
    if not reference.is_file() or reference.read_bytes() != render_markdown(project_map).encode("utf-8"):
        errors.append("PROJECT_MAP.md is out of date; run python tools/generate-project-map.py.")

    if output is not None:
        sidecars = output / "FramePipeline"
        actual = {path.relative_to(output).as_posix() for path in sidecars.rglob("*") if path.is_file()}
        errors += [f"Missing packaged file: {path}" for path in sorted(expected - actual)]
        errors += [f"Unexpected packaged file: {path}" for path in sorted(actual - expected)]

    return roles, expected, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Compare against a fresh add-in build directory.")
    args = parser.parse_args()
    try:
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0")
        roles, expected, errors = check_project(ROOT, filter(None, paths), args.output)
    except (ValueError, OSError, ET.ParseError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Project map check failed: {error}\n")
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print(f"Project map covers {len(roles)} tracked paths and registers {len(expected)} add-in sidecars.")


if __name__ == "__main__":
    main()
