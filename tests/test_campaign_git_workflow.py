"""Exercise campaign routing and slice recovery against real throwaway Git repositories."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "tools/campaigns"
sys.path.insert(0, str(SRC))
import agent_hook
import agent_review
import github_pr
import policy
import report_status
spec = importlib.util.spec_from_file_location("campaign_git_cli", SRC / "campaign.py")
campaign = importlib.util.module_from_spec(spec)
spec.loader.exec_module(campaign)
sys.path.remove(str(SRC))


def cmd(*args):
    return campaign.run(campaign.parser().parse_args(args))


class CampaignGitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.root = self.directory / "work"
        self.root.mkdir()
        old = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        env = patch.dict(os.environ, {"BEAMNG_CAD_DEV_ROOT": str(self.directory)})
        env.start()
        self.addCleanup(env.stop)
        policy.git("init", "--initial-branch=main")
        policy.git("config", "user.name", "Fixture")
        policy.git("config", "user.email", "fixture@example.invalid")
        policy.git("config", "commit.gpgsign", "false")
        policy.git("init", "--bare", "--initial-branch=main", self.directory / "remote")
        policy.git("remote", "add", "origin", self.directory / "remote")
        Path("guide.md").write_text("Procedure\n")
        Path("old.txt").write_text("owned by the first area\n")
        self.create("first", "old.txt")
        self.create("second", "new.txt")
        self.commit("baseline")
        policy.git("push", "origin", "main")
        self.base = policy.git("rev-parse", "HEAD")

    def create(self, name, owned):
        return cmd("create", name, "--goal", "Audit fixture", "--acceptance", "Fixture passes",
                   "--first", "Inspect fixture", "--path", owned, "--check", name,
                   "--max-open", "1", "--procedure", "guide.md")

    def commit(self, msg):
        policy.git("add", ".")
        policy.git("commit", "-m", msg)
        return policy.git("rev-parse", "HEAD")

    def start(self, area, name):
        return cmd("start", area, name, "--outcome", name, "--acceptance", "fixture pass",
                   "--worktree", str(self.directory / name))

    def test_registered_report_sections_are_validated_at_the_candidate_revision(self):
        path = Path(policy.AREA, "first", "page.json")
        page = {"title": "Fixture", "summary": "Fixture measurements", "sections": [{"heading": "Load", "text": "10 N"}]}
        path.write_text(json.dumps(page))
        policy.at_revision(self.commit("tailor report"))
        del page["sections"][0]["text"]
        path.write_text(json.dumps(page))
        with self.assertRaisesRegex(ValueError, "page.json: each section"):
            policy.at_revision(self.commit("incomplete section"))

    def test_create_resume_dirty_isolation_and_limit(self):
        Path("unrelated").write_text("preserve")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.create("first", "old.txt")
        with self.assertRaisesRegex(ValueError, "outcome"):
            cmd("start", "first", "blank")
        row = self.start("first", "one")
        self.assertEqual(row, cmd("resume", "first", "one"))
        with self.assertRaisesRegex(ValueError, "limit reached"):
            self.start("first", "two")
        self.assertEqual("preserve", Path("unrelated").read_text())
        self.assertFalse((Path(row["worktree"]) / "unrelated").exists())
        self.assertEqual("fix/quick", self.start("fix", "quick")["branch"])

    def test_receipt_on_area_and_slice_resume(self):
        area = Path(policy.AREA) / "first"
        config = json.loads((area / "campaign.json").read_bytes())
        config["checkpoint"] = (area / "checkpoint.json").as_posix()
        (area / "campaign.json").write_text(json.dumps(config))
        archive = self.root / "private"
        archive.mkdir()
        score = archive / "score.json"
        raw = b'{"turn":{"pitch":2.4}}'
        digest = hashlib.sha256(raw).hexdigest()
        record = {"evidence": {"score.json": digest}, "resume_receipt": {
            "archive": "private", "path": "score.json", "measurements": {"pitch_deg": ["turn", "pitch"]}}}
        (area / "checkpoint.json").write_text(json.dumps({"continuation": "final.json",
                                                         "resume_receipt": {"path": "superseded"}}))
        (area / "final.json").write_text(json.dumps(record))
        Path(".gitignore").write_text("/private/\n")
        self.commit("pin a private score")
        policy.git("push", "origin", "main")
        self.start("first", "one")
        score.write_bytes(raw)
        expected = {"sha256": digest, "path": "score.json", "measurements": {"pitch_deg": 2.4}}
        for args in [("resume", "first"), ("resume", "first", "one")]:
            result = cmd(*args)
            self.assertEqual(result["verified_receipt"], expected)
            self.assertEqual(result["checkpoint"], (area / "final.json").as_posix())
            with self.assertRaisesRegex(ValueError, "Cannot read resume receipt.*score.json"):
                cmd(*args, "--evidence-root", str(self.directory / "empty"))
        self.assertNotIn("verified_receipt", cmd("resume", "second"))
        (area / "final.json").write_text(json.dumps({"continuation": "checkpoint.json"}))
        with self.assertRaisesRegex(ValueError, "Continuation cycle"):
            cmd("resume", "first")
        score.write_bytes(raw + b"\n")
        os.chdir(self.directory / "one")
        cmd("mark", "abandoned", "preserve the hold")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch.*score.json"):
            cmd("resume", "first", "one")
        self.assertEqual(cmd("status")["state"], "abandoned")

    def test_recover_remote_slice_checks_its_own_receipt_before_registration(self):
        area = Path(policy.AREA) / "first"
        config = json.loads((area / "campaign.json").read_bytes())
        config["checkpoint"] = (area / "remote.json").as_posix()
        (area / "campaign.json").write_text(json.dumps(config))
        raw = b'{"value":7}'
        digest = hashlib.sha256(raw).hexdigest()
        (area / "remote.json").write_text(json.dumps({
            "resume_receipt": {"path": "remote-score.json", "archive": "private",
                               "measurements": {"value": ["value"]}}, "evidence": {"remote-score.json": digest}}))
        remote = self.commit("receipt on the remote topic only")
        policy.git("push", "origin", "HEAD:refs/heads/first/recover")
        policy.git("switch", "--detach", self.base)
        path = self.directory / "recovered"
        args = ("resume", "first", "recover", "--outcome", "recover", "--acceptance", "verify",
                "--worktree", str(path), "--evidence-root", str(self.directory))
        with self.assertRaisesRegex(ValueError, "Cannot read resume receipt.*remote-score.json"):
            cmd(*args)
        self.assertFalse(path.exists())
        self.assertEqual(policy.git("branch", "--list", "first/recover"), "")
        self.assertEqual(cmd("audit")["active"], 0)
        (self.directory / "remote-score.json").write_bytes(raw)
        row = cmd(*args)
        self.assertEqual(policy.git("rev-parse", "HEAD", cwd=path), remote)
        self.assertEqual(row["verified_receipt"]["measurements"], {"value": 7})

    def test_documented_cli_and_hooks_leave_no_bytecode_in_worktree(self):
        project = SRC.parents[1]
        shutil.copytree(SRC, self.root / "tools/campaigns", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "areas"))
        for relative in (".codex/mochi-stop.py", "tools/mochi_campaign/archive_placement.py"):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(project / relative, target)

        env = os.environ.copy()
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        env.pop("PYTHONPYCACHEPREFIX", None)
        commands = [
            ["tools/campaigns/campaign.py", "audit", "--area", "first"],
            ["tools/campaigns/agent_hook.py"],
            [".codex/mochi-stop.py"],
        ]
        for command in commands:
            with self.subTest(script=command[0]):
                completed = subprocess.run([sys.executable, *command], env=env, text=True,
                                           input='{"hook_event_name":"Stop"}', capture_output=True)
                self.assertEqual(0, completed.returncode, completed.stderr)
                self.assertEqual([], list(self.root.rglob("__pycache__")))

    def test_both_rename_paths_and_base_policy(self):
        policy.git("mv", "old.txt", "new.txt")
        path = Path(policy.AREA) / "first/campaign.json"
        data = json.loads(path.read_bytes())
        data["checks"] = []
        path.write_text(json.dumps(data))
        self.commit("move and edit manifest")
        result = cmd("check", "--branch", "fix/change")
        self.assertEqual(["first", "second"], result["areas"])
        self.assertTrue({"first", "second"} <= set(result["checks"]))
        self.assertEqual(sorted(["old.txt", "new.txt", path.as_posix()]), result["paths"])
        with self.assertRaisesRegex(ValueError, "integration target"):
            cmd("check", "--target", "unregistered")

    def test_automatic_routes_use_the_committed_base_and_matching_bootstrap(self):
        path = Path(policy.AREA) / "first/campaign.json"
        data = json.loads(path.read_bytes())
        self.assertTrue(data["autoMerge"])
        data["autoMerge"] = False
        path.write_text(json.dumps(data))
        base = self.commit("manual landing on first area")
        self.create("third", "third.txt")
        self.commit("register third")
        for branch, expected in (("fix/quick", True), ("third/setup", True), ("typo/setup", False),
                                 ("third/unregistered", False), ("other/update", False)):
            with self.subTest(branch=branch):
                self.assertEqual(expected, policy.route(base, "HEAD", branch)["autoMerge"])
        data["autoMerge"] = True
        path.write_text(json.dumps(data))
        Path("old.txt").write_text("first area change")
        self.commit("proposed opt-in cannot overrule base hold")
        for branch in ("third/setup", "fix/manual", "first/update", "second/shared"):
            self.assertFalse(policy.route(base, "HEAD", branch)["autoMerge"])
        cmd("create", "fourth", "--goal", "Audit manual fixture", "--acceptance", "Passed",
            "--first", "Inspect fixture", "--path", "fourth.txt", "--procedure", "guide.md", "--manual-merge")
        previous = policy.git("rev-parse", "HEAD")
        self.commit("register opted-out campaign")
        self.assertFalse(policy.route(previous, "HEAD", "fourth/setup")["autoMerge"])

    def test_workflow_requires_current_verified_head(self):
        os.chdir(self.start("fix", "instant")["worktree"])
        Path("fix").write_text("correct result")
        with self.assertRaisesRegex(ValueError, "Commit"):
            cmd("mark", "ready", "pass")
        head = self.commit("independent fix")
        self.assertEqual(head, cmd("mark", "ready", "pass")["verified_head"])
        self.assertEqual("block", agent_hook.handle({"hook_event_name": "Stop"})["decision"])
        Path("fix").write_text("new revision")
        self.commit("changed after verification")
        api = LocalPR(self.base)
        with patch.object(campaign, "GitHub", return_value=api):
            with self.assertRaisesRegex(ValueError, "mark ready"):
                cmd("publish", "--body-file", "guide.md")
        cmd("mark", "blocked", "verify new head")
        self.assertEqual({}, agent_hook.handle({"hook_event_name": "Stop"}))

    def test_publish_retry_review_and_squash_land(self):
        os.chdir(self.start("first", "slice")["worktree"])
        Path("old.txt").write_text("change")
        head = self.commit("verified change")
        cmd("mark", "ready", "passed")
        first_verified = cmd("status")["verified"]
        api = LocalPR(self.base)
        with patch.object(campaign, "GitHub", return_value=api):
            self.assertTrue(cmd("publish", "--body-file", "guide.md")["pending"])
            self.assertEqual(first_verified, cmd("mark", "ready", "rechecked")["verified"])
            self.assertTrue(cmd("publish", "--body-file", "guide.md")["pending"])
            self.assertEqual(1, api.created)
            api.approved = True
            self.assertEqual([], cmd("land")["pending"])
            os.chdir(self.root)
            policy.git("merge", "--squash", head)
            landed = self.commit("reviewed and squash merged")
            policy.git("push", "origin", "main")
            api.pr.update(merged_at="2026-01-03T00:00:00Z", merge_commit_sha=landed, state="closed")
            os.chdir(self.directory / "slice")
            for _ in range(2):
                result = cmd("status", "--remote")
                self.assertEqual(("merged", landed), (result["state"], result["landed"]))
            self.assertNotEqual(head, landed)
            self.assertEqual([], cmd("audit")["slices"])
            self.assertEqual(1, cmd("audit", "--history")["merged"])
            os.chdir(self.root)
            with self.assertRaisesRegex(ValueError, "changed head, untracked or ignored"):
                (self.directory / "slice/notes").write_text("unfinished work")
                cmd("cleanup", "first", "slice")
            (self.directory / "slice/notes").unlink()
            self.assertEqual(landed, cmd("cleanup", "first", "slice")["landed"])
            self.assertFalse((self.directory / "slice").exists())
            self.assertEqual(landed, cmd("cleanup", "first", "slice")["landed"])
            reused = cmd("start", "fix", "reuse", "--worktree", str(self.directory / "slice"),
                         "--outcome", "Reuse clean location", "--acceptance", "Worktree exists")
            self.assertEqual("fix/reuse", reused["branch"])

    def test_owner_lands_verified_fix_after_trusted_policy_and_branch_protection(self):
        os.chdir(self.start("fix", "instant")["worktree"])
        Path("unowned.txt").write_text("verified one-off")
        head = self.commit("one-off fix")
        cmd("mark", "ready", "tested")
        api = LocalPR(self.base)
        checks = [{"context": n, "app_id": 15368} for n in sorted(policy.MINIMUM | {"campaign-policy"})]
        protected = {"required_status_checks": {"strict": True, "checks": checks},
                     "required_pull_request_reviews": {}, "enforce_admins": {"enabled": True}}
        statuses = []
        merges = []
        call, pages = api.call, api.pages

        def request(path, method="GET", data=None):
            if path == "branches/main/protection":
                return protected
            if method == "PUT":
                self.assertEqual(("pulls/1/merge", {"sha": head, "merge_method": "squash"}), (path, data))
                merges.append(head)
                policy.git("merge", "--squash", head, cwd=self.root)
                policy.git("commit", "-m", "protected squash merge", cwd=self.root)
                landed = policy.git("rev-parse", "HEAD", cwd=self.root)
                policy.git("push", "origin", "main", cwd=self.root)
                api.pr.update(merged_at="2026-01-03T00:00:00Z", merge_commit_sha=landed, state="closed")
                return {"merged": True, "sha": landed}
            return call(path, method, data)

        def rows(path, key=None):
            if path == f"commits/{head}/statuses":
                return statuses
            return pages(path, key)

        with patch.object(campaign, "GitHub", return_value=api), patch.object(api, "call", side_effect=request), \
                patch.object(api, "pages", side_effect=rows):
            cmd("publish", "--body-file", "guide.md")
            self.assertIn("independent human approval", cmd("land", "--merge")["pending"][0])
            # The independent reviewer shares this worktree with the landing coordinator.
            self.assertEqual("in-review", cmd("status")["state"])
            for event in ({"hook_event_name": "Stop"},
                          {"hook_event_name": "Stop", "session_id": "independent-reviewer"}):
                self.assertEqual({}, agent_hook.handle(event))
            api.approved = True
            for key, replacement in (("enforce_admins", {"enabled": False}),
                                     ("required_pull_request_reviews", None),
                                     ("required_status_checks", {"strict": False, "checks": checks}),
                                     ("required_status_checks", {"strict": True, "checks": checks[1:]}),
                                     ("required_status_checks", {"strict": True, "checks": [
                                         dict(c, app_id=-1) if c["context"] == "campaign-policy" else c
                                         for c in checks]})):
                with self.subTest(protection=key), patch.dict(protected, {key: replacement}):
                    with self.assertRaisesRegex(ValueError, "protection"):
                        cmd("land", "--merge")
            for state in ("missing", "pending", "error"):
                if state != "missing":
                    statuses.insert(0, {"context": "campaign-policy", "state": state})
                self.assertIn(f"campaign-policy is {state}", cmd("land", "--merge")["pending"][0])
            self.assertEqual([], merges)
            statuses.insert(0, {"context": "campaign-policy", "state": "success"})
            for _ in range(2):
                result = cmd("land", "--merge")
                self.assertEqual(("merged", policy.git("rev-parse", "origin/main")),
                                 (result["state"], result["landed"]))
                self.assertNotEqual(head, result["landed"])
            self.assertEqual([head], merges)

    def test_current_local_hold_survives_remote_readiness_and_merge(self):
        os.chdir(self.start("first", "held")["worktree"])
        Path("old.txt").write_text("revision under review")
        self.commit("ready for review")
        cmd("mark", "ready", "fixture passed")
        api = LocalPR(self.base)
        with patch.object(campaign, "GitHub", return_value=api):
            cmd("publish", "--body-file", "guide.md")
            api.approved = True
            inspect = campaign.inspect

            def put_on_hold(*args):
                result = inspect(*args)
                self.assertEqual([], result["pending"])
                result["policy"]["autoMerge"] = True
                cmd("mark", "blocked", "Wait for fixture sign-off")
                return result

            with patch.object(campaign, "inspect", side_effect=put_on_hold):
                result = cmd("land", "--merge")
                self.assertIn("local slice blocked: Wait for fixture sign-off", result["pending"])
            for state in ("blocked", "awaiting-evidence", "exploring"):
                with self.subTest(state=state):
                    cmd("mark", state, "Wait for fixture sign-off")
                    for args in (("status", "--remote"), ("land",)):
                        self.assertTrue(any("Wait for fixture sign-off" in reason
                                            for reason in cmd(*args)["pending"]))
                    row = cmd("status")
                    self.assertEqual((state, "Wait for fixture sign-off", None),
                                     (row["state"], row["next"], row["verified_head"]))
            cmd("mark", "ready", "Fixture sign-off received")
            self.assertEqual([], cmd("land")["pending"])
            Path("old.txt").write_text("unverified local change")
            self.assertTrue(any("clean current head" in reason for reason in cmd("land")["pending"]))

    def test_closed_and_abandoned_slices_release_quota_and_preserve_work(self):
        os.chdir(self.start("first", "closed")["worktree"])
        Path("old.txt").write_text("preserved change")
        head = self.commit("proposed change")
        cmd("mark", "ready", "tested")
        api = LocalPR(self.base)
        with patch.object(campaign, "GitHub", return_value=api):
            cmd("publish", "--body-file", "guide.md")
            Path("local-notes").write_text("retain these notes")
            api.pr["state"] = "closed"
            for _ in range(2):
                result = cmd("status", "--remote")
                self.assertEqual(("abandoned", None), (result["state"], result["verified_head"]))
            history = cmd("audit", "--area", "first", "--history")
            self.assertEqual((0, 0, 1), (history["active"], history["merged"], history["abandoned"]))
            self.assertEqual("first/closed", history["slices"][0]["branch"])
            self.assertEqual([], cmd("audit")["slices"])
            os.chdir(self.root)
            self.start("first", "replacement")
            api.pr["state"] = "open"
            os.chdir(self.directory / "closed")
            self.assertTrue(cmd("status", "--remote")["pending"])
            self.assertEqual("abandoned", cmd("status")["state"])
            with self.assertRaisesRegex(ValueError, "Resume"):
                cmd("mark", "exploring", "resume without admission")
            with self.assertRaisesRegex(ValueError, "limit reached"):
                cmd("resume", "first", "closed")
            os.chdir(self.directory / "replacement")
            cmd("mark", "abandoned", "Superseded by reopened PR")
            with self.assertRaisesRegex(ValueError, "use resume"):
                self.start("first", "closed")
            reopened = cmd("resume", "first", "closed")
            self.assertEqual(("exploring", None), (reopened["state"], reopened["verified_head"]))
            self.assertEqual(1, cmd("audit", "--area", "first")["active"])
            os.chdir(reopened["worktree"])
            self.assertEqual(head, policy.git("rev-parse", "HEAD"))
            self.assertEqual("retain these notes", Path("local-notes").read_text())

    def test_deleted_remote_topic_with_closed_pr_cannot_be_registered_again(self):
        closed = {"state": "closed", "merged_at": None}
        api = LocalPR(self.base)
        api.pr = closed

        def origin_on_github(*args, **kwargs):
            if args == ("remote", "get-url", "origin"):
                return "https://github.com/owner/fixture"
            return policy.git(*args, **kwargs)

        branch = "first/recycled"
        self.assertFalse(policy.git("ls-remote", "--heads", "origin", branch))
        with patch("slices.git", side_effect=origin_on_github), patch.object(github_pr, "GitHub", return_value=api):
            for merged_at in ("2026-01-03T00:00:00Z", None):
                closed["merged_at"] = merged_at
                with self.subTest(merged=bool(merged_at)):
                    with self.assertRaisesRegex(ValueError, "fresh slice ID"):
                        self.start("first", "recycled")
            policy.git("switch", "-c", branch)
            with self.assertRaisesRegex(ValueError, "fresh slice ID"):
                cmd("start", "first", "recycled", "--outcome", "Reuse", "--acceptance", "Preserved", "--adopt")
        self.assertEqual(0, cmd("audit")["active"])
        self.assertFalse((self.directory / "recycled").exists())

    def test_terminal_pr_must_belong_to_slice_and_cover_local_head(self):
        branch = "first/recycled"
        os.chdir(self.start("first", "recycled")["worktree"])
        Path("old.txt").write_text("new unpublished revision")
        head = self.commit("local work")
        cmd("mark", "ready", "tested")
        api = LocalPR(self.base)
        api.call("pulls", "POST", {"head": branch})
        api.pr.update(state="closed", merge_commit_sha=self.base)
        # An older registry created locally, before admission checked deleted topic refs.
        with patch.object(campaign, "GitHub", return_value=api):
            for merged_at in (None, "2026-01-03T00:00:00Z"):
                api.pr["merged_at"] = merged_at
                with self.subTest(unregistered_merged=bool(merged_at)):
                    with self.assertRaisesRegex(ValueError, "never registered"):
                        cmd("publish", "--body-file", "guide.md")
                    self.assertEqual(("ready", None), (cmd("status")["state"], cmd("status")["pr"]))
            api.pr.update(state="open", merged_at=None)
            cmd("publish", "--body-file", "guide.md")
            Path("old.txt").write_text("further local work")
            newer = self.commit("unpublished follow-up")
            policy.git("push", "origin", "--delete", branch)
            api.pr["state"] = "closed"
            for merged_at in (None, "2026-01-03T00:00:00Z"):
                api.pr["merged_at"] = merged_at
                with self.subTest(registered_merged=bool(merged_at)):
                    with self.assertRaisesRegex(ValueError, "unpublished work"):
                        cmd("status", "--remote")
                    self.assertEqual("in-review", cmd("status")["state"])
                    self.assertEqual(newer, policy.git("rev-parse", "HEAD"))
                    self.assertEqual(head, api.pr["head"]["sha"])
            os.chdir(self.root)
            with self.assertRaisesRegex(ValueError, "Confirm the shared merge"):
                cmd("cleanup", "first", "recycled")
            self.assertTrue((self.directory / "recycled").exists())

    def test_fresh_clone_without_local_main_and_moved_target(self):
        os.chdir(self.start("fix", "quick")["worktree"])
        Path("one").write_text("one")
        self.commit("one")
        cmd("mark", "ready", "tested")
        os.chdir(self.root)
        Path("two").write_text("two")
        self.commit("advance target")
        policy.git("push", "origin", "main")
        policy.git("branch", "-m", "other")
        os.chdir(self.directory / "quick")
        self.assertIsNone(cmd("audit")["localMainDivergence"])
        with patch.object(campaign, "GitHub", return_value=LocalPR(self.base)):
            with self.assertRaisesRegex(ValueError, "target moved"):
                cmd("publish", "--body-file", "guide.md")

    def test_default_audit_bounds_closed_history(self):
        os.chdir(self.start("fix", "history")["worktree"])
        with campaign.database() as db:
            for i in range(120):
                db.execute("INSERT INTO slices(branch,area,state,started) VALUES(?,?,?,?)",
                           (f"first/closed-{i}", "first", "merged", i))
        summary = cmd("audit", "--area", "first")
        self.assertEqual((120, []), (summary["merged"], summary["slices"]))
        self.assertEqual(8, len(cmd("audit", "--history")["slices"]))

    def test_recorded_findings_go_to_the_implementer_until_a_new_review(self):
        os.chdir(self.start("fix", "review-loop")["worktree"])
        Path("change").write_text("candidate")
        head = self.commit("ready for review")
        cmd("mark", "ready", "verified")
        api = LocalPR(self.base)
        api.repo = "fixture/project"
        with patch.object(campaign, "GitHub", return_value=api):
            cmd("publish", "--body-file", "guide.md")
            api.pr["head"]["repo"]["full_name"] = api.repo
            comments = []
            saved_call, saved_pages = api.call, api.pages
            def post(path, method="GET", data=None):
                if path == "issues/1/comments" and method == "POST":
                    receipt = dict(data, author_association="OWNER", html_url=api.pr["html_url"])
                    comments.append(receipt)
                    return receipt
                return saved_call(path, method, data)
            api.call = post
            api.pages = lambda path, key=None: comments if path == "issues/1/comments" else saved_pages(path, key)
            record = {"version": 1, "pr": 1, "base": self.base, "head": head, "reviewer": "merge",
                      "summary": "Inspected the diff", "checks": ["Ran the regression"],
                      "verdict": "changes-requested", "findings": ["Fix lost state", "Retain the result"]}
            file = self.directory / "receipt.json"
            file.write_text(json.dumps(record))
            for _ in range(2):
                task = cmd("record-review", "--file", str(file))["review_task"]
                self.assertEqual({"merge": record["findings"]}, task["findings"])
                self.assertEqual("changes-requested", task["state"])
            self.assertEqual(1, len(comments))
            self.assertEqual("block", agent_hook.handle({"hook_event_name": "Stop"})["decision"])
            self.assertEqual(head, cmd("status", "--remote")["review_task"]["head"])
            cmd("mark", "blocked", "waiting for fixture")
            self.assertEqual("blocked", cmd("record-review", "--file", str(file))["review_task"]["state"])
            self.assertEqual({}, agent_hook.handle({"hook_event_name": "Stop"}))
            Path("change").write_text("corrected")
            updated = self.commit("address both findings")
            cmd("mark", "ready", "verified updated head")
            api.pr["head"]["sha"] = updated
            self.assertNotIn("review_task", cmd("publish", "--body-file", "guide.md"))
            self.assertTrue(cmd("land")["pending"])
            record.update(head=updated, verdict="approved", findings=[])
            file.write_text(json.dumps(record))
            cmd("record-review", "--file", str(file))
            self.assertEqual([], cmd("land")["pending"])

    def test_exact_review_and_required_jobs(self):
        pr = {"number": 3, "base": {"sha": "b"*40}, "head": {"sha": "a"*40},
              "state": "open", "draft": False, "user": {"login": "author"}}
        rules = {"reviewers": ["area-owner"], "checks": ["native"]}
        def review(login, head, state="APPROVED"):
            return {"user": {"login": login}, "author_association": "COLLABORATOR",
                    "commit_id": "a"*40 if head == "abc" else head, "state": state}
        checks = [{"policyName": "native", "head_sha": "a"*40, "conclusion": "success"}]
        receipt = {"version": 1, "reviewer": "regression-review", "head": "a"*40, "base": "b"*40,
                   "pr": 3, "verdict": "approved", "summary": "Inspected fixture and gate",
                   "checks": ["Verified fixture scoring"], "findings": []}
        def comment(record, author="OWNER"):
            return {"body": agent_review.body(record), "author_association": author}
        signed = [comment(receipt)]
        for reviews, jobs in [([review("author", "abc")], checks),
                              ([review("area-owner", "old")], checks),
                              ([review("area-owner", "abc")], []),
                              ([review("area-owner", "abc")], [dict(checks[0], head_sha="old")]),
                              ([review("area-owner", "abc"), review("peer", "abc","CHANGES_REQUESTED")], checks)]:
            self.assertTrue(github_pr.verdict(pr, rules, reviews, jobs, signed))
        reviews = [review("area-owner", "abc")]
        self.assertEqual([], github_pr.verdict(pr, rules, reviews, checks, signed))
        one_account = dict(rules, reviewers=["agent:regression-review"])
        self.assertEqual([], github_pr.verdict(pr, one_account, [], checks, signed))
        for invalid in [[], [comment(receipt, "NONE")], [comment(dict(receipt, base="c"*40))],
                        [comment(dict(receipt, head="c"*40))], [comment(dict(receipt, pr=5))],
                        signed + [comment(dict(receipt, verdict="changes-requested", findings=["Fix scoring"]))]]:
            self.assertTrue(github_pr.verdict(pr, one_account, [], checks, invalid))

    def test_expired_integration_and_archived_area(self):
        path = Path(policy.AREA) / "first/campaign.json"
        data = json.loads(path.read_bytes())
        data["integration"] = {"branch": "integration/pilot", "owner": "first",
                               "gate": "both fixture checks pass", "expires": "2000-01-01"}
        path.write_text(json.dumps(data))
        self.commit("integration policy")
        policy.git("push", "origin", "main")
        with self.assertRaisesRegex(ValueError, "integration target"):
            cmd("check", "--branch", "first/test", "--target", "integration/pilot")
        data["archived"] = True
        path.write_text(json.dumps(data))
        self.commit("archive area")
        policy.git("push", "origin", "main")
        with self.assertRaisesRegex(ValueError, "archived"):
            self.start("first", "new")

    def test_independent_human_review_works_without_ai_and_blocks_ineligible_reviews(self):
        pr = {"number": 3, "base": {"sha": "b"*40}, "head": {"sha": "a"*40},
              "state": "open", "draft": False, "user": {"login": "author"}}
        rules = {"reviewers": [], "checks": ["python"]}
        checks = [{"policyName": "python", "head_sha": "a"*40, "conclusion": "success"}]
        approval = {"user": {"login": "peer", "type": "User"}, "author_association": "COLLABORATOR",
                    "commit_id": "a"*40, "state": "APPROVED"}
        unavailable_ai = [{"author_association": "NONE", "body": "Review quota exhausted"}]
        self.assertEqual([], github_pr.verdict(pr, rules, [approval], checks, unavailable_ai))
        for invalid in [dict(approval, user={"login": "author", "type": "User"}),
                        dict(approval, user={"login": "automation", "type": "Bot"}),
                        dict(approval, user={"login": "automation[bot]"}),
                        dict(approval, author_association="CONTRIBUTOR"),
                        dict(approval, author_association="NONE"),
                        dict(approval, commit_id="c"*40), dict(approval, state="DISMISSED")]:
            with self.subTest(review=invalid):
                self.assertTrue(github_pr.verdict(pr, rules, [invalid], checks))
        self.assertTrue(github_pr.verdict(pr, rules,
            [approval, dict(approval, state="DISMISSED")], checks))
        self.assertTrue(github_pr.verdict(pr, rules,
            [approval, dict(approval, user={"login": "another"}, state="CHANGES_REQUESTED")], checks))
        self.assertTrue(github_pr.verdict(pr, rules, [approval], [dict(checks[0], conclusion="skipped")]))
        self.assertTrue(github_pr.verdict(pr, dict(rules, reviewers=["domain-owner"]), [approval], checks))

    def test_owner_authorization_and_current_agent_findings_remain_required(self):
        pr = {"number": 3, "base": {"sha": "b"*40}, "head": {"sha": "a"*40},
              "state": "open", "draft": False, "user": {"login": "author"}}
        rules = {"reviewers": [], "checks": []}
        record = {"version": 1, "pr": 3, "base": "b"*40, "head": "a"*40, "reviewer": "merge",
                  "verdict": "approved", "summary": "Independent review", "checks": ["Read the diff"], "findings": []}
        receipt = {"author_association": "OWNER", "body": agent_review.body(record)}
        self.assertEqual([], github_pr.verdict(pr, rules, [], [], [receipt]))
        for unauthorized in [dict(receipt, author_association="MEMBER"),
                             dict(receipt, author_association="NONE"), dict(receipt, user={"type": "Bot"})]:
            self.assertTrue(github_pr.verdict(pr, rules, [], [], [unauthorized]))
        approval = {"user": {"login": "peer"}, "author_association": "COLLABORATOR",
                    "commit_id": "a"*40, "state": "APPROVED"}
        finding = dict(receipt, body=agent_review.body(dict(record, verdict="changes-requested", findings=["Fix the gate"])))
        self.assertTrue(github_pr.verdict(pr, rules, [approval], [], [finding]))

    def test_metadata_bridge_refreshes_former_shared_heads_and_ignores_untrusted_agent_requests(self):
        class OpenPRs:
            def pages(self, path):
                self.path = path
                return [{"number": 1, "base": {"ref": "main"}},
                        {"number": 2, "base": {"ref": "integration/pilot"}},
                        {"number": 3, "base": {"ref": "feature/stack"}}]
        api = OpenPRs()
        event = {"workflow_run": {"name": "Campaign review updated", "pull_requests": []}}
        self.assertEqual([1, 2], report_status.candidates(api, event))
        self.assertEqual("pulls?state=open", api.path)
        # Events from unsupported targets still wake the bridge: they can create
        # or remove a duplicate head that blocks an eligible main PR.
        event["workflow_run"]["pull_requests"] = [{"number": 3, "base": {"ref": "feature/stack"}}]
        event["workflow_run"]["event"] = "pull_request"
        self.assertEqual([1, 2], report_status.candidates(api, event))
        bridge = (SRC.parents[1] / ".github/workflows/campaign-review.yml").read_text()
        pr_trigger = bridge.split("  pull_request:\n", 1)[1].split("  pull_request_review:", 1)[0]
        self.assertNotIn("branches:", pr_trigger)
        for action in ("opened", "closed", "edited", "synchronize"):
            self.assertIn(action, pr_trigger)
        for body in ("@codex review", "Run a paid review", "/agent-review"):
            self.assertEqual([], report_status.candidates(None,
                {"issue": {"number": 7, "pull_request": {}}, "comment": {"body": body, "author_association": "NONE"}}))

    def test_reporter_posts_error_on_fetch_failure_and_does_not_post_after_pr_moves(self):
        pr = {"number": 7, "state": "open", "base": {"ref": "main", "sha": "b"*40},
              "head": {"sha": "a"*40}}
        from unittest.mock import Mock
        for moved in (False, True):
            with self.subTest(moved=moved):
                api = Mock(repo="owner/repository")
                current = dict(pr, head={"sha": "c"*40}) if moved else pr
                api.call.side_effect = [pr, current, {}]
                with patch.object(report_status, "git", side_effect=ValueError("fetch failed")), \
                        patch.dict(os.environ, {"GITHUB_RUN_ID": "123"}):
                    with self.assertRaisesRegex(ValueError, "fetch failed"):
                        report_status.report(api, 7)
                self.assertEqual(2 if moved else 3, api.call.call_count)
                if not moved:
                    args = api.call.call_args.args
                    self.assertEqual("statuses/" + "a"*40, args[0])
                    self.assertEqual("error", args[2]["state"])

    def test_full_policy_requires_actual_work_even_if_omission_aggregates_succeed(self):
        import verification_scope
        pr = {"number": 3, "base": {"sha": "b"*40}, "head": {"sha": "a"*40},
              "state": "open", "draft": False, "user": {"login": "author"}}
        approval = {"user": {"login": "peer"}, "author_association": "COLLABORATOR",
                    "commit_id": "a"*40, "state": "APPROVED"}
        jobs = [{"policyName": name, "head_sha": "a"*40, "conclusion": "success"}
                for name in verification_scope.FULL_CHECKS]
        full = {"reviewers": [], "checks": sorted(verification_scope.FULL_CHECKS)}
        prose = dict(full, checks=sorted(verification_scope.PROSE_CHECKS))
        self.assertEqual([], github_pr.verdict(pr, full, [approval], jobs))
        for worker in ("add-in-build", "python-tests", "installer.yml/package-build"):
            skipped = [dict(job, conclusion="skipped") if job["policyName"] == worker else job for job in jobs]
            self.assertTrue(github_pr.verdict(pr, full, [approval], skipped))
            self.assertEqual([], github_pr.verdict(pr, prose, [approval], skipped))

    def test_reporter_routes_events_to_the_same_pr(self):
        events = [{"pull_request": {"number": 7}},
                  {"issue": {"number": 7, "pull_request": {}}, "comment": {"body": "/campaign-check"}},
                  {"workflow_run": {"pull_requests": [{"number": 7}]}}]
        for event in events:
            self.assertEqual([7], report_status.candidates(None, event))
        self.assertEqual([], report_status.candidates(None, {
            "issue": {"number": 7}, "comment": {"body": "/campaign-check"}}))

    def test_qualified_verify_alias_preserves_both_requirements(self):
        api = LocalPR(self.base)
        api.call("pulls", "POST", {"head": "fix/alias"})
        jobs = github_pr.workflow_jobs(api, api.pr, ["python", "verify.yml/python"])
        self.assertEqual({"python", "verify.yml/python"}, {j["policyName"] for j in jobs})

    def test_custom_check_needs_workflow_completion_subscription(self):
        Path(".gitattributes").write_bytes(b"* -text\n")
        workflows = Path(".github/workflows")
        workflows.mkdir(parents=True)
        (workflows / "native.yml").write_bytes(b"name: Native fixture\r\n")
        reporter = workflows / "campaign-policy.yml"
        def listen(names):
            text = "on:\r\n  workflow_run:\r\n    workflows: " + json.dumps(names) + "\r\n"
            reporter.write_bytes(text.encode())
        listen(["Verify"])
        path = Path(policy.AREA) / "first/campaign.json"
        config = json.loads(path.read_bytes())
        config["checks"] = ["native.yml/fixture"]
        path.write_text(json.dumps(config))
        self.commit("native verifier")
        with self.assertRaisesRegex(ValueError, "workflow_run list"):
            cmd("check")
        listen(["Verify", "Native fixture"])
        self.commit("subscribe to native results")
        cmd("check")

    def test_shared_head_on_another_open_pr_blocks_success(self):
        api = LocalPR(self.base)
        pr = api.call("pulls", "POST", {"head": "fix/alias"})
        api.approved = True
        pages = api.pages
        def duplicate(path, key=None):
            if path == "pulls?state=open":
                return [pr, dict(pr, number=2)]
            return pages(path, key)
        with patch.object(api, "pages", side_effect=duplicate):
            result = github_pr.inspect(api, pr, self.base, self.base)
        self.assertTrue(any("share this head" in r for r in result["pending"]))


class LocalPR:
    """Fake only the hosted API. Branch pushes, fetches and squash merges use real Git."""
    def __init__(self, base):
        self.base = base
        self.pr = None
        self.created = 0
        self.approved = False

    def find(self, branch, target):
        return self.pr

    def call(self, path, method="GET", data=None):
        if method == "POST":
            self.created += 1
            self.pr = {"number": 1, "state": "open", "draft": False, "merged_at": None,
                       "html_url": "https://example.invalid/pull/1", "user": {"login": "author"},
                       "created_at": "2026-01-02T00:00:00Z", "base": {"sha": self.base, "ref": "main"},
                       "head": {"sha": policy.git("rev-parse", "HEAD"), "ref": data["head"],
                                "repo": {"id": 1}}}
        return self.pr

    def pages(self, path, key=None):
        head = self.pr["head"]["sha"]
        if path == "pulls?state=open":
            return [self.pr]
        if path.endswith("/reviews"):
            return [{"state": "APPROVED", "commit_id": head, "author_association": "COLLABORATOR",
                     "user": {"login": "peer"}}] if self.approved else []
        if path.endswith("/comments"):
            receipt = {"version": 1, "pr": 1, "base": self.base, "head": head, "reviewer": "agent-review",
                       "summary": "Reviewed complete diff", "checks": ["Verified fixture"],
                       "findings": [], "verdict": "approved"}
            return [{"author_association": "OWNER", "body": agent_review.body(receipt)}] if self.approved else []
        if key == "workflow_runs":
            assert "event=pull_request" in path
            return [{"id": 2, "run_attempt": 3, "head_sha": head, "head_branch": self.pr["head"]["ref"],
                     "head_repository": {"id": 1}, "pull_requests": [{"number": 1}]}]
        assert path == "actions/runs/2/attempts/3/jobs"
        return [{"name": name, "head_sha": head, "conclusion": "success"}
                for name in sorted(policy.MINIMUM | {"first", "scope", "project-map", "package", "add-in-build", "python-tests", "package-build"})]


if __name__ == "__main__":
    unittest.main()
