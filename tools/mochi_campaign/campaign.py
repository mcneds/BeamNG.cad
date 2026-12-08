"""Wait for a native recording or reserve batch to finish, resume a campaign checkpoint, or read a numerical score."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaigns.resume_evidence import final_checkpoint, verified_receipt
if __package__:
    from .reserve_gate import decision, reserve_paths
    from .archive_placement import ARCHIVE, message as placement_message, misplaced
else:
    from reserve_gate import decision, reserve_paths
    from archive_placement import ARCHIVE, message as placement_message, misplaced


INSIGHTS = Path(__file__).with_name("key-insights.md")


def read(path):
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def optional(path):
    try:
        return read(path)
    except FileNotFoundError:
        return {}


def resume(path, search, evidence_root=None):
    path, checkpoint = final_checkpoint(path)
    if not isinstance(checkpoint, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    fields = ("gate", "active_gate", "status", "decision", "disposition", "next", "next_decision",
              "next_measurement", "next_action", "next_check", "active", "active_campaign_jobs",
              "active_jobs", "live_jobs")
    result = {k: checkpoint[k] for k in fields if k in checkpoint and checkpoint[k] is not None}
    if not any(k in result for k in ("next_action", "next_check", "next_decision", "next", "next_measurement")):
        result["available_fields"] = list(checkpoint)
    result["checkpoint"] = str(path)
    accepted = checkpoint.get("accepted_vehicle")
    if isinstance(accepted, dict) and accepted.get("decision"):
        result["decision_evidence"] = str(path.parent / accepted["decision"])
    if checkpoint.get("evidence"):
        result["evidence"] = checkpoint["evidence"]
    receipt = verified_receipt(checkpoint, Path(__file__).resolve().parents[2], evidence_root)
    if receipt:
        result["verified_receipt"] = receipt
    # Rank only lines that match an explicit query or link into this evidence directory.
    # Return the original finding, including its scope and evidence link.
    needle = (search or ("/" + path.parent.name + "/")).casefold()
    candidates = [line for line in INSIGHTS.read_text(encoding="utf-8").splitlines()
                  if line.startswith("- ") and needle in line.casefold()]
    terms = set(re.findall(r"[a-z]{4,}", str(result.get("next_check") or result.get("next_action")).lower()))
    if candidates:
        result["matching_insight"] = max(candidates, key=lambda line: len(
            terms.intersection(re.findall(r"[a-z]{4,}", line.lower()))))
    return result


def case_state(folder):
    job = read(folder / "parameters.json").get("id")
    session = optional(folder / "session.json")
    sid = session.get("session_id")
    argv = session.get("argv", [])
    sources = [folder]
    control = None
    if "-userpath" in argv and isinstance(job, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", job):
        profile = Path(argv[argv.index("-userpath") + 1])
        control = profile / "current/settings/vehicle_harness"
        sources.append(control / "results" / job)
    progress = None
    for source in sources:
        receipt = optional(source / "completion.json")
        if receipt:
            if not sid or not job or (receipt.get("job_id"), receipt.get("session_id")) != (job, sid):
                return {"phase": "identity_mismatch", "evidence": str(source / "completion.json")}
            status = receipt["status"]
            return {"phase": "recorded" if status == "completed" else status,
                    **{k: receipt[k] for k in ("reason", "damage") if receipt.get(k)},
                    "evidence": str(source / "completion.json")}
        record = optional(source / "progress.json")
        if job and sid and (record.get("job_id"), record.get("session_id")) == (job, sid):
            progress = record.get("simulated_seconds")
    detail = {"simulated_seconds": progress} if progress is not None else {}
    if control:
        state = optional(control / "status.json")
        if sid and (state.get("job_id"), state.get("session_id")) == (job, sid):
            return {"phase": state["state"], **detail, **{k: state[k] for k in ("reason",) if state.get(k)},
                    "evidence": str(control / "status.json")}
    return {"phase": "recording" if detail else "awaiting_receipt", **detail}


def snapshot(root, recordings, planned=None):
    if not root.is_dir():
        raise ValueError(f"Run directory does not exist: {root}")
    if planned is not None:
        paths = [path for path in planned if path.is_file()]
    elif (root / "parameters.json").is_file():
        paths = [root / "parameters.json"]
    else:
        paths = sorted([*root.glob("*/parameters.json"), *root.glob("*/*/parameters.json")])
    counts = Counter()
    details = {}
    first_failure = None
    for path in paths:
        folder = path.parent
        try:
            state = recordings.get(folder) or case_state(folder)
            if state["phase"] == "recorded":
                recordings[folder] = state
        except (json.JSONDecodeError, FileNotFoundError) as error:
            state = {"phase": "receipt_unreadable", "evidence": str(folder), "reason": str(error)}
        phase = state["phase"]
        counts[phase] += 1
        if phase != "recorded" or len(paths) == 1:
            details[str(folder.relative_to(root)) if folder != root else folder.name] = state
        if phase in ("failed", "identity_mismatch", "receipt_unreadable") and first_failure is None:
            first_failure = state
    result = {"run": str(root), "cases": dict(counts)}
    if details:
        result["case"] = dict(list(details.items())[:2])
    if first_failure and first_failure not in result["case"].values():
        result["first_failure"] = first_failure
    return result


def watch(root, seconds, exit_receipt=None, until_plan=False):
    deadline = time.monotonic() + seconds
    initial = None
    recordings = {}
    planned = reserve_paths(root) if until_plan else None
    while True:
        result = snapshot(root, recordings, planned)
        counts = result["cases"]
        if planned:
            result["expected_recordings"] = len(planned)
        if exit_receipt:
            exit_data = optional(exit_receipt)
            if exit_data:
                result.update(exit_code=exit_data["exit_code"], exit_evidence=str(exit_receipt))
                return result
        if "failed" in counts or "identity_mismatch" in counts:
            return result
        if "receipt_unreadable" in counts and initial == counts:
            return result
        if planned and counts.get("recorded") == len(planned):
            return result
        if not planned and initial is not None and counts != initial and "receipt_unreadable" not in counts:
            return result
        if not planned and (root / "parameters.json").exists() and "recorded" in counts:
            return result
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if planned:
                result["timed_out"] = True
            return result
        initial = counts
        time.sleep(min(2, remaining))


def summarize(path, case, metric):
    if not path.is_file():
        return {"scoring": "score unavailable", "evidence": str(path)}
    score = read(path)
    row = score["cases"][case]["native_pairwise"][metric]
    verdict = row["repeatable_regression"]
    if not isinstance(verdict, bool):
        raise ValueError("Missing boolean repeatable_regression verdict")
    runtime = score.get("runtime")
    if not runtime and score.get("native_root"):
        executables = set()
        for session in Path(score["native_root"]).glob("*/*/session.json"):
            if session.parent.name.rpartition("-")[0] == case:
                argv = read(session).get("argv", [])
                if argv:
                    executables.add(Path(argv[0]).name)
        runtime = sorted(executables)
    return {"fixture": case, "metric": metric, "repeatable_regression": verdict,
            "pairwise_peaks": row["pairwise_peaks"], "limit": row["original_limit"],
            "sealed_repeat_peak": row["sealed_repeat_peak"], "runtime": runtime or "unreported",
            "evidence": str(path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    resume_cmd = commands.add_parser("resume-campaign")
    resume_cmd.add_argument("checkpoint", type=Path)
    resume_cmd.add_argument("--evidence-root", type=Path, help="private archive directory for the linked receipt")
    resume_cmd.add_argument("--insight", help="literal text to find in the insights file")
    watch_cmd = commands.add_parser("watch-run")
    watch_cmd.add_argument("run", type=Path)
    watch_cmd.add_argument("--wait", type=int, metavar="SECONDS", help="maximum wait (default 45 seconds, or 1800 for a reserve plan)")
    watch_cmd.add_argument("--until-plan-recorded", action="store_true", help="wait for all planned control and trial recordings")
    watch_cmd.add_argument("--exit-receipt", type=Path, help="exit receipt from this run's owner")
    summary_cmd = commands.add_parser("summarize-check")
    summary_cmd.add_argument("score", type=Path)
    summary_cmd.add_argument("case")
    summary_cmd.add_argument("--metric", required=True, help="metric name in the native_pairwise score")
    decide_cmd = commands.add_parser("reserve-decision", help="verify the frozen batch's native pairwise gate")
    decide_cmd.add_argument("run", type=Path)
    decide_cmd.add_argument("score", type=Path)
    decide_cmd.add_argument("--plan-sha256")
    decide_cmd.add_argument("--score-sha256")
    args = parser.parse_args()
    try:
        if args.command == "resume-campaign":
            result = resume(args.checkpoint, args.insight, args.evidence_root)
            if args.checkpoint.resolve().is_relative_to(ARCHIVE):
                paths = misplaced(ARCHIVE)
                if paths:
                    result["placement_warning"] = placement_message(paths)
        elif args.command == "watch-run":
            seconds = args.wait if args.wait is not None else (1800 if args.until_plan_recorded else 45)
            if seconds < 0 or (not args.until_plan_recorded and seconds > 60):
                parser.error("Use a nonnegative wait, up to 60 seconds when watching for phase changes")
            result = watch(args.run, seconds, args.exit_receipt, args.until_plan_recorded)
        elif args.command == "reserve-decision":
            if bool(args.plan_sha256) != bool(args.score_sha256):
                parser.error("Supply both plan and score hashes for a pinned decision")
            result = decision(args.run, args.score, plan_sha256=args.plan_sha256, score_sha256=args.score_sha256)
        else:
            result = summarize(args.score, args.case, args.metric)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        parser.exit(2, f"{args.command}: {error}\n")
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    if args.command == "reserve-decision":
        raise SystemExit({"passed": 0, "failed": 1, "incomplete": 2}[result["status"]])


if __name__ == "__main__":
    main()
