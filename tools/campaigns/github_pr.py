"""GitHub pull-request state used by the local workflow and trusted status reporter."""
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from policy import git, route
import agent_review


class GitHub:
    def __init__(self):
        match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+)",
                             git("remote", "get-url", "origin"))
        if not match:
            raise ValueError("This operation needs a github.com origin")
        self.repo = match[1].removesuffix(".git")
        self.token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not self.token and not os.environ.get("CI"):
            env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
            lookup = subprocess.run(["git", "credential", "fill"], text=True, capture_output=True,
                                    input=f"protocol=https\nhost=github.com\npath={self.repo}.git\n\n",
                                    env=env)
            self.token = dict(line.split("=", 1) for line in lookup.stdout.splitlines()
                              if "=" in line).get("password")

    def call(self, path, method="GET", data=None):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "beamng-campaign-workflow"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        url = f"https://api.github.com/repos/{self.repo}/{path}"
        req = urllib.request.Request(url, method=method, headers=headers,
                                     data=json.dumps(data).encode() if data is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            info = json.load(error)
            raise ValueError(f"GitHub {method} {path}: {error.code} {info.get('message')}") from None

    def pages(self, path, key=None):
        for page in range(1, 101):
            separator = "&" if "?" in path else "?"
            data = self.call(f"{path}{separator}per_page=100&page={page}")
            rows = data[key] if key else data
            yield from rows
            if len(rows) < 100:
                return
        raise ValueError("GitHub pagination limit reached")

    def find(self, branch, target):
        query = urllib.parse.urlencode({"head": f"{self.repo.split('/')[0]}:{branch}",
                                        "base": target, "state": "all"})
        return next((pr for pr in self.pages("pulls?" + query)
                     if pr["head"]["repo"] and pr["head"]["repo"]["full_name"] == self.repo), None)


def verdict(pr, policy, reviews, checks, comments=()):
    head = pr["head"]["sha"]
    approved = set()
    changes = set()
    for review in reviews:
        user = review["user"]["login"].lower()
        if (user == pr["user"]["login"].lower() or review["user"].get("type") == "Bot"
                or user.endswith("[bot]") or review["author_association"] not in {
                "OWNER", "MEMBER", "COLLABORATOR"}):
            continue
        state = review["state"]
        if state in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            approved.discard(user)
            changes.discard(user)
        if state == "APPROVED" and review["commit_id"] == head:
            approved.add(user)
        if state == "CHANGES_REQUESTED":
            changes.add(user)
    reasons = []
    records = agent_review.current(pr, comments)
    if not approved and not any(r["verdict"] == "approved" for r in records.values()):
        reasons.append("current diff needs an independent human approval or an owner-authorized agent review")
    for role, record in records.items():
        if record["verdict"] == "approved":
            approved.add("agent:" + role)
        else:
            reasons.append(f"agent {role} requested changes: {record['findings'][0]}")
    reasons.extend(f"changes requested by {u}" for u in sorted(changes))
    reasons.extend(f"needs review from {u}" for u in sorted(set(policy["reviewers"]) - approved))
    for name in policy["checks"]:
        matching = [c for c in checks if c["policyName"] == name and c["head_sha"] == head]
        if len(matching) != 1 or matching[0]["conclusion"] != "success":
            reasons.append(f"needs successful current GitHub Actions check: {name}")
    if pr["draft"] or pr["state"] != "open":
        reasons.append("PR must be open and ready for review")
    return reasons


def workflow_jobs(api, pr, required):
    """Take jobs from the latest PR run of the registered workflow, excluding push runs."""
    head = pr["head"]["sha"]
    workflows = {}
    for check in required:
        workflow, separator, job = check.partition("/")
        if not separator:
            workflow, job = "verify.yml", check
        workflows.setdefault(workflow, {}).setdefault(job, []).append(check)
    result = []
    for workflow, names in workflows.items():
        query = urllib.parse.urlencode({"head_sha": head, "event": "pull_request"})
        runs = api.pages(f"actions/workflows/{workflow}/runs?{query}", "workflow_runs")
        for run in runs:
            if (run["head_sha"] != head or run["head_branch"] != pr["head"]["ref"]
                    or not run["head_repository"] or not pr["head"]["repo"]
                    or run["head_repository"]["id"] != pr["head"]["repo"]["id"]):
                continue
            if run["pull_requests"] and not any(p["number"] == pr["number"] for p in run["pull_requests"]):
                continue
            path = f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs"
            for job in api.pages(path, "jobs"):
                if job["name"] in names:
                    result.extend(dict(job, policyName=alias) for alias in names[job["name"]])
            break
    return result


def inspect(api, pr, base, head):
    if (pr["base"]["sha"], pr["head"]["sha"]) != (base, head):
        raise ValueError("PR moved during evaluation; refresh and retry")
    policy = route(base, head, pr["head"]["ref"], pr["base"]["ref"])
    reviews = api.pages(f"pulls/{pr['number']}/reviews")
    checks = workflow_jobs(api, pr, policy["checks"])
    comments = list(api.pages(f"issues/{pr['number']}/comments"))
    reasons = verdict(pr, policy, reviews, checks, comments)
    if any(p["number"] != pr["number"] and p["head"]["sha"] == head for p in api.pages("pulls?state=open")):
        reasons.append("multiple open PRs share this head; close the duplicate or give each slice its own commit")
    if git("merge-base", base, head) != base:
        reasons.append("refresh the branch against its current target and recheck")
    result = {"pr": pr["html_url"], "head": head, "base": base, "policy": policy, "pending": reasons}
    task = agent_review.follow_up(pr, agent_review.current(pr, comments))
    if task:
        result["review_task"] = task
    return result
