"""Exercise trusted-base CI classification and the actual required-job shell gates."""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/campaigns"))
from git_tree import git
import verification_scope
import policy
sys.path.remove(str(ROOT / "tools/campaigns"))


class VerificationScopeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        previous = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)
        git("init", "--initial-branch=main")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "commit.gpgsign", "false")
        shutil.copyfile(ROOT / "project-map.schema.json", self.root / "project-map.schema.json")
        self.map = {
            "schemaVersion": 1,
            "verificationProfiles": {"prose": {"description": "Plain Markdown"},
                                     "full": {"description": "All checks"}},
            "rules": [
                {"path": "docs/", "role": "handbook", "responsibility": "Guides", "verificationProfiles": ["prose"]},
                {"path": "src/", "role": "add-in", "responsibility": "Application", "verificationProfiles": ["full"]},
                {"path": "AGENTS.md", "role": "build", "responsibility": "Policy", "verificationProfiles": ["full"]},
            ],
        }
        self.write_map()
        for path, content in {"docs/guide.md": "# Guide\n\nOriginal words.\n",
                              "docs/interactive.mdx": "# Interactive\n",
                              "src/worker.py": "value = 1\n", "AGENTS.md": "Policy\n"}.items():
            self.write(path, content)
        self.base = self.commit()

    def write(self, path, text):
        file = Path(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def write_map(self):
        self.write("project-map.json", json.dumps(self.map))

    def commit(self):
        git("add", ".")
        git("commit", "-m", "Fixture change")
        return git("rev-parse", "HEAD")

    def scope(self):
        return verification_scope.classify(self.base, self.commit())

    def test_existing_prose_keeps_content_and_handbook_without_native_or_installer(self):
        self.write("docs/guide.md", "# Guide\n\nRevised words.\n")
        result = self.scope()
        self.assertFalse(result["full"])
        self.assertEqual({"docs/guide.md": "prose"}, result["paths"])
        self.assertEqual(verification_scope.PROSE_CHECKS, set(result["checks"]))

    def test_mixed_and_engineering_changes_combine_every_requirement(self):
        for mixed in (False, True):
            with self.subTest(mixed=mixed):
                git("reset", "--hard", self.base)
                self.write("src/worker.py", "value = 2\n")
                if mixed:
                    self.write("docs/guide.md", "# Guide\n\nUpdated guide.\n")
                result = self.scope()
                self.assertTrue(result["full"])
                self.assertEqual(verification_scope.FULL_CHECKS, set(result["checks"]))
                self.assertEqual(["full", "prose"] if mixed else ["full"], result["profiles"])

    def test_new_removed_renamed_and_unclassified_paths_require_full_checks(self):
        for operation in ("new", "remove", "rename", "unclassified"):
            with self.subTest(operation=operation):
                git("reset", "--hard", self.base)
                if operation == "new":
                    self.write("docs/new.md", "# New guide\n")
                elif operation == "remove":
                    Path("docs/guide.md").unlink()
                elif operation == "rename":
                    Path("docs/guide.md").rename("docs/moved.md")
                else:
                    self.write("unknown.md", "# Unknown\n")
                result = self.scope()
                self.assertTrue(result["full"])
                if operation == "rename":
                    self.assertEqual({"docs/guide.md", "docs/moved.md"}, set(result["paths"]))

    def test_executable_content_modes_and_policy_never_use_the_prose_route(self):
        cases = [("docs/interactive.mdx", "# Updated\n"),
                 ("docs/guide.md", "<script>run()</script>"),
                 ("docs/guide.md", "<\niframe src='example'></iframe>"),
                 ("docs/guide.md", "import Component from './component.js'"),
                 ("AGENTS.md", "Updated policy\n")]
        for path, content in cases:
            with self.subTest(path=path, content=content):
                git("reset", "--hard", self.base)
                self.write(path, content)
                self.assertTrue(self.scope()["full"])
        git("reset", "--hard", self.base)
        git("update-index", "--chmod=+x", "docs/guide.md")
        git("commit", "-m", "Executable Markdown")
        self.assertTrue(verification_scope.classify(self.base, "HEAD")["full"])
        git("reset", "--hard", self.base)
        if hasattr(os, "symlink") and os.name != "nt":
            Path("docs/guide.md").unlink()
            Path("docs/guide.md").symlink_to("../src/worker.py")
            self.assertTrue(self.scope()["full"])

    def test_candidate_map_cannot_reclassify_its_own_code_or_policy(self):
        self.map["rules"][1]["verificationProfiles"] = ["prose"]
        self.write_map()
        self.write("src/worker.py", "value = 2\n")
        self.write("docs/guide.md", "# Updated\n")
        result = self.scope()
        self.assertEqual("full", result["paths"]["project-map.json"])
        self.assertEqual("full", result["paths"]["src/worker.py"])
        self.assertEqual("prose", result["paths"]["docs/guide.md"])

    def test_frontmatter_is_unchanged_in_the_prose_route_including_bom_and_toml(self):
        for prefix, delimiter in (("", "---"), ("\ufeff", "---"), ("\n\n", "---"), ("", "+++")):
            title = 'title = "Guide"' if delimiter == '+++' else 'title: Guide'
            header = prefix + delimiter + '\n' + title + '\n' + delimiter + '\n'
            with self.subTest(prefix=prefix, delimiter=delimiter):
                self.assertTrue(verification_scope.prose_change(header + '# Guide\n', header + '# Changed prose\n'))
                self.assertFalse(verification_scope.prose_change(header + '# Guide\n', '# Guide\n'))
                self.assertFalse(verification_scope.prose_change('# Guide\n', header + '# Guide\n'))
                self.assertFalse(verification_scope.prose_change(header + '# Guide\n', header.replace('Guide', 'New title') + '# Guide\n'))
        script = '---\ntitle: Guide\nhead:\n  - tag: script\n    content: console.log("fixture");\n---\n# Guide\n'
        self.assertFalse(verification_scope.prose_change('# Guide\n', script))
        self.assertFalse(verification_scope.prose_change('---\ntitle: Guide\n---\n# Guide\n', script))
        self.assertFalse(verification_scope.prose_change('\ufeff' + script, script))
        self.assertFalse(verification_scope.prose_change('---\nunterminated', '---\nstill unterminated'))

    def register_area(self, *, checks=(), paths=("AGENTS.md",)):
        config = {"id": "guard", "version": 1, "goal": "Fixture", "acceptance": "Fixture",
                  "paths": list(paths), "sharedPaths": [], "checks": list(checks), "reviewers": [],
                  "archived": False, "autoMerge": True, "warnHours": 24, "warnPaths": 30, "maxOpen": 3,
                  "integration": {"branch": "integration/pilot", "owner": "guard", "gate": "Fixture", "expires": "2099-01-01"},
                  "procedure": "docs/guide.md", "checkpoint": "docs/guide.md"}
        self.write("tools/campaigns/areas/guard/campaign.json", json.dumps(config))

    def test_ci_and_reporter_share_main_policy_for_divergent_integration_map(self):
        self.register_area()
        main = self.commit()
        git("update-ref", "refs/remotes/origin/main", main)
        self.map["rules"][2]["verificationProfiles"] = ["prose"]
        self.write_map()
        integration = self.commit()
        self.write("AGENTS.md", "Changed policy\n")
        head = self.commit()
        # This is the unsafe result if CI trusted the integration branch's map.
        self.assertFalse(verification_scope.classify(integration, head)["full"])
        for event, branch in (("pull_request", "fix/topic"), ("push", "integration/pilot")):
            with self.subTest(event=event, branch=branch):
                expected = policy.route(integration, head, branch, "integration/pilot")
                self.assertTrue(expected["verification"]["full"])
                cli = subprocess.run([sys.executable, str(ROOT / "tools/campaigns/verification_scope.py"),
                    "--base", integration, "--head", head, "--branch", branch, "--target", "integration/pilot"],
                    capture_output=True, text=True, check=True)
                self.assertEqual(expected, json.loads(cli.stdout))
        for filename in ("verify.yml", "installer.yml"):
            workflow = (ROOT / ".github/workflows" / filename).read_text()
            self.assertIn("base.ref == 'main' && github.event.pull_request.base.sha || 'refs/heads/main'", workflow)
            self.assertIn('--branch "$HEAD_BRANCH" --target "$TARGET_BRANCH"', workflow)
        verify = (ROOT / ".github/workflows/verify.yml").read_text()
        self.assertIn("github.event.pull_request.base.ref || (startsWith(github.ref, 'refs/heads/integration/') && github.ref_name) || 'main'", verify)

    def test_campaign_requirements_trigger_work_for_prose_and_branch_ownership(self):
        for paths, branch in ((["docs/*"], "docs/topic"), (["src/*"], "guard/topic")):
            with self.subTest(paths=paths, branch=branch):
                git("reset", "--hard", self.base)
                self.register_area(checks=["add-in", "python"], paths=paths)
                base = self.commit()
                self.write("docs/guide.md", "# Updated prose\n")
                head = self.commit()
                self.assertFalse(verification_scope.classify(base, head)["full"])
                plan = policy.route(base, head, branch)
                self.assertTrue(plan["verification"]["full"])
                self.assertTrue({"add-in-build", "python-tests"} <= set(plan["checks"]))
                cli = subprocess.run([sys.executable, str(ROOT / "tools/campaigns/verification_scope.py"),
                    "--base", base, "--head", head, "--branch", branch], capture_output=True, text=True, check=True)
                self.assertEqual(plan, json.loads(cli.stdout))

    def test_more_specific_rule_and_unknown_profile_are_conservative(self):
        for profiles in (["full"], ["prose", "full"], ["future"]):
            with self.subTest(profiles=profiles):
                git("reset", "--hard", self.base)
                document = copy.deepcopy(self.map)
                document["verificationProfiles"]["future"] = {"description": "Not implemented"}
                document["rules"].append({"path": "docs/guide.md", "role": "handbook",
                    "responsibility": "Specific guide", "verificationProfiles": profiles})
                self.write("project-map.json", json.dumps(document))
                base = self.commit()
                self.write("docs/guide.md", "# Updated\n")
                self.assertTrue(verification_scope.classify(base, self.commit())["full"])

    def test_missing_map_is_full_and_invalid_base_map_or_revision_fails_closed(self):
        Path("project-map.json").unlink()
        legacy = self.commit()
        self.write("docs/guide.md", "# Updated\n")
        self.assertTrue(verification_scope.classify(legacy, self.commit())["full"])
        self.write("project-map.json", "{broken")
        invalid = self.commit()
        self.write("docs/guide.md", "# Another update\n")
        head = self.commit()
        with self.assertRaises(ValueError):
            verification_scope.classify(invalid, head)
        with self.assertRaises(ValueError):
            verification_scope.classify("missing-base", head)
        output = self.root / "github-output"
        failed = subprocess.run([sys.executable, str(ROOT / "tools/campaigns/verification_scope.py"),
            "--base", "missing-base", "--head", head, "--github-output", str(output)], capture_output=True)
        self.assertNotEqual(0, failed.returncode)
        self.assertFalse(output.exists(), "Failed classification must not publish a skip decision")

    def test_empty_diff_is_conservative(self):
        self.assertTrue(verification_scope.classify(self.base, self.base)["full"])

    @unittest.skipIf(os.name == "nt", "The scope job executes bash on Ubuntu")
    def test_release_and_manual_installer_scope_forces_packaging_even_with_a_valid_base(self):
        source = (ROOT / ".github/workflows/installer.yml").read_text()
        scope = source.split("\n  scope:\n", 1)[1].split("\n  package-build:\n", 1)[0]
        self.assertIn("github.ref_type == 'tag' || github.event_name == 'workflow_dispatch'", scope)
        script = "\n".join(line[10:] for line in scope.split("        run: |\n", 1)[1].splitlines())
        self.write("tools/campaigns/verification_scope.py", "raise RuntimeError('Release must force full work')\n")
        output = self.root / "github-output"
        result = subprocess.run(["bash", "-e", "-c", script], capture_output=True,
            env=dict(os.environ, FORCE_FULL="true", BASE_SHA=self.base, HEAD_SHA=self.base,
                     PR_NUMBER="", HEAD_BRANCH="v1.0.0", TARGET_BRANCH="main", GITHUB_OUTPUT=str(output)))
        self.assertEqual(0, result.returncode, result.stderr.decode())
        self.assertEqual("full=true\n", output.read_text())

    @unittest.skipIf(os.name == "nt", "The aggregate jobs execute bash on Ubuntu")
    def test_actual_required_job_gates_reject_failed_missing_or_skipped_required_work(self):
        for filename, job in (("verify.yml", "add-in"), ("verify.yml", "python"), ("installer.yml", "package")):
            source = (ROOT / ".github/workflows" / filename).read_text()
            start = source.index(f"\n  {job}:\n")
            following = source[start + len(f"\n  {job}:\n"):]
            block = re.split(r"\n  [a-z][a-z-]*:\n", following, maxsplit=1)[0]
            script = block.split("        run: |\n", 1)[1]
            script = "\n".join(line[10:] for line in script.splitlines())
            for scope, full, build, expected in [
                ("success", "true", "success", 0), ("success", "false", "skipped", 0),
                ("failure", "false", "skipped", 1), ("cancelled", "false", "skipped", 1),
                ("success", "", "skipped", 1), ("success", "true", "skipped", 1),
                ("success", "true", "failure", 1), ("success", "true", "cancelled", 1),
            ]:
                with self.subTest(workflow=filename, scope=scope, full=full, build=build):
                    result = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script],
                        env=dict(os.environ, SCOPE_RESULT=scope, MAP_RESULT="success", FULL=full,
                                 BUILD_RESULT=build, BENCHMARK_RESULT=build, WINDOWS_RESULT=build,
                                 DESKTOP_RESULT=build), capture_output=True)
                    self.assertEqual(expected, result.returncode, result.stderr.decode())
            if job == "package":
                for desktop in ("", "skipped", "failure", "cancelled"):
                    result = subprocess.run(["bash", "-e", "-c", script], capture_output=True,
                        env=dict(os.environ, SCOPE_RESULT="success", FULL="true",
                                 BUILD_RESULT="success", DESKTOP_RESULT=desktop))
                    self.assertNotEqual(0, result.returncode)
            if job == "python":
                # The generic Python suite cannot hide a missing, skipped or
                # unsuccessful production benchmark behind its own success.
                for key in ("BENCHMARK_RESULT", "WINDOWS_RESULT"):
                    for benchmark in ("", "skipped", "failure", "cancelled"):
                        with self.subTest(workflow=filename, key=key, benchmark=benchmark):
                            env = dict(os.environ, SCOPE_RESULT="success", MAP_RESULT="success", FULL="true",
                                       BUILD_RESULT="success", BENCHMARK_RESULT="success", WINDOWS_RESULT="success")
                            env[key] = benchmark
                            result = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script],
                                env=env, capture_output=True)
                            self.assertNotEqual(0, result.returncode)
                result = subprocess.run(["bash", "-e", "-c", script], capture_output=True,
                    env=dict(os.environ, SCOPE_RESULT="success", MAP_RESULT="failure", FULL="false",
                             BUILD_RESULT="skipped", BENCHMARK_RESULT="skipped", WINDOWS_RESULT="skipped"))
                self.assertNotEqual(0, result.returncode)


if __name__ == "__main__":
    unittest.main()
