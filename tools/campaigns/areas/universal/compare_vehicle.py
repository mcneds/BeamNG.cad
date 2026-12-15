"""Compare a reconstructed package with an independently checked producer control."""
from collections import Counter
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

from check_neutral import benchmark
from vehicle_revisions import load_baseline


def compare(actual, reference):
    changes = Counter()
    first = {}
    maximum = {}
    def walk(a, b, path):
        if isinstance(a, dict) and isinstance(b,dict):
            for key in sorted(a.keys() | b.keys()):
                if key not in a or key not in b:
                    mismatch(path+[key], str(type(a.get(key))), str(type(b.get(key))), 0)
                else:
                    walk(a[key], b[key], path+[key])
        elif isinstance(a, list) and isinstance(b,list):
            if len(a) != len(b):
                mismatch(path+["length"], len(a), len(b), 0)
            for index, (x,y) in enumerate(zip(a,b)):
                walk(x,y,path+[str(index)])
        elif type(a) in (int, float) and type(b) in (int, float):
            limit = 0 if "template_definition" in path or int in (type(a),type(b)) else max(1e-15, abs(b)*1e-12)
            if not math.isfinite(a) or not math.isfinite(b) or abs(a-b) > limit:
                mismatch(path,a,b,limit)
        elif type(a) != type(b) or a != b:
            mismatch(path,a,b,0)

    def mismatch(path,a,b,limit):
        field = "/".join(path[:3 if path[0]=="parts" else 2])
        changes[field] += 1
        first.setdefault(field, dict(path="/".join(path), observed=a, expected=b, limit=limit))
        if isinstance(a,(float,int)) and isinstance(b,(float,int)):
            maximum[field] = max(maximum.get(field,0), abs(a-b))

    walk(actual,reference,[])
    return dict(differences=changes,first=first,max_abs=maximum)


def run(candidate, baseline, output):
    snapshots = []
    for path in (candidate, baseline):
        record, _, contents, snapshot = load_baseline(path / "static_frame_build.json")
        with ZipFile(path / record["zip_file"]) as archive:
            if len(contents) != len(archive.namelist()):
                raise ValueError("Duplicate package entry")
        if record["physics_sha256"] != snapshot["sha256"]:
            raise ValueError("Physical snapshot disagrees with the vehicle receipt")
        snapshots.append(snapshot)
    values = [item["value"] for item in snapshots]
    for value in values:
        contract = value["contract"]
        contract["template_definition"].pop("declaration_source", None)
        contract["vehicle_template_selection"].sort(key=lambda entry:entry["Category"])
    report = compare(*values)
    report.update(candidate_sha256=snapshots[0]["sha256"], control_sha256=snapshots[1]["sha256"])
    summaries = [benchmark.packaged_summary(folder) for folder in (candidate, baseline)]
    entries = [row["files"] for row in summaries]
    for label, row in zip(("candidate", "control"), summaries):
        report[label] = {key: val for key, val in row.items() if key != "files"}
        report[label]["entry_count"] = len(row["files"])
    report["differing_entries"] = sorted(k for k in entries[0].keys() | entries[1].keys()
                                         if entries[0].get(k) != entries[1].get(k))
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)
    print(report["differences"])
    print(next(iter(report["first"].values()), None))
    print(report["differing_entries"])
    return int(bool(report["differences"] or report["differing_entries"]))


if __name__ == "__main__":
    sys.exit(run(*map(Path, sys.argv[1:])))
