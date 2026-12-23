"""Summarize absolute driving errors on the qualified build's recorded reserve suite."""
import csv
import hashlib
import io
import json
from pathlib import Path


def project(root):
    folder = root / "sealed-angular-20261201"
    score = folder / "reserve-errors.csv"
    decision = folder / "decision.json"
    if not score.is_file() or not decision.is_file():
        return None
    receipt = json.loads(decision.read_bytes())
    raw = score.read_bytes()
    if not receipt.get("qualified") or hashlib.sha256(raw).hexdigest() != receipt["reference_errors"]["sha256"]:
        return None
    protocol = json.loads((Path(__file__).resolve().parents[1] / "protocol.json").read_bytes())
    families = {case["id"]: case["family"] for case in protocol["cases"]}
    grouped = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if row["build"] == "candidate":
            key = row["mass_reference"], families[row["case"]], row["case"], row["signal"]
            grouped.setdefault(key, {})[row["repeat"]] = float(row["rms_error"]) <= float(row["tolerance"])
    result = {}
    for (reference, family, _, _), repeats in grouped.items():
        if set(repeats) != {"1", "2"}:
            return None
        counts = result.setdefault(reference, {}).setdefault(family, {"within": 0, "total": 0})
        counts["within"] += all(repeats.values())
        counts["total"] += 1
    events = receipt["events"]
    report = {"references": result, "launch": events["launch"]["records"]["candidate"],
              "brake": events["brake"]["records"]["candidate"]}
    steering = folder / "reserve-fixed-input.json"
    if steering.is_file():
        cases = json.loads(steering.read_bytes())["cases"]["step_left_6"]
        report["leftPath"] = {ref: cases[ref + "/lateral_m"]["trial"] for ref in result}
    return report
