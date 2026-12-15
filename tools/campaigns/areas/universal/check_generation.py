"""Confirm a reviewed calibration remains usable only for unchanged physical inputs."""
import copy
import json
from pathlib import Path
import shutil
import sys

from check_neutral import refusal
from neutral import load_project, save_project
from neutral_generation import file_hash, verify, generate


def run(source, prepared, output):
    output.mkdir()
    root = prepared / "preparation.json"
    receipt = file_hash(root)
    approval = file_hash(prepared / "generation/review.json")
    pin = file_hash(source)
    project = load_project(source, pin)
    verify(source, pin, prepared, receipt, approval)
    header, *rows = project["locations"].splitlines()
    reordered = dict(project, occurrences=list(reversed(project["occurrences"])),
                     locations="\n".join([header, *reversed(rows)]) + "\n")
    changed = output / "reordered.json"
    same = save_project(reordered, changed)
    verify(changed, same["snapshot"], prepared, receipt, approval)

    bad = output / "rejected"
    def denied(example, snapshot, expected, review=approval, directory=prepared):
        refusal(lambda: generate(example, snapshot, directory, receipt, review, bad, None), expected)
        assert not bad.exists()

    denied(source, pin, "Review the current frame", review="0"*64)
    denied(source, "0"*64, "changed since import")
    for label in ("mass", "stiffness", "pickup", "pending", "property_review"):
        data = copy.deepcopy(project)
        body = data["properties"]["bodies"][0]
        if label == "mass":
            body["mass_kg"] *= 1.01
            body["density_kg_m3"] *= 1.01
            body["material"]["density_kg_m3"] *= 1.01
        elif label == "stiffness":
            body["material"]["young_pa"] *= .9
        elif label == "pickup":
            row = next(row for row in rows if row.startswith("FL.hub,"))
            name, x, y, z = row.split(",")
            data["locations"] = data["locations"].replace(row, ",".join([name, str(float(x)+.002), y, z]))
        elif label == "pending":
            data["repair"] = {"FL.hub": "Review moved pickup"}
        else:
            data["propertyRepair"] = {"frame": "Review replacement body"}
        path = output / (label + ".json")
        snapshot = save_project(data, path)["snapshot"]
        denied(path, snapshot, "Review stale" if label in ("pending", "property_review") else "Physical inputs changed")

    altered = output / "altered"
    shutil.copytree(prepared, altered)
    denied(source, pin, "Prepared project moved", directory=altered)
    path = altered / "definition.json"
    path.write_bytes(path.read_bytes() + b" ")
    denied(source, pin, "Staged inputs changed", directory=altered)
    verify(source, pin, prepared, receipt, approval)
    report = dict(project=pin, preparation=receipt, review=approval, reordered=True,
                  refused=["approval", "snapshot", "mass", "stiffness", "pickup", "pending", "property_review",
                           "moved_stage", "staged_definition"])
    (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PASS", report)


if __name__ == "__main__":
    run(*(Path(arg).resolve() for arg in sys.argv[1:]))
