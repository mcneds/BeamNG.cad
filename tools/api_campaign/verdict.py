"""Evaluate the archived machine results used in the API campaign dashboard."""
import hashlib
import json
import math
import re


def same_fields(actual, expected, fields):
    return all(actual[field] == expected[field] for field in fields)


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def portable(evidence, receipt):
    required = {"relocation", "pinned identity", "unsupported version", "path escape", "changed bytes",
                "failed publication", "missing input", "existing project load without rewrite"}
    return (receipt["fixture"] == evidence["fixture"] == "capture-v1"
            and digest(receipt["snapshot"]) and receipt["snapshot"] == evidence["snapshot"]
            and receipt["artifacts"] == evidence["verifiedArtifacts"] == 3
            and set(receipt["readers"]) == {"add-in DLL", "Python CLI"}
            and required <= set(receipt["passed"]) and set(evidence["checks"]) <= set(receipt["passed"]))


def identity(evidence, receipt):
    records = receipt["recordings"]
    if len(records) != 2 or len(evidence["recordings"]) != 2:
        return False
    for run, row in zip(records, evidence["recordings"]):
        observed, spawn = run["observed"], run["spawned"]
        if not (run["recordingCompleted"] is True and observed == row["observed"] and spawn == row["spawned"]
                and digest(run["requestedRevision"]) and run["requestedRevision"] == row["revision"] == observed["revision"]
                and positive(observed["vehicleId"]) and observed["vehicleId"] == spawn["vehicleId"]
                and spawn["model"] == row["model"] and spawn["job_id"] and spawn["session_id"]
                and run["snapshot"] == row["snapshot"] and digest(row["telemetrySha256"])
                and run["telemetrySha256"] == row["telemetrySha256"]):
            return False
    a, b = records
    negative, completion, summary = receipt["mismatch"], receipt["completion"], evidence["mismatch"]
    return (a["requestedRevision"] != b["requestedRevision"] and a["snapshot"] == b["snapshot"]
            and a["spawned"]["model"] == b["spawned"]["model"] == negative["spawned"]["model"]
            and a["observed"]["effectiveRatio"] != b["observed"]["effectiveRatio"]
            and negative["rejected"] is True and same_fields(negative, summary, ("stagedRevision", "requestedRevision", "observed", "spawned"))
            and digest(negative["requestedRevision"]) and negative["requestedRevision"] != negative["stagedRevision"]
            and negative["observed"]["revision"] == negative["stagedRevision"]
            and any(same_fields(negative["observed"], run["observed"], ("revision", "deviceId", "runtimeDevice", "effectiveRatio")) for run in records)
            and negative["observed"]["vehicleId"] == negative["spawned"]["vehicleId"]
            and same_fields(negative["spawned"], completion, ("job_id", "session_id"))
            and negative["observed"] == completion["api_observed"] and completion["status"] == summary["status"] == "failed"
            and completion["samples"] == summary["samples"] == 0
            and completion["reason"] == summary["reason"] == "Loaded vehicle revision or effective ratio differs from request")


def sweep(evidence, receipt):
    rows = receipt["recordings"]
    if len(rows) != 3 or len(evidence["recordings"]) != 3:
        return False
    for row, summary in zip(rows, evidence["recordings"]):
        if not (same_fields(row, summary, row.keys() - {"packageRun", "recordingRun"})
                and summary["recordingCompleted"] is True and positive(row["requestedRatio"])
                and row["compiledRatio"] == row["observedRatio"]
                and all(digest(row[k]) for k in ("revision", "telemetrySha256", "zipSha256"))
                and row["samples"] >= 10 and positive(row["vehicleId"]) and positive(row["lastSampleSeconds"])):
            return False
    return (same_fields(receipt, evidence, ("snapshot", "frameReceiptSha256"))
            and all(digest(receipt[k]) for k in ("snapshot", "frameReceiptSha256"))
            and all(len({row[k] for row in rows}) == 3 for k in ("revision", "job", "requestedRatio"))
            and all(len({row[k] for row in rows}) == 1 for k in ("model", "scenario", "deviceId")))


def matches_builds(root, gate, receipt):
    for row in receipt["recordings"]:
        revision = row.get("requestedRevision") if gate["id"] == "runtime-identity" else row["revision"]
        if not digest(revision):
            return False
        raw = (root / "receipts" / "builds" / (revision + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != gate["buildReceipts"][revision]:
            return False
        build = json.loads(raw)
        if (build["revision"] != revision or build["zipSha256"] != row["zipSha256"]
                or not positive(build["requestedRatio"]) or abs(build["effectiveRatio"]) != build["requestedRatio"]):
            return False
        if gate["id"] == "runtime-identity":
            if (build["snapshot"] != row["snapshot"]
                    or not same_fields(build, row["observed"], ("deviceId", "runtimeDevice", "effectiveRatio"))):
                return False
        elif (build["snapshot"] != receipt["snapshot"] or build["effectiveRatio"] != row["compiledRatio"]
              or not same_fields(build, row, ("deviceId", "requestedRatio"))
              # Older sweep receipts used one name for the reviewed reduction.
              or row.get("runtimeDevice", row["deviceId"]) != build["runtimeDevice"]):
            return False
    return True


CHECKERS = {"portable-contract": portable, "runtime-identity": identity, "recorded-sweep": sweep}


def verdict(root, gate, evidence):
    # A claim of failure always wins over a top-level approval. Existing manual checklists are prose.
    checks = evidence.get("checks")
    if (evidence.get("decision") != "passed" or not isinstance(checks, list) or not checks
            or not all(isinstance(item, str) and item.strip() for item in checks)):
        return "failed"
    checker = CHECKERS.get(gate["id"])
    if checker is None:
        return "reviewed"
    try:
        raw = (root / "receipts" / (gate["id"] + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != gate["receiptSha256"]:
            return "failed"
        receipt = json.loads(raw)
        if gate["id"] in ("runtime-identity", "recorded-sweep") and not matches_builds(root, gate, receipt):
            return "failed"
        return "verified" if checker(evidence, receipt) else "failed"
    except (OSError, KeyError, TypeError, ValueError, UnicodeError):
        return "failed"
