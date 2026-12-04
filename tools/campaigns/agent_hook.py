"""Surface the registered slice at intake and unfinished verified work at handoff."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

if __name__ == "__main__":
    # A CLI or hook invocation must leave the slice's ignored files untouched.
    sys.dont_write_bytecode = True

from policy import MANUAL_MERGE, git


def handle(event):
    if event.get("hook_event_name") not in {"UserPromptSubmit", "Stop"}:
        return {}
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir"))
    registry = common / "campaign-slices.sqlite"
    if not registry.is_file():
        return {}
    branch = git("branch", "--show-current")
    with closing(sqlite3.connect(registry.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT state,next,pr FROM slices WHERE branch=?", (branch,)).fetchone()
    if not row or row[0] in {"merged", "abandoned"}:
        return {}
    state, action, pr = row
    if event["hook_event_name"] == "UserPromptSubmit":
        return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
                f"Campaign slice {branch} ({state}). Next: {action}. PR: {pr or 'unpublished'}."}}
    if event.get("stop_hook_active") or event.get("permission_mode") == "plan":
        return {}
    if state == "changes-requested":
        return {"decision": "block", "reason": f"{branch} has outstanding review findings. {action} "
                "Use the existing implementation owner where assigned. Record a concrete blocker if needed."}
    if state == "in-review" and action != MANUAL_MERGE:
        return {"decision": "block", "reason": f"Continue {branch} from its registered worktree. {action}. "
                "Obtain or refresh the independent review, then run campaign.py land --merge. "
                "Wait for pending CI and confirm the landed SHA on main, or record the specific hold."}
    if state == "ready":
        return {"decision": "block", "reason": f"{branch} is verified. Publish within the task's authority "
                "or record the specific blocker and next action with campaign.py mark blocked."}
    return {}


if __name__ == "__main__":
    try:
        print(json.dumps(handle(json.load(sys.stdin))))
    except (ValueError, sqlite3.Error, OSError) as exc:
        print(f"Campaign hook unavailable: {exc}", file=sys.stderr)
        print("{}")
