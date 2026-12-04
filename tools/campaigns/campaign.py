"""Manage short-lived campaign slices. See README.md for operating examples."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from urllib.parse import quote

if __name__ == "__main__":
    # A CLI or hook invocation must leave the slice's ignored files untouched.
    sys.dont_write_bytecode = True

from github_pr import GitHub, inspect
import agent_review
from policy import AREA, MANUAL_MERGE, MINIMUM, at_revision, git, manifest, route, slug
from slices import audit, checkpoint, database, get, resume_context, start


def create(args):
    name = slug(args.id)
    if not args.first.strip():
        raise ValueError("Provide the next executable outcome with --first")
    parent = Path(git("rev-parse", "--show-toplevel")) / AREA
    target = parent / name
    data = manifest({"id": name, "version": 1, "goal": args.goal, "acceptance": args.acceptance,
                     "paths": args.path, "sharedPaths": args.shared, "checks": args.check,
                     "reviewers": args.reviewer, "archived": False, "autoMerge": not args.manual_merge,
                     "warnHours": 24, "warnPaths": 30, "maxOpen": args.max_open,
                     "integration": None, "procedure": args.procedure,
                     "checkpoint": args.checkpoint or f"{AREA}/{name}/checkpoint.md"}, name)
    root = Path(git("rev-parse", "--show-toplevel"))
    for ref in [args.procedure, args.checkpoint]:
        if ref and not (root / ref).is_file():
            raise ValueError(f"Missing procedure or checkpoint: {ref}")
    parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ValueError(f"Campaign {name} already exists; inspect it with audit")
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        staged = Path(tmp) / name
        staged.mkdir()
        (staged / "campaign.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
        if not args.checkpoint:
            (staged / "checkpoint.md").write_text(
                f"# {name}\n\n{args.goal}\n\nNext outcome: {args.first}\n\nAcceptance: {args.acceptance}\n",
                encoding="utf-8", newline="\n")
        staged.rename(target)
    return data


def remember_review(db, branch, pr, task):
    """Keep local holds intact while making pending review work resumable across turns."""
    if task:
        action = f"Read all findings for {task['head'][:12]} via status --remote. {task['next']}"
        db.execute("""UPDATE slices SET state='changes-requested', next=?, pr=?
                      WHERE branch=? AND state IN ('ready','in-review','changes-requested')""",
                   (action, pr["html_url"], branch))
        saved = get(db, branch)
        return dict(task, worktree=saved["worktree"], state=saved["state"], next=saved["next"])
    else:
        db.execute("""UPDATE slices SET state='in-review', next='Check merge readiness'
                      WHERE branch=? AND state='changes-requested'""", (branch,))


def slice_pr(api, row):
    branch, target = row["branch"], row["target"]
    if not row["pr"]:
        pr = api.find(branch, target)
        if pr and pr["state"] != "open":
            raise ValueError(f"{branch} has a closed PR that was never registered to this slice; preserve the work and use a fresh slice ID")
        return pr
    number = row["pr"].rsplit("/", 1)[-1]
    if not number.isdecimal():
        raise ValueError("Invalid registered PR URL")
    pr = api.call(f"pulls/{number}")
    if pr["html_url"] != row["pr"]:
        raise ValueError("GitHub returned a different PR than the one registered")
    # Older promoted slices recorded the promotion URL in place of their original PR.
    if (row["state"] == "merged" and target != "main" and pr["head"]["ref"] == target
            and pr["base"]["ref"] == "main" and pr["merged_at"] and pr["merge_commit_sha"] == row["landed"]):
        source = api.find(branch, target)
        git("fetch", "origin", f"refs/pull/{number}/head")
        if (not source or not source["merged_at"]
                or git("merge-base", source["merge_commit_sha"], pr["head"]["sha"]) != source["merge_commit_sha"]):
            raise ValueError("Cannot verify the original slice PR in the recorded promotion")
        pr = source
    if (pr["head"]["ref"], pr["base"]["ref"]) != (branch, target):
        raise ValueError("Registered PR branch or target changed; inspect it before continuing")
    return pr


def require_closed_head(pr):
    if pr["head"]["sha"] != git("rev-parse", "HEAD"):
        raise ValueError("Local head differs from the closed PR head; preserve unpublished work in a fresh slice")


def synchronize(api, db, row, publish=None):
    branch, target = row["branch"], row["target"]
    local_head = git("rev-parse", "HEAD")
    pr = slice_pr(api, row)
    if pr and pr["state"] == "closed" and not pr["merged_at"]:
        require_closed_head(pr)
        db.execute("""UPDATE slices SET state='abandoned', next='PR closed without merge',
                      pr=?,verified_head=NULL WHERE branch=? AND state NOT IN ('merged','abandoned')""",
                   (pr["html_url"], branch))
        return get(db, branch)
    target_exists = target == "main" or bool(git("ls-remote", "--heads", "origin", f"refs/heads/{target}"))
    if target_exists:
        git("fetch", "origin", f"+refs/heads/{target}:refs/remotes/origin/{target}")
        base = git("rev-parse", f"origin/{target}")
    elif not pr or not pr["merged_at"]:
        raise ValueError(f"{target} no longer exists; inspect the PR before resuming")
    if pr and pr["merged_at"]:
        sha = pr["merge_commit_sha"]
        merged_at = pr["merged_at"]
        if target_exists and git("merge-base", sha, base) != sha:
            raise ValueError("Merge is not reachable on the shared target")
        state = "merged" if target == "main" else "awaiting-promotion"
        action = "landed on main" if state == "merged" else f"promote {target} to main through review"
        if target != "main":
            promotion = api.find(target, "main")
            if promotion and promotion["merged_at"]:
                git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main",
                    f"refs/pull/{promotion['number']}/head")
                promoted = promotion["merge_commit_sha"]
                if (git("merge-base", sha, promotion["head"]["sha"]) == sha
                        and git("merge-base", promoted, "origin/main") == promoted):
                    state, action, sha = "merged", f"landed via {promotion['html_url']}", promoted
                    merged_at = promotion["merged_at"]
        require_closed_head(pr)
        db.execute("UPDATE slices SET state=?,next=?,pr=?,landed=?,merged=? WHERE branch=?",
                   (state, action, pr["html_url"], sha, datetime.fromisoformat(
                       merged_at.replace("Z", "+00:00")).timestamp(), branch))
        return get(db, branch)
    if publish:
        if (row["state"] not in {"ready", "in-review"} or row["verified_head"] != local_head
                or git("status", "--porcelain")):
            raise ValueError("Publish a committed clean slice after recording verification with mark ready")
        if base != git("merge-base", base, local_head):
            raise ValueError("Shared target moved; reconcile and verify the updated slice")
        if local_head == base:
            raise ValueError("No change to publish")
        route(base, local_head, branch, target)
        body = Path(publish).read_text(encoding="utf-8-sig")
        git("push", "origin", f"HEAD:refs/heads/{branch}")
        if not pr:
            pr = api.call("pulls", "POST", {"base": target, "head": branch,
                                            "title": row["outcome"], "body": body})
        else:
            api.call(f"pulls/{pr['number']}", "PATCH", {"body": body})
    if not pr:
        return {"slice": row, "next": "verify, mark ready, and publish"}
    pr = api.call(f"pulls/{pr['number']}")
    if pr["head"]["sha"] != local_head:
        raise ValueError("Local and PR heads differ; inspect unpublished or remote changes")
    result = inspect(api, pr, base, local_head)
    opened = datetime.fromisoformat(pr["created_at"].replace("Z", "+00:00")).timestamp()
    # Take the write lock after the network reads. A hold recorded during inspection
    # must survive the refresh, including the subsequent automatic merge decision.
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    current = get(db, branch)
    state, action = current["state"], current["next"]
    if state not in {"ready", "in-review", "changes-requested"}:
        result["pending"].append(f"local slice {state}: {action}")
    elif current["verified_head"] != local_head or git("rev-parse", "HEAD") != local_head or git("status", "--porcelain"):
        result["pending"].append("verify the clean current head and mark ready again")
    else:
        state = "in-review"
        action = "; ".join(result["pending"]) or (
            "land the reviewed revision with land --merge" if result["policy"]["autoMerge"] else MANUAL_MERGE)
    db.execute("UPDATE slices SET state=?,next=?,pr=?,opened=? WHERE branch=?",
               (state, action, pr["html_url"], opened, branch))
    if result.get("review_task"):
        result["review_task"] = remember_review(db, branch, pr, result["review_task"])
    return result


def parser():
    commands = argparse.ArgumentParser(description=__doc__)
    subs = commands.add_subparsers(dest="command", required=True)
    c = subs.add_parser("create")
    c.add_argument("id")
    for key in ("goal", "acceptance", "first", "procedure"):
        c.add_argument("--"+key, required=True)
    c.add_argument("--checkpoint")
    c.add_argument("--path", action="append", required=True)
    for key in ("shared", "check", "reviewer"):
        c.add_argument("--"+key, action="append", default=[])
    c.add_argument("--manual-merge", action="store_true", help="opt this campaign out of reviewed automatic landing")
    c.add_argument("--max-open", type=int, default=3)
    s = subs.add_parser("start", aliases=["resume"])
    s.add_argument("area")
    s.add_argument("slice", nargs="?")
    s.add_argument("--evidence-root", type=Path, help="private archive directory for a resume receipt")
    s.add_argument("--outcome")
    s.add_argument("--acceptance")
    s.add_argument("--worktree")
    s.add_argument("--target", default="main")
    s.add_argument("--adopt", action="store_true")
    s.add_argument("--setup", action="store_true", help="bootstrap an unregistered campaign")
    c = subs.add_parser("check")
    c.add_argument("--base", default="origin/main")
    c.add_argument("--head", default="HEAD")
    c.add_argument("--branch")
    c.add_argument("--target", default="main")
    a = subs.add_parser("audit")
    a.add_argument("--area")
    a.add_argument("--ref", default="HEAD")
    a.add_argument("--limit", type=int, default=8)
    a.add_argument("--history", action="store_true")
    a.add_argument("--inventory", action="store_true", help="compare local branches and worktrees with shared main")
    a.add_argument("--remote", action="store_true", help="include live open PRs targeting main")
    m = subs.add_parser("mark")
    m.add_argument("state", choices=["exploring", "awaiting-evidence", "ready", "blocked", "abandoned"])
    m.add_argument("next_action")
    subs.add_parser("status").add_argument("--remote", action="store_true")
    cleanup = subs.add_parser("cleanup", help="retire a clean, confirmed-merged worktree from another checkout")
    cleanup.add_argument("area")
    cleanup.add_argument("slice")
    subs.add_parser("publish").add_argument("--body-file", required=True)
    subs.add_parser("record-review").add_argument("--file", required=True)
    subs.add_parser("land").add_argument("--merge", action="store_true",
                                         help="perform a policy-authorized reviewed merge")
    return commands


def run(args):
    if args.command == "create":
        return create(args)
    if args.command in {"start", "resume"}:
        if args.command == "resume" and not args.slice:
            if args.outcome or args.acceptance or args.worktree or args.adopt or args.setup or args.target != "main":
                raise ValueError("Provide a slice ID to use slice setup options")
            root = Path(git("rev-parse", "--show-toplevel"))
            return resume_context(root, slug(args.area), args.evidence_root, area_only=True)
        if not args.slice or (args.command == "start" and args.evidence_root is not None):
            raise ValueError("start needs a slice ID; use resume to read campaign evidence")
        return start(args)
    if args.command == "audit":
        areas = at_revision(args.ref)
        with database() as db:
            rows = db.execute("SELECT * FROM slices ORDER BY started DESC").fetchall()
        if args.area:
            if args.area not in areas:
                raise ValueError(f"Unknown campaign {args.area}")
            areas = {args.area: areas[args.area]}
            rows = [r for r in rows if r["area"] == args.area]
        if not 1 <= args.limit <= 100:
            raise ValueError("--limit must be between 1 and 100")
        closed = sum(r["state"] == "merged" for r in rows)
        abandoned = sum(r["state"] == "abandoned" for r in rows)
        active = [r for r in rows if r["state"] not in {"merged", "abandoned"}]
        # Show verified work waiting longest first, including across handoffs.
        active.sort(key=lambda r: (r["state"] != "ready", r["verified"] or r["started"]))
        selected = rows if args.history else active
        try:
            divergence = git("rev-list", "--left-right", "--count", "origin/main...main")
        except ValueError:
            divergence = None
        result = {"campaigns": list(areas.values()), "coverage": "registered slices in this clone",
                "active": len(active), "merged": closed, "abandoned": abandoned,
                "omitted": max(0, len(selected)-args.limit),
                "slices": audit(areas, selected[:args.limit]), "localMainDivergence": divergence}
        if args.inventory:
            inventory = []
            for name in git("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
                marks = git("cherry", "origin/main", name).splitlines()
                behind, ahead = git("rev-list", "--left-right", "--count", "origin/main..."+name).split()
                inventory.append({"branch": name, "ahead": int(ahead), "behind": int(behind),
                                  "patchEquivalent": sum(m.startswith("-") for m in marks),
                                  "uniqueNonMergePatches": sum(m.startswith("+") for m in marks)})
            result["branches"] = inventory
            result["worktrees"] = git("worktree", "list", "--porcelain").split("\n\n")
        if args.remote:
            prs = GitHub().pages("pulls?state=open&base=main")
            result["openPRs"] = [{"pr": p["html_url"], "branch": p["head"]["ref"],
                                  "head": p["head"]["sha"]} for p in prs
                                 if not args.area or p["head"]["ref"].startswith(args.area + "/")]
        return result
    branch = git("branch", "--show-current")
    if args.command == "check":
        return route(args.base, args.head, args.branch or branch, args.target)
    with database() as db:
        if args.command == "cleanup":
            name = slug(args.area) + "/" + slug(args.slice)
            row = get(db, name)
            if row["state"] != "merged" or not row["landed"]:
                raise ValueError("Confirm the shared merge with land first")
            if row["worktree"] is None:
                return {"retired": name, "landed": row["landed"]}
            directory = Path(row["worktree"])
            if Path.cwd().resolve().is_relative_to(directory.resolve()):
                raise ValueError("Run cleanup from another checkout")
            api = GitHub()
            pr = slice_pr(api, row)
            if (not pr or not pr["merged_at"]
                    or (row["target"] == "main" and pr["merge_commit_sha"] != row["landed"])):
                raise ValueError("Cannot verify the original merged PR")
            git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
            if git("merge-base", row["landed"], "origin/main") != row["landed"]:
                raise ValueError("Recorded merge is no longer on main")
            if directory.exists():
                if (git("branch", "--show-current", cwd=directory) != name or
                        git("rev-parse", "HEAD", cwd=directory) != pr["head"]["sha"] or
                        git("status", "--porcelain", "--ignored", cwd=directory)):
                    raise ValueError("Preserve worktree with changed head, untracked or ignored files")
                git("worktree", "remove", directory)
            if git("branch", "--list", name):
                # The expected old SHA protects against deleting newer work on a reused branch.
                if f"branch refs/heads/{name}" in git("worktree", "list", "--porcelain").splitlines():
                    raise ValueError("Branch still has a registered worktree")
                git("update-ref", "-d", f"refs/heads/{name}", pr["head"]["sha"])
            db.execute("UPDATE slices SET worktree=NULL WHERE branch=?", (name,))
            return {"retired": name, "landed": row["landed"]}
        row = get(db, branch)
        if Path(git("rev-parse", "--show-toplevel")).resolve() != Path(row["worktree"]).resolve():
            raise ValueError("Run from the slice's registered worktree")
        if args.command == "mark":
            return checkpoint(db, branch, args.state, args.next_action)
        if args.command == "status" and not args.remote:
            return dict(row, dirty=bool(git("status", "--porcelain")),
                        aheadOfTarget=git("rev-list", "--count", f"origin/{row['target']}..HEAD"))
        api = GitHub()
        if args.command == "record-review":
            record = agent_review.validate(json.loads(Path(args.file).read_text(encoding="utf-8-sig")))
            pr = api.call(f"pulls/{record['pr']}")
            if (pr["state"] != "open" or pr["head"]["repo"]["full_name"] != api.repo
                    or (row["pr"] and pr["html_url"] != row["pr"])
                    or pr["head"]["ref"] != branch or pr["base"]["ref"] != row["target"]
                    or (record["base"], record["head"]) != (pr["base"]["sha"], pr["head"]["sha"])):
                raise ValueError("Review does not match the live registered PR revision")
            endpoint = f"issues/{pr['number']}/comments"
            comments = list(api.pages(endpoint))
            records = agent_review.current(pr, comments)
            result = {"recorded": record["verdict"], "pr": pr["html_url"]}
            if records.get(record["reviewer"]) != record:
                posted = api.call(endpoint, "POST", {"body": agent_review.body(record)})
                if posted.get("author_association") != "OWNER":
                    raise ValueError("Only a receipt posted with the owner's GitHub identity counts")
                result["review"] = posted["html_url"]
                records[record["reviewer"]] = record
            task = agent_review.follow_up(pr, records)
            task = remember_review(db, branch, pr, task)
            if task:
                result["review_task"] = task
            return result
        result = synchronize(api, db, row, getattr(args, "body_file", None))
        if args.command == "land" and args.merge and "pending" in result:
            if not result["policy"]["autoMerge"]:
                result["pending"].append(MANUAL_MERGE)
            if result["pending"]:
                return result
            target = quote(row["target"], safe="")
            protected = api.call(f"branches/{target}/protection")
            strict = protected.get("required_status_checks") or {}
            # GitHub.com identifies its first-party Actions app with ID 15368.
            pinned = {check["context"] for check in strict.get("checks", [])
                      if check.get("app_id") == 15368}
            if not (strict.get("strict") and protected.get("required_pull_request_reviews") is not None
                    and (MINIMUM | {"campaign-policy"}) <= pinned
                    and (protected.get("enforce_admins") or {}).get("enabled")):
                raise ValueError("Require strict, admin-enforced PR protection with campaign-policy, "
                                 "add-in, python and handbook pinned to GitHub Actions")
            # The reporter can finish after the job and review reads in inspect().
            # GitHub enforces the pinned provider and current status again on PUT.
            statuses = api.pages(f"commits/{result['head']}/statuses")
            policy_state = next((s["state"] for s in statuses if s["context"] == "campaign-policy"), "missing")
            if policy_state != "success":
                result["pending"].append(f"campaign-policy is {policy_state} on the reviewed head")
                return result
            number = result["pr"].rsplit("/", 1)[1]
            if (git("branch", "--show-current") != branch or git("rev-parse", "HEAD") != result["head"]
                    or git("status", "--porcelain")):
                raise ValueError("Local files changed during verification; verify the current head before merging")
            response = api.call(f"pulls/{number}/merge", "PUT",
                                {"sha": result["head"], "merge_method": "squash"})
            if not response.get("merged"):
                raise ValueError("GitHub has not confirmed the merge")
            return synchronize(api, db, row)
        return result


if __name__ == "__main__":
    try:
        arguments = parser().parse_args()
        result = run(arguments)
        print(json.dumps(result, indent=2))
        if arguments.command == "publish" and result.get("state") == "abandoned":
            sys.exit(2)
        if arguments.command == "land" and result.get("state") != "merged":
            if arguments.merge or "pending" not in result or result["pending"]:
                sys.exit(2)
    except (ValueError, KeyError, OSError, sqlite3.Error) as error:
        sys.exit(str(error))
