"""Give an opted-in Mochi turn one retry for a missing report or misplaced scripts and logs."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile


if __name__ == "__main__":
    # A CLI or hook invocation must leave the slice's ignored files untouched.
    sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / "artifacts" / "mochi-driving-campaign"
PREFIX = "Mochi verification report: "
sys.path.insert(0, str(ROOT / "tools/mochi_campaign"))
from archive_placement import message as placement_message, misplaced


def report_path(relative_path):
    path = ROOT / relative_path
    resolved = path.resolve()
    if path.suffix == ".json" and not Path(relative_path).is_absolute():
        if resolved.is_relative_to(CAMPAIGN):
            return resolved
    return None


def has_report(path):
    try:
        contents = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(contents, dict) and bool(contents)


def handle(event):
    session_id = event.get("session_id")
    turn_id = event.get("turn_id")
    if not session_id or not turn_id or event.get("permission_mode") == "plan":
        return {}

    key = json.dumps([str(ROOT), session_id, turn_id]).encode("utf-8")
    marker = Path(tempfile.gettempdir()) / f"beamng-mochi-{hashlib.sha256(key).hexdigest()}.json"
    event_name = event.get("hook_event_name")
    if event_name == "UserPromptSubmit":
        first_line = event.get("prompt", "").strip().partition("\n")[0]
        if first_line.startswith(PREFIX):
            relative_path = first_line[len(PREFIX):].strip()
            path = report_path(relative_path)
            if path is not None and not path.exists():
                marker.write_text(json.dumps({
                    "report": path.relative_to(ROOT).as_posix(),
                    "previous": misplaced(CAMPAIGN),
                }), encoding="utf-8")
        return {}

    if event_name != "Stop":
        return {}

    try:
        saved = json.loads(marker.read_text(encoding="utf-8"))
        marker.unlink()
    except (FileNotFoundError, ValueError):
        return {}

    if event.get("stop_hook_active"):
        return {}
    # Older turns stored just the relative report path.
    relative_path = saved if isinstance(saved, str) else saved["report"]
    path = report_path(relative_path)
    if path is None:
        return {}
    if isinstance(saved, dict):
        prefix = path.parent.relative_to(CAMPAIGN).parts
        previous = set(saved["previous"])
        additions = [p for p in misplaced(CAMPAIGN) if p not in previous
                     and Path(p).parts[:len(prefix)] == prefix]
        if additions:
            return {"decision": "block", "reason": placement_message(additions)
                    + " Finish the requested verification report before closing the check."}
    if has_report(path):
        return {}

    return {
        "decision": "block",
        "reason": (
            f"The requested Mochi verification report {relative_path} is missing or invalid. "
            "Continue the original task and take the next authorized step toward the report. "
            "Finish independent checks and report any concrete blocker. Preserve the existing "
            "evidence and record the actual result against the original acceptance criteria."
        ),
    }


if __name__ == "__main__":
    print(json.dumps(handle(json.load(sys.stdin))))
