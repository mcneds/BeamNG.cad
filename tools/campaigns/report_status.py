"""Report policy on the PR head from trusted main, without checking out PR code."""
import json
import os
import sys
import urllib.parse
from pathlib import Path

from github_pr import GitHub, inspect
from policy import git
from agent_review import MARKER


def candidates(api, event):
    if "pull_request" in event:
        if event.get("action") in {"closed", "synchronize"}:
            old = event.get("before") or event["pull_request"]["head"]["sha"]
            others = [p["number"] for p in api.pages("pulls?state=open") if p["head"]["sha"] == old]
            if event["action"] == "synchronize":
                others.append(event["pull_request"]["number"])
            return sorted(set(others))
        return [event["pull_request"]["number"]]
    if "issue" in event:
        body = event["comment"]["body"]
        previous = event.get("changes", {}).get("body", {}).get("from", "")
        if ("pull_request" in event["issue"] and
                (body.strip() == "/campaign-check" or body.startswith(MARKER) or previous.startswith(MARKER))):
            return [event["issue"]["number"]]
        return []
    run = event["workflow_run"]
    if run.get("name") == "Campaign review updated":
        # workflow_run omits pull_request.before. Refresh open heads after a
        # close, retarget or synchronize so a former shared head is re-evaluated.
        return [pr["number"] for pr in api.pages("pulls?state=open")
                if pr["base"]["ref"] == "main" or pr["base"]["ref"].startswith("integration/")]
    numbers = [pr["number"] for pr in run.get("pull_requests", [])]
    if numbers:
        return numbers
    if not run["head_repository"]:
        return []
    owner = run["head_repository"]["owner"]["login"]
    query = urllib.parse.urlencode({"state": "open",
                                    "head": f"{owner}:{run['head_branch']}"})
    return [pr["number"] for pr in api.pages("pulls?" + query)]


def report(api, number):
    number = int(number)
    pr = api.call(f"pulls/{number}")
    target = pr["base"]["ref"]
    if pr["state"] != "open" or not (target == "main" or target.startswith("integration/")):
        return
    base, head = pr["base"]["sha"], pr["head"]["sha"]
    state, message = "error", "Could not evaluate campaign policy"
    try:
        git("fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main",
            f"refs/heads/{target}", f"refs/pull/{number}/head")
        result = inspect(api, pr, base, head)
        print(json.dumps(result, indent=2))
        reasons = result["pending"]
        state, message = ("pending", reasons[0]) if reasons else ("success", "Review and checks passed")
    finally:
        # A concurrent push or retarget invalidates the run.
        current = api.call(f"pulls/{number}")
        if current["state"] == "open" and (current["base"]["sha"], current["head"]["sha"]) == (base, head):
            api.call(f"statuses/{head}", "POST", {"context": "campaign-policy", "state": state,
                     "description": message[:140], "target_url": f"https://github.com/{api.repo}/actions/runs/"
                     + os.environ["GITHUB_RUN_ID"]})


if __name__ == "__main__":
    client = GitHub()
    if sys.argv[1:] == ["--candidates"]:
        numbers = candidates(client, json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()))
        entries = [{"number": int(n), "head": client.call(f"pulls/{int(n)}")["head"]["sha"]} for n in numbers]
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print("entries=" + json.dumps(entries), file=output)
    else:
        report(client, os.environ["CAMPAIGN_PR"])
