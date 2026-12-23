"""Project the committed engineering audit and this clone's campaign queue into the private dashboard."""
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
import subprocess


ROOT = Path(__file__).resolve().parents[3]
BRANCH = "architecture/engineering-contracts"
AREA = "tools/campaigns/areas/architecture/"


def git(*args):
    # A restored checkout can retain its previous Windows owner. Trust only
    # this publisher's own checkout, only for these read-only Git commands.
    return subprocess.check_output(["git", "-c", "safe.directory=" + ROOT.as_posix(), "-C", str(ROOT), *args],
                                   encoding="utf-8", timeout=15,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).strip()


@lru_cache(maxsize=1)
def architecture(revision):
    def read(path):
        return git("show", f"{revision}:{path}")

    scenarios = json.loads(read(AREA + "scenarios.json"))
    catalog = json.loads(read("beamng.cad/UI/button_help.json"))
    report = json.loads(read(AREA + "dashboard.json"))
    kinds = ("records", "operations", "workers", "factories")
    families = [{key: row[key] for key in ("id", "rule", "counterexample", "owner", "fixture")} |
                {key: row.get(key, []) for key in kinds} for row in scenarios]
    return {
        "revision": revision, "date": git("show", "-s", "--format=%cs", revision),
        "routes": len(re.findall(r"<!-- contracts: [a-z0-9 -]+ -->", read("ARCHITECTURE.md"))),
        "counts": {key: len({name for row in families for name in row[key]}) for key in kinds},
        "catalog": dict(Counter(item["coverage"] for item in catalog)), "families": families,
        "results": [fact["summary"] for fact in report["verified"]],
    }


def workflow(database):
    # One read transaction supplies both the counts and the displayed work.
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=3) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT branch, outcome, next, state, pr, landed, merged, verified, started "
                          "FROM slices ORDER BY started DESC").fetchall()
    def summary(value):
        value = " ".join((value or "").split())
        if re.search(r"[A-Za-z]:[\\/]|\\\\|https?://|/Users/|/home/", value):
            return ""
        return value if len(value) <= 360 else value[:357] + "…"

    def item(row):
        pr = re.fullmatch(r"https://github\.com/mcneds/BeamNG\.cad/pull/(\d+)", row["pr"] or "")
        return {"branch": row["branch"], "title": summary(row["outcome"]), "next": summary(row["next"]), "state": row["state"],
                "pr": int(pr[1]) if pr else None, "landed": (row["landed"] or "")[:12],
                "minutes": round(max(0, row["merged"] - row["verified"]) / 60)
                if row["merged"] and row["verified"] else None}
    active = [r for r in rows if r["state"] not in ("merged", "abandoned")]
    merged = sorted((r for r in rows if r["state"] == "merged"), key=lambda r: r["merged"] or 0, reverse=True)
    return {"active": len(active), "merged": len(merged), "abandoned": len(rows) - len(active) - len(merged),
            "queue": [item(r) for r in active[:30]], "recent": [item(r) for r in merged[:8]]}


def build():
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir"))
    return {"architecture": architecture(git("rev-parse", "--verify", BRANCH + "^{commit}")),
            "workflow": workflow(common / "campaign-slices.sqlite")}
