"""Publish a compact Mochi campaign snapshot independently of native verification."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
import knowledge
import accuracy
import campaign_work

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import campaign


ROOT = Path(__file__).resolve().parents[3] / "artifacts/mochi-driving-campaign"
ENDPOINT = "https://mochi.mcneds.dev/api/publish"
REPORT_LIMIT = 96_000


class FixedEndpoint(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def stamp(path):
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")


def prose(value):
    # Checkpoints also contain command lines, archive hashes and workstation paths.
    if not isinstance(value, str) or knowledge.PRIVATE_PATH.search(value) or re.search(r"[\x00-\x1f]", value):
        return ""
    # Preserve ratios and known paired terms without opening up arbitrary path fragments.
    if "/" in re.sub(r"(?<=\d)/(?=\d)|\b(?:wheel/upright|upper/lower)\b", "", value):
        return ""
    return value.strip()[:500]


def title(folder):
    name = re.sub(r"-\d{8}(?:-\d{6})?$", "", folder.name)
    return re.sub(r"[^a-zA-Z0-9 ]", " ", name).strip().capitalize()[:100] or "Campaign trial"


def first_text(data, *keys):
    return next((value for key in keys if (value := prose(data.get(key)))), "")


def metric_name(value):
    return prose(value).replace("_", " ")


def score(path):
    data = campaign.read(path)
    if not isinstance(data.get("passes_listed_checks"), bool):
        return None
    failures = []
    for row in data["failed_checks"]:
        case, metric, *values = row
        measurement = len(values) == 2 and all(type(v) in (float, int) and math.isfinite(v) for v in values)
        failure = {"case": metric_name(case), "metric": metric_name(metric)}
        if measurement:
            failure.update(observed=values[0], limit=values[1])
        else:
            failure["reason"] = " ".join(metric_name(v) for v in values)
        failures.append(failure)
    gains = {}
    for direction in ("left", "right"):
        value = data.get("path", {}).get(f"step_{direction}_6", {}).get("cad", {}).get("conservative_gain_m")
        if type(value) in (int, float) and math.isfinite(value):
            gains[direction] = round(1000 * value, 2)
    return {"title": title(path.parent), "at": stamp(path), "passed": data["passes_listed_checks"],
            "recordings": data.get("verified_completed_recordings"), "failures": failures,
            "gains": gains, "disposition": "", "next": ""}


def recent(paths):
    return sorted(paths, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)


def build(root, checkpoint=None):
    if not root.is_dir():
        raise ValueError("Campaign evidence directory unavailable")
    checkpoints = recent(root.glob("*/*checkpoint*.json")) if checkpoint is None else [checkpoint]
    activity = None
    history = {}
    for path in recent(root.glob("*/*driving-decision.json"))[:30]:
        trial = score(path)
        if trial:
            target = campaign.optional(path.with_name("target.json"))
            trial["next"] = first_text(target, "next_check")
            history[path.resolve()] = trial

    def observe(source, stage, *, folder=None, detail="", next_step="", recorded=None, planned=None):
        nonlocal activity
        candidate = {"title": title(folder or source.parent), "at": stamp(source), "stage": stage,
                     "detail": detail, "next": next_step, "recorded": recorded, "planned": planned}
        if activity is None or candidate["at"] >= activity["at"]:
            activity = candidate

    jobs = []
    baseline = None
    if checkpoints:
        view = campaign.resume(checkpoints[0], None)
        cp = Path(view["checkpoint"])
        raw = campaign.read(cp)
        if first_text(view, "status").startswith("Accepted build retained."):
            baseline = {"decision": "Accepted build retained", "at": stamp(cp)}
        next_step = first_text(view, "next_action", "next_check", "next_decision", "next", "next_measurement")
        for item in raw.get("decisions") or []:
            if not isinstance(item, dict):
                continue
            for ref in item.get("evidence") or []:
                if isinstance(ref, str) and (trial := history.get((cp.parent / ref).resolve())):
                    trial["disposition"] = prose(item.get("disposition"))
        for key in ("active_jobs", "active_campaign_jobs", "live_jobs", "active"):
            items = view.get(key)
            for job in items if isinstance(items, list) else [items]:
                if isinstance(job, dict) and isinstance(job.get("root"), str):
                    output = (cp.parent / job["output"]).resolve() if isinstance(job.get("output"), str) else None
                    jobs.append((cp, Path(job["root"]), output, output.parent if output else cp.parent))
        if not jobs or any(output not in history for _, _, output, _ in jobs):
            observe(cp, "Checkpoint", detail=first_text(view, "status", "disposition", "decision", "gate", "active_gate"),
                    next_step=next_step)

    for pattern, stage in (("*/target.json", "Target recorded"), ("*/freeze.json", "Candidate frozen")):
        paths = recent(root.glob(pattern))
        if paths:
            target = campaign.optional(paths[0].with_name("target.json"))
            observe(paths[0], stage, detail=first_text(target, "target"), next_step=first_text(target, "next_check"))
    locations = recent(root.glob("*/isolated-location.json"))
    if locations:
        location = locations[0]
        run = campaign.read(location).get("root")
        if isinstance(run, str):
            jobs.append((location, Path(run), location.with_name("isolated-driving-decision.json").resolve(),
                         location.parent))

    for source, run, output, folder in jobs:
        if output in history:
            continue
        if activity and stamp(source) < activity["at"]:
            continue
        if run.is_dir():
            cases = campaign.snapshot(run, {})["cases"]
            plan = campaign.optional(run / "reserve-plan.json")
            planned = None
            if isinstance(plan.get("cases"), (list, dict)) and type(plan.get("repeats")) is int and all(
                    plan.get(k) for k in ("trial_protocol", "control_protocol")):
                planned = len(plan["cases"]) * plan["repeats"] * 2
            recorded = cases.get("recorded", 0)
            stage = "Recording reported"
            if any(cases.get(k) for k in ("failed", "identity_mismatch", "receipt_unreadable")):
                stage = "Recording needs review"
            elif planned and recorded == planned:
                stage = "Awaiting score"
            observe(source, stage, folder=folder, recorded=recorded, planned=planned)
    if history:
        latest = next(iter(history))
        observe(latest, "Scored", recorded=history[latest]["recordings"])
    reviewed = knowledge.project(root, history)
    return {"activity": activity, "trials": list(history.values()), "baseline": baseline,
            "accuracy": accuracy.project(root), **reviewed}


def wire_json(payload):
    return json.dumps(payload, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


def fit_report(snapshot, observed):
    """Budget the complete POST before hashing it, even on a heartbeat retry."""
    envelope = {"observed": observed, "digest": "0" * 64, "snapshot": snapshot}
    def size():
        return len(wire_json(envelope).encode("utf-8"))

    excess = size() - REPORT_LIMIT
    if excess <= 0:
        return
    # Keep every current finding, problem, trial and evidence link. Shorten only
    # the background reading list, spreading omissions across topics.
    topics = snapshot["learnings"]
    candidates = [(i, rows, row) for rows in topics.values() for i, row in enumerate(rows)
                  if not row.get("relevant")]
    omitted = 0
    for _, rows, row in sorted(candidates, key=lambda item: item[0]):
        rows.remove(row)
        omitted += 1
        excess -= len(wire_json(row).encode("utf-8"))
        if excess <= -180:
            break
    if omitted:
        topics["Report size"] = [{"text": f"{omitted} background findings omitted to fit the dashboard. "
                                          "The campaign insights file contains the complete list.", "sources": []}]
    if size() > REPORT_LIMIT:
        raise ValueError("Current campaign evidence exceeds the dashboard limit")


def send(payload, token, endpoint=ENDPOINT):
    req = Request(endpoint, wire_json(payload).encode("utf-8"), method="POST",
                  headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                           "User-Agent": "BeamNG.cad-MochiPublisher/1.0"})
    with build_opener(FixedEndpoint()).open(req, timeout=12) as response:
        if response.status != 204:
            raise ValueError("Unexpected publisher response")
        if endpoint.endswith("/campaign-work") and response.headers.get("X-Campaign-Work-Digest") != payload["digest"]:
            raise ValueError("Campaign work receipt did not match the published digest")


def publish_campaign_work(token, previous):
    snapshot = campaign_work.build()
    body = json.dumps(snapshot, sort_keys=True, allow_nan=False)
    digest = hashlib.sha256(body.encode()).hexdigest()
    payload = {"observed": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "digest": digest}
    if digest != previous:
        payload["snapshot"] = snapshot
    try:
        send(payload, token, ENDPOINT + "/campaign-work")
    except HTTPError as err:
        if err.code != 409 or "snapshot" in payload:
            raise
        send({**payload, "snapshot": snapshot}, token, ENDPOINT + "/campaign-work")
    if digest != previous:
        print(f"Campaign work published: {digest[:12]}", flush=True)
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--checkpoint", type=Path, help="Follow a specific campaign branch")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("MOCHI_PUBLISH_TOKEN")
    if not args.preview and not token:
        parser.error("MOCHI_PUBLISH_TOKEN is required")
    previous = None
    work_digest = None
    while True:
        work_failed = False
        if not args.preview:
            try:
                work_digest = publish_campaign_work(token, work_digest)
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, sqlite3.Error) as err:
                work_failed = True
                reason = f"HTTP {err.code}" if isinstance(err, HTTPError) else type(err).__name__
                print(f"Campaign work update deferred ({reason}).", file=sys.stderr, flush=True)
        try:
            observed = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            snapshot = build(args.root, args.checkpoint)
            fit_report(snapshot, observed)
            body = json.dumps(snapshot, sort_keys=True, allow_nan=False)
            if args.preview:
                print(body)
                return
            digest = hashlib.sha256(body.encode()).hexdigest()
            payload = {"observed": observed, "digest": digest}
            if previous != digest:
                payload["snapshot"] = snapshot
            try:
                send(payload, token)
            except HTTPError as err:
                if err.code != 409 or "snapshot" in payload:
                    raise
                send({**payload, "snapshot": snapshot}, token)
            if digest != previous:
                print(f"{observed} Published {len(snapshot['trials'])} scored trials.", flush=True)
            previous = digest
            if args.once:
                if work_failed:
                    raise SystemExit(1)
                return
        except (OSError, ValueError, KeyError, TypeError, IndexError, URLError) as err:
            reason = f"HTTP {err.code}" if isinstance(err, HTTPError) else type(err).__name__
            print(f"Dashboard update deferred ({reason}).", file=sys.stderr, flush=True)
            if args.once or args.preview:
                raise SystemExit(1) from err
        time.sleep(60)


if __name__ == "__main__":
    main()
