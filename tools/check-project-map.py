"""Check the AGENTS.md path map and the add-in's copied runtime files."""

import argparse
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
APP = "beamng.cad/"
PIPELINE = APP + "FramePipeline/"
HARNESS = "dependencies/cad-calibration/Test Harness/"
WIZARD = "dependencies/cad-calibration/Vehicle Wizard/"
REFERENCE = HARNESS + "examples/4130-reference.json"
ROLES = {"add-in", "handbook", "test", "build"}


def mapped_roles(paths):
    instructions = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    _, start, rest = instructions.partition("<!-- project-map:start -->")
    table, end, _ = rest.partition("<!-- project-map:end -->")
    if not start or not end:
        raise ValueError("AGENTS.md is missing the marked Project map table.")

    rules = {}
    for line in table.splitlines():
        if not line.startswith("| \x60"):
            continue
        match = re.fullmatch(r"\| \x60([^\x60]+)\x60 \| ([a-z-]+) \| .+ \|", line)
        if not match:
            raise ValueError(f"Invalid Project map row: {line}")
        path, role = match.groups()
        if path in rules or role not in ROLES:
            raise ValueError(f"Duplicate path or unknown role in Project map: {path}")
        rules[path] = role

    longest_first = sorted(rules, key=len, reverse=True)
    return {
        path: next(
            (rules[rule] for rule in longest_first
             if path == rule or (rule.endswith("/") and path.startswith(rule))),
            None,
        )
        for path in paths
    }


def runtime_inventory(roles):
    tree = ET.parse(ROOT / APP / "RuntimeFiles.props")
    entries = [node.attrib["Include"].replace("\\", "/") for node in tree.iter("CadRuntimeFile")]
    registered = {APP + entry for entry in entries}
    errors = []
    if len(registered) != len(entries):
        errors.append("RuntimeFiles.props has duplicate entries.")

    expected = {
        path for path, role in roles.items()
        if role == "add-in" and path.startswith(PIPELINE) and path.endswith((".py", ".json", ".lua"))
    }
    errors += [f"Add this file to RuntimeFiles.props: {path}" for path in sorted(expected - registered)]
    errors += [f"Remove this untracked or source-only entry from RuntimeFiles.props: {path}"
               for path in sorted(registered - expected)]

    output = {path.removeprefix(APP) for path in expected}
    output.add("FramePipeline/calibration/Test Harness/examples/4130-reference.json")
    if roles.get(REFERENCE) != "add-in":
        errors.append(f"The packaged reference must be tracked and mapped as add-in: {REFERENCE}")
    for prefix, extensions in ((HARNESS + "frame_harness/", (".py", ".lua")),
                               (WIZARD + "vehicle_wizard/", (".py",))):
        output.update(
            "FramePipeline/calibration/" + path.removeprefix("dependencies/cad-calibration/")
            for path, role in roles.items()
            if role == "add-in" and path.startswith(prefix) and path.endswith(extensions)
        )
    return output, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Compare against a fresh add-in build directory.")
    args = parser.parse_args()
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0")
    roles = mapped_roles(filter(None, paths))
    errors = [f"Register this path in the AGENTS.md Project map: {path}"
              for path, role in roles.items() if role is None]
    expected, runtime_errors = runtime_inventory(roles)
    errors += runtime_errors

    if args.output is not None:
        sidecars = args.output / "FramePipeline"
        actual = {path.relative_to(args.output).as_posix() for path in sidecars.rglob("*") if path.is_file()}
        errors += [f"Missing packaged file: {path}" for path in sorted(expected - actual)]
        errors += [f"Unexpected packaged file: {path}" for path in sorted(actual - expected)]

    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print(f"Project map covers {len(roles)} tracked paths and registers {len(expected)} add-in sidecars.")


if __name__ == "__main__":
    main()
