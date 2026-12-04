"""Local slice registry shared between this clone's worktrees."""
import os
import json
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import time

from policy import AREA, at_revision, git, manifest, slug
from resume_evidence import beneath, final_checkpoint, verified_receipt


@contextmanager
def database():
    directory = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir"))
    db = sqlite3.connect(directory / "campaign-slices.sqlite", timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS slices (
        branch TEXT PRIMARY KEY, area TEXT, target TEXT, base TEXT, worktree TEXT UNIQUE,
        outcome TEXT, acceptance TEXT, state TEXT, next TEXT, started REAL, verified REAL,
        pr TEXT, opened REAL, landed TEXT, merged REAL, verified_head TEXT)""")
    try:
        with db:
            yield db
    finally:
        db.close()


def get(db, branch):
    row = db.execute("SELECT * FROM slices WHERE branch=?", (branch,)).fetchone()
    if not row:
        raise ValueError(f"No registered slice for {branch}")
    return dict(row)


def check_capacity(db, area, policy):
    if policy:
        if policy["archived"]:
            raise ValueError(f"{area} is archived")
        count = db.execute("SELECT count(*) FROM slices WHERE area=? AND state NOT IN ('merged','abandoned')",
                           (area,)).fetchone()[0]
        if count >= policy["maxOpen"]:
            raise ValueError(f"{area}: active slice limit reached")


def resume_context(root, area, evidence_root, area_only=False):
    config = root / AREA / area / "campaign.json"
    if not area_only and not config.exists():
        return {}  # One-off fixes and setup branches can precede a manifest.
    info = manifest(json.loads(config.read_bytes()), area)
    path = beneath(root, info["checkpoint"])
    result = {"area": area, "checkpoint": info["checkpoint"], "procedure": info["procedure"]} if area_only else {}
    if path.suffix.lower() == ".json":
        path, record = final_checkpoint(path, root=root)
        receipt = verified_receipt(record, root, evidence_root)
        if area_only:
            result["checkpoint"] = path.relative_to(root).as_posix()
        if receipt:
            result.update(checkpoint=path.relative_to(root).as_posix(), verified_receipt=receipt)
            result.update({k: record[k] for k in ("active_gate", "next_check") if k in record})
    return result


def start(args):
    area, name = slug(args.area), slug(args.slice)
    branch = f"{area}/{name}"
    git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
    areas = at_revision("origin/main")
    policy = areas.get(area)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM slices WHERE branch=?", (branch,)).fetchone()
        if row:
            if row["state"] == "merged":
                raise ValueError("This slice already landed; choose a fresh slice ID")
            if git("branch", "--show-current", cwd=row["worktree"]) != branch:
                raise ValueError("Registered worktree moved or changed branch; inspect before resuming")
            context = {}
            if args.command == "resume":
                context = resume_context(Path(row["worktree"]), area, args.evidence_root)
            if row["state"] == "abandoned":
                if args.command != "resume":
                    raise ValueError("This slice was abandoned; use resume to reactivate it or choose a fresh ID")
                check_capacity(db, area, policy)
                db.execute("UPDATE slices SET state='exploring',next=? WHERE branch=?",
                           (row["acceptance"], branch))
                return dict(get(db, branch), **context)
            return {**row, **context}
        if not (args.outcome or "").strip() or not (args.acceptance or "").strip():
            raise ValueError("A new slice needs --outcome and --acceptance")
        if not policy and area != "fix" and not args.setup:
            raise ValueError(f"Unknown campaign {area}; register it first or use fix")
        check_capacity(db, area, policy)
        target = args.target
        if target != "main":
            integration = (policy or {}).get("integration")
            from datetime import date
            if not integration or integration["branch"] != target or integration["expires"] < date.today().isoformat():
                raise ValueError("Only a current registered integration target can receive a new slice")
            git("fetch", "origin", f"+refs/heads/{target}:refs/remotes/origin/{target}")
        base = git("rev-parse", f"origin/{target}")
        prior = None
        if git("remote", "get-url", "origin").startswith(("https://github.com/", "git@github.com:")):
            from github_pr import GitHub
            prior = GitHub().find(branch, target)
            if prior and prior["state"] != "open":
                raise ValueError(f"{branch} already has a closed PR; choose a fresh slice ID")
        context = {}
        if args.adopt:
            path = Path(git("rev-parse", "--show-toplevel")).resolve()
            if git("branch", "--show-current") != branch or git("merge-base", "HEAD", base) != base:
                raise ValueError("Adoption requires the matching topic branch based on the current target")
            if args.command == "resume":
                context = resume_context(path, area, args.evidence_root)
        else:
            run = os.environ.get("BEAMNG_CAD_RUN_ROOT")
            if not args.worktree and not run:
                raise ValueError("Start development storage or supply --worktree")
            path = Path(args.worktree or Path(run) / "source").resolve()
            development = os.environ.get("BEAMNG_CAD_DEV_ROOT")
            if development and not path.is_relative_to(Path(development).resolve()):
                raise ValueError("Choose a worktree under the development drive root")
            reserved = db.execute("SELECT branch FROM slices WHERE worktree=?", (str(path),)).fetchone()
            if reserved:
                raise ValueError(f"Worktree path is reserved by {reserved['branch']}")
            existing = git("ls-remote", "--heads", "origin", f"refs/heads/{branch}")
            start_ref = base
            if existing:
                git("fetch", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
                start_ref = f"origin/{branch}"
                if git("merge-base", start_ref, base) == git("rev-parse", start_ref):
                    raise ValueError(f"{branch} already exists on the target; choose a fresh slice ID")
            if args.command == "resume":
                # Inspect the exact recovered revision before claiming its branch or registry slot.
                git("worktree", "add", "--detach", path, start_ref)
                try:
                    context = resume_context(path, area, args.evidence_root)
                    git("switch", "--no-track", "-c", branch, cwd=path)
                except (ValueError, OSError):
                    if not git("status", "--porcelain", "--ignored", cwd=path):
                        git("worktree", "remove", path)
                    raise
            else:
                git("worktree", "add", "--no-track", "-b", branch, path, start_ref)
        db.execute("""INSERT INTO slices(branch,area,target,base,worktree,outcome,acceptance,
                    state,next,started,pr) VALUES(?,?,?,?,?,?,?,'exploring',?,?,?)""",
                   (branch, area, target, base, str(path), args.outcome, args.acceptance,
                    args.acceptance, time.time(), prior["html_url"] if prior else None))
        return {**get(db, branch), **context}


def checkpoint(db, branch, state, action):
    db.execute("BEGIN IMMEDIATE")
    row = get(db, branch)
    if row["state"] == "merged":
        raise ValueError("Merged slices are closed")
    if row["state"] == "abandoned" and state != "abandoned":
        raise ValueError("Resume the abandoned slice before marking it active")
    if state == "ready" and git("status", "--porcelain"):
        raise ValueError("Commit the verified change before marking it ready")
    head = git("rev-parse", "HEAD") if state == "ready" else None
    stamp = time.time() if head else None
    db.execute("""UPDATE slices SET state=?,next=?,verified=coalesce(verified,?),verified_head=?
                  WHERE branch=?""", (state, action, stamp, head, branch))
    return get(db, branch)


def audit(areas, rows):
    now = time.time()
    summary = []
    for row in rows:
        cfg = areas.get(row["area"], {})
        age = round((now - row["started"]) / 3600, 1)
        warnings = []
        if not row["pr"] and age >= cfg.get("warnHours", 24) and row["state"] not in {"blocked", "merged", "abandoned"}:
            warnings.append("slice exceeds configured age without a PR or blocker")
        if row["state"] == "ready" and not row["pr"]:
            warnings.append("verified work awaiting publication")
        def hours(end, start):
            return round(max(0, end-start)/3600, 2) if end and start else None
        summary.append({"branch": row["branch"], "state": row["state"], "ageHours": age,
                        "next": row["next"], "pr": row["pr"], "landed": row["landed"],
                        "verifiedToPrHours": hours(row["opened"], row["verified"]),
                        "verifiedToMergeHours": hours(row["merged"], row["verified"]),
                        "warnings": warnings})
    return summary
