"""Verify a frozen control/trial reserve batch against its archived recordings and native pairwise score."""
import hashlib
import json
import math
import re
from pathlib import Path

if __package__:
    from .score_channels import CORNERS, channels
else:
    from score_channels import CORNERS, channels


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def verified_json(path, expected_hash):
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == expected_hash, "SHA-256 mismatch")
    return json.loads(raw)


def metric_failure(row, limit, repeats):
    peaks = row["pairwise_peaks"]
    spread = row["sealed_repeat_peak"]
    check(isinstance(peaks, list) and len(peaks) == repeats ** 2, "Incomplete repeat pairings")
    check(all(type(x) in (int, float) and math.isfinite(x) and x >= 0
              for x in [*peaks, spread, limit, row["original_limit"]]), "Invalid peak or limit")
    check(row["original_limit"] == limit, "Score limit differs from frozen protocol")
    threshold = max(limit, spread)
    regression = min(peaks) > threshold
    check(row["repeatable_regression"] is regression, "Score verdict disagrees with scored peaks")
    if regression:
        return {"minimum_pairwise_peak": min(peaks), "threshold": threshold, "original_limit": limit}


def reserve_paths(root, plan=None):
    if plan is None:
        plan = json.loads((root / "reserve-plan.json").read_bytes())
    cases, repeats = plan["cases"], plan["repeats"]
    if not isinstance(cases, dict) or not cases or type(repeats) is not int or repeats < 1:
        raise ValueError("Expected named reserve cases and a positive repeat count")
    if any(not re.fullmatch(r"[a-zA-Z0-9_-]+", case) for case in cases):
        raise ValueError("Invalid case name in reserve plan")
    return [root / arm / f"{case}-{repeat}" / "parameters.json"
            for arm in ("control", "trial") for case in cases for repeat in range(1, repeats + 1)]


def decision(root, score_path, *, plan_sha256=None, score_sha256=None):
    """Only the native pairwise reserve gate is decided here. Other gates own their verdicts."""
    root = root.resolve()
    context = {}
    def result(status, path, reason, **details):
        return dict(gate="native_pairwise", status=status, evidence=str(path), reason=reason, **context, **details)

    path = root / "reserve-plan.json"
    try:
        raw = path.read_bytes()
        if plan_sha256 is not None:
            check(hashlib.sha256(raw).hexdigest() == plan_sha256, "Submitted plan hash differs")
        plan = json.loads(raw)
        paths = reserve_paths(root, plan)
        first_incomplete = None
        identities = {}
        for path in paths:
            folder = path.parent
            arm = folder.parent.name
            case, _, repeat = folder.name.rpartition("-")
            context = dict(arm=arm, case=case, repeat=int(repeat))
            try:
                params = json.loads(path.read_bytes())
                check(params["case"] == plan["cases"][case], "Case parameters differ from plan")
                path = folder / "session.json"
                session = json.loads(path.read_bytes())["session_id"]
                job = params["id"]
                check(all(isinstance(x, str) and x for x in (job, session)), "Missing job or session ID")
                check(job not in identities, "Duplicated job ID")
                path = folder / "completion.json"
                receipt = json.loads(path.read_bytes())
                check((job, session) == (receipt["job_id"], receipt["session_id"]), "Receipt identity mismatch")
                identities[job] = session
                if receipt["status"] == "failed":
                    return result("failed", path, receipt.get("reason") or "Native recording failed")
                check(receipt["status"] == "completed", "No terminal recording receipt")
                damage = receipt["damage"]
                check(all(type(damage[k]) is int and damage[k] >= 0 for k in ("beams","bars")), "Invalid damage counts")
                if any(damage.values()):
                    return result("failed", path, "Recorded vehicle damage", damage=damage)
            except (OSError, ValueError, TypeError, KeyError) as error:
                if first_incomplete is None:
                    first_incomplete = result("incomplete", path, str(error))
        if first_incomplete:
            return first_incomplete

        context = {}
        path = score_path
        score = verified_json(path, score_sha256) if score_sha256 is not None else json.loads(path.read_bytes())
        check(score["input_plan_sha256"] == hashlib.sha256(raw).hexdigest(), "Score belongs to another plan")
        check(Path(score["native_root"]).resolve() == root, "Score belongs to another run")
        check(score["cases"].keys() == plan["cases"].keys(), "Scored cases differ from plan")
        limits = {}
        for arm in ("control", "trial"):
            path = root / arm / "reference.json"
            meta = json.loads(path.read_bytes())
            for key in ("archive_sha256", "protocol_sha256", "manifest_sha256", "recorder_sha256"):
                expected_hash = plan.get(f"{arm}_{key}", plan.get(key))
                check(isinstance(expected_hash, str) and re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
                      and meta[key] == expected_hash, f"{arm} {key} differs from frozen plan")
            path = root / arm / "protocol.json"
            policy = verified_json(path, plan[f"{arm}_protocol_sha256"])
            check({c["id"]: c for c in policy["cases"]} == plan["cases"], "Protocol cases differ from plan")
            if arm == "control":
                limits = policy["tolerances"]
            else:
                check(policy["tolerances"] == limits, "Trial tolerances differ from control")

        first_regression = None
        for case, spec in plan["cases"].items():
            path = score_path
            context = dict(case=case)
            scored = score["cases"][case]
            for arm, label in (("control", "sealed"), ("trial", "candidate")):
                path = score_path
                hashes = scored["recording_hashes"][label]
                check(isinstance(hashes, list) and len(hashes) == plan["repeats"], "Incomplete recording hash list")
                for repeat, digest in enumerate(hashes, 1):
                    folder = root / arm / f"{case}-{repeat}"
                    path = folder / "drive.json"
                    trace = verified_json(path, digest)
                    job = json.loads((folder / "parameters.json").read_bytes())["id"]
                    check((trace["id"],trace["session"]) == (job,identities[job]), "Scored trace identity mismatch")
            path = score_path
            expected = channels(spec["family"])
            check(set(scored["native_pairwise"]) == set(expected), "Scored channels differ from maneuver family")
            for metric in expected:
                context = dict(case=case, metric=metric)
                key = metric[3:] if metric[:2] in CORNERS else metric
                failure = metric_failure(scored["native_pairwise"][metric], limits[key], plan["repeats"])
                if failure and first_regression is None:
                    first_regression = result("failed", path, "Repeatable native regression", **failure)
        context = {}
        return first_regression or result("passed", score_path, "All planned native pairwise gates passed",
                                          recordings=len(paths))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
        return result("incomplete", path, str(error))
