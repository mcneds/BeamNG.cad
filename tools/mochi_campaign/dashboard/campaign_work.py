"""Project committed architecture inventory and read-only campaign queue metadata."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess


AREA = "tools/campaigns/areas/architecture/"
KINDS = ("records", "operations", "workers", "factories")
COVERAGE = ("public", "planned", "interface")
STATES = {"exploring", "awaiting-evidence", "ready", "blocked", "in-review",
          "changes-requested", "awaiting-promotion", "merged", "abandoned"}
SHA = re.compile(r"[a-f0-9]{40}")
RELATIVE = re.compile(r"[A-Za-z0-9_. -]+(?:/[A-Za-z0-9_. -]+)*")
PR = re.compile(r"https://github\.com/mcneds/BeamNG\.cad/pull/([1-9][0-9]{0,8})")
PRIVATE = re.compile(r"[A-Za-z]:[\\/]|\\|\bfile:|(?:^|[\s(\"'`])/[\w./-]+|\b(?:persist\w*ref\w*|nativeRef\w*)\s*[:=]", re.I)


def text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or PRIVATE.search(value) or any(ord(char) < 32 for char in value)):
        raise ValueError("Expected bounded report text without private references")
    return value


def safe_path(value):
    if (not isinstance(value, str) or not RELATIVE.fullmatch(value)
            or any(part != part.strip() or part in {".", ".."} for part in value.split("/"))):
        raise ValueError("Expected a repository-relative source path")
    return value


def inventory_names(values, kind):
    if isinstance(values, dict) and kind in {"operations", "factories"}:
        for target in values.values():
            if kind != "factories" or target is not None:
                text(target, 200)
        values = list(values)
    if not isinstance(values, list):
        raise ValueError("Invalid architecture inventory members")
    return [text(value, 160) for value in values]


def git_reader(root):
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, encoding="utf-8", timeout=15).stdout
    return git


def historical_results(revision, read, git, files):
    path = AREA + "offline-evidence.json"
    if path not in files:
        return []
    receipt = json.loads(read(path))["protectedLanding"]
    merge, tree, number = receipt["merge"], receipt["tree"], receipt["pr"]
    if (not isinstance(merge, str) or not SHA.fullmatch(merge) or not isinstance(tree, str)
            or not SHA.fullmatch(tree) or type(number) is not int or number < 1):
        raise ValueError("Invalid architecture landing receipt")
    if receipt["publicTreeMatchesReviewedHead"] is not True:
        return []
    try:
        if git("rev-parse", "--verify", merge + "^{tree}").strip() != tree:
            raise ValueError("Architecture landing receipt tree mismatch")
        git("merge-base", "--is-ancestor", merge, revision)
    except subprocess.CalledProcessError:
        return []
    return [f"Historical protected review and checks for PR #{number} at {merge[:12]}."]


def architecture(git, reference):
    revision = git("rev-parse", "--verify", "--end-of-options", reference + "^{commit}").strip()
    date = git("show", "-s", "--format=%cs", revision).strip()
    files = {record.split("\t", 1)[1] for record in git("ls-tree", "-rz", "--full-tree", revision).split("\0")
             if record.startswith(("100644 blob ", "100755 blob "))}

    def read(path):
        if path not in files:
            raise ValueError("Missing required architecture report source")
        return git("show", revision + ":" + path)

    scenarios = json.loads(read(AREA + "scenarios.json"))
    catalog = json.loads(read("beamng.cad/UI/button_help.json"))
    routes = re.findall(r"<!-- contracts: [a-z0-9 -]+ -->", read("ARCHITECTURE.md"))
    if not scenarios or not catalog or not routes:
        raise ValueError("Incomplete architecture inventory")
    families = []
    seen = set()
    for row in scenarios:
        identity = text(row["id"], 100)
        if identity in seen:
            raise ValueError("Duplicate architecture scenario")
        seen.add(identity)
        family = {"id": identity, "rule": text(row["rule"], 1000),
                  "counterexample": text(row["counterexample"], 1000)}
        for key in ("owner", "fixture"):
            path = safe_path(row[key])
            if path not in files:
                raise ValueError("Untracked architecture owner or fixture")
            family[key] = path
        for key in KINDS:
            family[key] = inventory_names(row.get(key, []), key)
        families.append(family)
    coverage = Counter(row["coverage"] for row in catalog)
    if set(coverage) - set(COVERAGE):
        raise ValueError("Unknown control coverage")
    return {"revision": revision, "date": date, "routes": len(routes),
            "counts": {key: len({name for row in families for name in row[key]}) for key in KINDS},
            "catalog": {key: coverage[key] for key in COVERAGE}, "families": families,
            "results": historical_results(revision, read, git, files)}


def workflow(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("SELECT state, pr, merged, verified FROM slices "
                                  "ORDER BY started DESC, branch").fetchall()
    if any(row["state"] not in STATES for row in rows):
        raise ValueError("Unknown workflow state")

    def item(row):
        match = PR.fullmatch(row["pr"] or "")
        pr = int(match[1]) if match else None
        merged, verified = row["merged"], row["verified"]
        minutes = (round((merged - verified) / 60) if row["state"] == "merged" and all(
            type(value) in (int, float) and math.isfinite(value) for value in (merged, verified))
            and merged >= verified else None)
        return {"branch": f"PR #{pr}" if pr else "Local slice", "title": "", "next": "",
                "state": row["state"], "pr": pr, "landed": "", "minutes": minutes}

    active = [row for row in rows if row["state"] not in {"merged", "abandoned"}]
    merged = sorted((row for row in rows if row["state"] == "merged"),
                    key=lambda row: row["merged"] or 0, reverse=True)
    return {"active": len(active), "merged": len(merged), "abandoned": len(rows) - len(active) - len(merged),
            "queue": [item(row) for row in active[:30]], "recent": [item(row) for row in merged[:8]]}


def report(git, revision, database, observed):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z", observed):
        raise ValueError("Observation must be an explicit UTC timestamp")
    datetime.fromisoformat(observed.replace("Z", "+00:00"))
    snapshot = {"architecture": architecture(git, revision), "workflow": workflow(database)}
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return {"observed": observed, "digest": hashlib.sha256(canonical.encode()).hexdigest(), "snapshot": snapshot}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--revision", required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--observed", required=True)
    options = parser.parse_args()
    print(json.dumps(report(git_reader(options.root), options.revision, options.database, options.observed)))
