"""Exercise installer channels, MSI ordering and resumable release publication."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
import build_identity
import publish_release
sys.path.remove(str(ROOT / "installer"))

COMMIT = "a" * 40
PR_HEAD = "b" * 40


def environment(**overrides):
    values = {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "push",
              "GITHUB_REF": "refs/heads/main", "GITHUB_REF_NAME": "main", "GITHUB_REF_TYPE": "branch",
              "GITHUB_RUN_ID": "7890", "GITHUB_RUN_NUMBER": "123", "GITHUB_RUN_ATTEMPT": "1",
              "GITHUB_REPOSITORY": "mcneds/BeamNG.cad"}
    values.update(overrides)
    return values


class IdentityTests(unittest.TestCase):
    def test_only_exact_pushed_version_tags_are_releases(self):
        cases = [
            ({}, "development", "main"),
            ({"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/67/merge",
              "PR_NUMBER": "67", "PR_HEAD_SHA": PR_HEAD}, "development", "pr"),
            ({"GITHUB_EVENT_NAME": "workflow_dispatch"}, "development", "manual"),
            ({"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF_TYPE": "tag",
              "GITHUB_REF": "refs/tags/v1.2.3", "GITHUB_REF_NAME": "v1.2.3"}, "development", "manual"),
            ({"GITHUB_REF_TYPE": "tag", "GITHUB_REF": "refs/tags/v1.2.3",
              "GITHUB_REF_NAME": "v1.2.3"}, "release", "release"),
        ]
        for overrides, channel, purpose in cases:
            with self.subTest(purpose=purpose, overrides=overrides):
                result = build_identity.resolve_identity(environment(**overrides), COMMIT, False)
                self.assertEqual((channel, purpose), (result["channel"], result["purpose"]))
                self.assertIn("r123-a1-gaaaaaaaaaaaa", result["artifact_name"])
                self.assertEqual(COMMIT, result["source_commit"])
                self.assertEqual("1.2.3" if channel == "release" else "0.123.1", result["version"])
                if channel == "release":
                    self.assertEqual("BeamNG.cad-x64.msi", result["msi_name"])
                else:
                    self.assertIn("development-", result["msi_name"])
                    self.assertEqual("BeamNG.cad Development", result["product_name"])

    def test_preview_identifies_built_merge_separately_from_pr_head(self):
        result = build_identity.resolve_identity(environment(GITHUB_EVENT_NAME="pull_request",
            GITHUB_REF="refs/pull/67/merge", PR_NUMBER="67", PR_HEAD_SHA=PR_HEAD), COMMIT, False)
        self.assertEqual(COMMIT, result["source_commit"])
        self.assertEqual(PR_HEAD, result["pull_request_head"])
        self.assertEqual(67, result["pull_request"])
        self.assertIn("development-pr-67-r123-a1-gaaaaaaaaaaaa", result["msi_name"])

    def test_version_rollover_rerun_and_old_run_ordering(self):
        cases = [("1", "1", "0.1.1"), ("123", "2", "0.123.2"),
                 ("255", "65535", "0.255.65535"), ("256", "1", "1.0.1"),
                 ("65535", "65535", "255.255.65535")]
        for run, attempt, expected in cases:
            self.assertEqual(expected, build_identity.development_version(run, attempt))
        versions = [tuple(map(int, build_identity.development_version(*case).split(".")))
                    for case in [("123", "1"), ("123", "2"), ("123", "65535"), ("124", "1")]]
        self.assertEqual(sorted(set(versions)), versions)
        for run, attempt in [("0", "1"), ("65536", "1"), ("1", "65536"), ("1", "0"), ("1", "bad")]:
            with self.subTest(run=run, attempt=attempt), self.assertRaises(ValueError):
                build_identity.development_version(run, attempt)

    def test_invalid_tags_and_missing_metadata_fail_before_build(self):
        for tag in ["v0.0.0", "v1.2", "v1.2.3.4", "v01.2.3", "v1.2.3-beta", "v256.0.0", "v1.256.0", "v1.2.65536"]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                build_identity.resolve_identity(environment(GITHUB_REF_TYPE="tag",
                    GITHUB_REF=f"refs/tags/{tag}", GITHUB_REF_NAME=tag), COMMIT, False)
        for key in ["GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_RUN_NUMBER", "GITHUB_REPOSITORY", "GITHUB_REF"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                build_identity.resolve_identity(environment(**{key: ""}), COMMIT, False)
        for overrides in [{"GITHUB_EVENT_NAME": "schedule"}, {"GITHUB_REF": "refs/heads/topic"},
                          {"GITHUB_EVENT_NAME": "pull_request", "PR_NUMBER": "67", "PR_HEAD_SHA": "short"}]:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                build_identity.resolve_identity(environment(**overrides), COMMIT, False)
        with self.assertRaises(ValueError):
            build_identity.resolve_identity(environment(), COMMIT, True)

    def test_local_build_is_marked_development_and_dirty_without_ci_override(self):
        info = build_identity.resolve_identity({}, COMMIT, True, local_version="0.1.0")
        self.assertEqual("development", info["channel"])
        self.assertEqual("local", info["purpose"])
        self.assertIn("-dirty-", info["msi_name"])
        self.assertIsNone(info["run_id"])
        with self.assertRaises(ValueError):
            build_identity.resolve_identity(environment(), COMMIT, False, local_version="0.1.0")

    def test_release_notes_must_be_present_and_completed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, "Prepare"):
                build_identity.release_notes(root, "1.2.3")
            path = root / "installer/release-notes/v1.2.3.md"
            path.parent.mkdir(parents=True)
            notes = "# v1.2.3\n\n" + "\n".join(f"## {heading}\n\nNone.\n" for heading in build_identity.NOTES_SECTIONS)
            path.write_text(notes, encoding="utf-8")
            self.assertIn("## Fixes", build_identity.release_notes(root, "1.2.3"))
            path.write_text(notes.replace("## Fixes", "## Not fixes"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Fixes"):
                build_identity.release_notes(root, "1.2.3")
            path.write_text(notes + "REPLACE BEFORE TAGGING", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Complete"):
                build_identity.release_notes(root, "1.2.3")


class FakeGitHub:
    """An in-memory release store with an injectable interrupted upload."""
    def __init__(self):
        self.release = None
        self.latest = {"tag_name": "v1.0.0"}
        self.target = {"type": "commit", "sha": COMMIT}
        self.files = {}
        self.writes = []
        self.uploads = []
        self.fail_upload = None
        self.fail_with_starter = False

    def api(self, path, *, method="GET", data=None, missing_ok=False):
        if method != "GET":
            self.writes.append((path, method, data))
        if path.startswith("git/ref/tags/"):
            return {"object": self.target}
        if path.startswith("git/tags/"):
            return {"object": {"type": "commit", "sha": COMMIT}}
        if path == "releases/latest":
            return self.latest
        if path.startswith("releases?per_page="):
            return [copy.deepcopy(self.release)] if self.release else []
        if path.startswith("releases/tags/") and self.release and self.release["draft"]:
            return None  # The real by-tag REST endpoint does not expose drafts.
        if path.startswith("releases/assets/") and method == "DELETE":
            self.release["assets"] = [asset for asset in self.release["assets"] if asset["id"] != int(path.rsplit("/", 1)[1])]
            return None
        if path == "releases/generate-notes":
            return {"body": "## What's Changed\n\nGenerated changes since the previous release."}
        if path == "releases" and method == "POST":
            self.release = {**data, "id": 42, "assets": [], "html_url": "https://example.invalid/release"}
        elif path == "releases/42" and method == "PATCH":
            self.release.update(data)
        elif not (path.startswith("releases/tags/") or path == "releases/42"):
            raise AssertionError((path, method, data))
        return copy.deepcopy(self.release)

    find_release = publish_release.GitHub.find_release

    def upload(self, tag, path):
        self.uploads.append(path.name)
        if path.name == self.fail_upload:
            if self.fail_with_starter:
                self.release["assets"].append({"id": 99, "name": path.name, "state": "starter", "size": 0})
            raise RuntimeError("Injected interrupted upload")
        self.files[path.name] = path.read_bytes()
        self.release["assets"].append({"id": len(self.files), "name": path.name, "state": "uploaded", "size": path.stat().st_size})

    def asset_hash(self, tag, asset):
        return hashlib.sha256(self.files[asset["name"]]).hexdigest()


class PublicationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.distribution = Path(temporary.name)
        self.package = self.distribution / "BeamNG.cad-x64.msi"
        self.package.write_bytes(b"tested MSI fixture")
        self.receipt = self.distribution / "build-info.json"
        self.info = build_identity.resolve_identity(environment(GITHUB_REF_TYPE="tag",
            GITHUB_REF="refs/tags/v1.2.3", GITHUB_REF_NAME="v1.2.3"), COMMIT, False)
        self.info["msi_sha256"] = publish_release.sha256(self.package)
        self.write_receipt()
        self.github = FakeGitHub()

    def write_receipt(self):
        self.receipt.write_text(json.dumps(self.info), encoding="utf-8")

    def publish(self):
        return publish_release.publish(self.github, self.distribution, "v1.2.3", COMMIT, "Reviewed release notes.")

    def test_new_release_publishes_only_after_both_verified_assets(self):
        self.assertEqual("https://example.invalid/release", self.publish())
        self.assertEqual(["BeamNG.cad-x64.msi", "build-info.json"], self.github.uploads)
        self.assertTrue(self.github.writes[1][2]["draft"])
        self.assertFalse(self.github.release["draft"])
        self.assertEqual("true", self.github.release["make_latest"])
        self.assertIn(COMMIT, self.github.release["body"])
        self.assertIn(self.info["msi_sha256"], self.github.release["body"])
        self.assertIn("Generated changes", self.github.release["body"])

    def test_older_patch_release_does_not_replace_recommended_version(self):
        self.github.latest = {"tag_name": "v2.0.0"}
        self.publish()
        self.assertEqual("false", self.github.release["make_latest"])

    def test_first_release_and_annotated_tag(self):
        self.github.latest = None
        self.github.target = {"type": "tag", "sha": "c" * 40}
        self.publish()
        self.assertEqual("true", self.github.release["make_latest"])

    def test_upload_failure_leaves_draft_and_retry_reuses_tested_bytes_and_notes(self):
        self.github.fail_upload = "build-info.json"
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.publish()
        self.assertTrue(self.github.release["draft"])
        self.assertNotIn("make_latest", self.github.release)
        self.github.release["body"] = "Maintainer's reviewed notes retained."
        self.github.fail_upload = None
        self.publish()
        self.assertEqual(1, self.github.uploads.count("BeamNG.cad-x64.msi"))
        self.assertEqual("Maintainer's reviewed notes retained.", self.github.release["body"])
        writes = len(self.github.writes)
        self.publish()
        self.assertEqual(writes, len(self.github.writes), "Published release retry must not repromote or rewrite it")

    def test_rebuilt_release_bytes_are_not_overwritten(self):
        self.publish()
        self.package.write_bytes(b"different rebuild")
        self.info["msi_sha256"] = publish_release.sha256(self.package)
        self.write_receipt()
        writes = len(self.github.writes)
        with self.assertRaisesRegex(ValueError, "new version tag"):
            self.publish()
        self.assertEqual(writes, len(self.github.writes))
        self.assertEqual(b"tested MSI fixture", self.github.files["BeamNG.cad-x64.msi"])

    def test_interrupted_upload_starter_on_draft_is_safely_resumed(self):
        self.github.fail_upload = "build-info.json"
        self.github.fail_with_starter = True
        with self.assertRaises(RuntimeError):
            self.publish()
        self.github.fail_upload = None
        self.publish()
        self.assertIn(("releases/assets/99", "DELETE", None), self.github.writes)
        self.assertFalse(self.github.release["draft"])
        self.assertEqual(1, self.github.uploads.count("BeamNG.cad-x64.msi"))

    def test_published_incomplete_asset_is_never_deleted(self):
        self.publish()
        self.github.release["assets"][0].update(state="starter", size=0, id=99)
        writes = len(self.github.writes)
        with self.assertRaisesRegex(ValueError, "unexpected state"):
            self.publish()
        self.assertEqual(writes, len(self.github.writes))

    def test_no_placeholder_is_deleted_before_complete_assets_are_verified(self):
        self.github.fail_upload = "build-info.json"
        self.github.fail_with_starter = True
        with self.assertRaises(RuntimeError):
            self.publish()
        self.github.files["BeamNG.cad-x64.msi"] = b"different released bytes"
        with self.assertRaisesRegex(ValueError, "new version tag"):
            self.publish()
        self.assertFalse(any(method == "DELETE" for _, method, _ in self.github.writes))

    def test_incomplete_upload_is_not_published(self):
        with mock.patch.object(self.github, "upload"):
            with self.assertRaisesRegex(ValueError, "failed verification"):
                self.publish()
        self.assertTrue(self.github.release["draft"])

    def test_wrong_artifacts_fail_before_any_remote_write(self):
        for key, value in [("channel", "development"), ("source_dirty", True), ("source_commit", PR_HEAD),
                           ("source_ref", "refs/heads/main"), ("version", "1.2.4"), ("msi_sha256", "wrong")]:
            with self.subTest(key=key):
                original = self.info[key]
                self.info[key] = value
                self.write_receipt()
                with self.assertRaises(ValueError):
                    self.publish()
                self.info[key] = original
                self.assertEqual([], self.github.writes)
        self.write_receipt()
        self.github.target = {"type": "commit", "sha": PR_HEAD}
        with self.assertRaisesRegex(ValueError, "remote version tag"):
            self.publish()
        self.assertEqual([], self.github.writes)

    def test_read_failure_is_not_mistaken_for_missing_release(self):
        github = publish_release.GitHub("mcneds/BeamNG.cad")
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "HTTP 403 denied")):
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                github.api("releases/tags/v1.2.3", missing_ok=True)
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "HTTP 404 not found")):
            self.assertIsNone(github.api("releases/tags/v1.2.3", missing_ok=True))
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            self.assertIsNone(github.api("releases/assets/99", method="DELETE"))

    def test_existing_draft_lookup_paginates_authenticated_release_listing(self):
        github = publish_release.GitHub("mcneds/BeamNG.cad")
        draft = {"id": 42, "tag_name": "v1.2.3", "draft": True}
        with mock.patch.object(github, "api", side_effect=[
                [{"tag_name": f"v0.0.{number}"} for number in range(100)], [draft]]) as api:
            self.assertEqual(draft, github.find_release("v1.2.3"))
        self.assertEqual([mock.call("releases?per_page=100&page=1"),
                          mock.call("releases?per_page=100&page=2")], api.call_args_list)

    def test_workflow_uses_successful_producer_artifact_on_release_only_rerun(self):
        source = (ROOT / ".github/workflows/installer.yml").read_text(encoding="utf-8")
        release_job = source.split("\n  release:\n", 1)[1]
        self.assertIn("github.ref_type == 'tag' && github.event_name == 'push'", release_job)
        self.assertIn("needs: [package, package-build]", release_job)
        self.assertIn("name: ${{ needs.package-build.outputs.artifact_name }}", release_job)
        self.assertNotIn("github.run_attempt", release_job)
        self.assertNotIn("if: always()", release_job)


if __name__ == "__main__":
    unittest.main()
