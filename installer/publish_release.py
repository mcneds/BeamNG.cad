"""Publish the tested tag artifact, retaining release bytes and notes on retries."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from build_identity import product_version, release_notes


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class GitHub:
    def __init__(self, repository: str):
        self.repository = repository
        self.prefix = f"repos/{repository}/"

    def api(self, path: str, *, method: str = "GET", data: dict | None = None,
            missing_ok: bool = False):
        command = ["gh", "api", self.prefix + path, "--method", method]
        if data is not None:
            command += ["--input", "-"]
        result = subprocess.run(command, input=json.dumps(data) if data is not None else None,
                                capture_output=True, text=True, check=False)
        if result.returncode:
            if missing_ok and "HTTP 404" in result.stderr:
                return None
            raise RuntimeError(f"GitHub {method} {path} failed: {result.stderr.strip()}")
        return json.loads(result.stdout) if result.stdout.strip() else None

    def upload(self, tag: str, path: Path) -> None:
        # Intentionally omit --clobber: published bytes are never replaced.
        subprocess.run(["gh", "release", "upload", tag, str(path), "--repo", self.repository], check=True)

    def find_release(self, tag: str):
        # The by-tag REST endpoint only finds published releases. Authenticated
        # listing includes drafts, including an interrupted earlier upload.
        page = 1
        while True:
            releases = self.api(f"releases?per_page=100&page={page}")
            for release in releases:
                if release["tag_name"] == tag:
                    return release
            if len(releases) < 100:
                return None
            page += 1

    def asset_hash(self, tag: str, asset: dict) -> str:
        digest = asset.get("digest", "") or ""
        if digest.startswith("sha256:"):
            return digest.removeprefix("sha256:")
        # Older assets have no digest. gh handles authenticated redirects itself.
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run(["gh", "release", "download", tag, "--repo", self.repository,
                            "--pattern", asset["name"], "--dir", temporary], check=True)
            return sha256(Path(temporary) / asset["name"])


def publish(github: GitHub, distribution: Path, tag: str, commit: str, notes: str) -> str:
    version = product_version(tag.removeprefix("v"))
    if tag != f"v{version}":
        raise ValueError("An exact vMAJOR.MINOR.PATCH tag is required.")
    receipt = distribution / "build-info.json"
    info = json.loads(receipt.read_text(encoding="utf-8"))
    if (info.get("schema_version") != 1 or info.get("channel") != "release" or
            info.get("purpose") != "release" or info.get("version") != version or
            info.get("source_commit") != commit or info.get("source_ref") != f"refs/tags/{tag}" or
            info.get("source_dirty") is not False or info.get("msi_name") != "BeamNG.cad-x64.msi"):
        raise ValueError("Artifact identity does not match this clean release tag and commit.")
    package = distribution / info["msi_name"]
    if sha256(package) != info.get("msi_sha256"):
        raise ValueError("The tested MSI does not match its SHA-256 receipt.")
    if not notes.strip():
        raise ValueError("Release notes are required.")
    # Verify both lightweight and annotated tags; never create or move a tag.
    target = github.api(f"git/ref/tags/{tag}")["object"]
    for _ in range(10):
        if target["type"] != "tag":
            break
        target = github.api(f"git/tags/{target['sha']}")["object"]
    if target["type"] != "commit" or target["sha"] != commit:
        raise ValueError("The remote version tag no longer identifies the tested commit.")
    release = github.find_release(tag)
    if release is None:
        generated = github.api("releases/generate-notes", method="POST",
                               data={"tag_name": tag, "target_commitish": commit})["body"]
        body = (notes.rstrip() + "\n\n## Build\n\n" +
                f"Commit: `{commit}`\n\nMSI SHA-256: `{info['msi_sha256']}`\n\n" +
                f"[Installer verification]({info['run_url']})\n\n" + generated)
        release = github.api("releases", method="POST", data={
            "tag_name": tag, "target_commitish": commit, "name": tag,
            "body": body, "draft": True, "prerelease": False,
        })
    if release.get("prerelease") or not release.get("body", "").strip():
        raise ValueError("The existing release must have reviewed notes and must not be a prerelease.")
    # Check every existing asset before uploading anything. A rebuilt MSI cannot
    # silently change a published version, even if only its receipt was missing.
    expected = {path.name: path for path in (package, receipt)}
    assets = {asset["name"]: asset for asset in release["assets"]}
    starters = {}
    for name, path in expected.items():
        if name not in assets:
            continue
        asset = assets[name]
        if release["draft"] and asset.get("state") == "starter" and asset.get("size") == 0:
            starters[name] = asset["id"]
            continue
        if asset.get("state") != "uploaded":
            raise ValueError(f"Release asset {name} has unexpected state; no released asset will be removed.")
        if github.asset_hash(tag, asset) != sha256(path):
            raise ValueError(f"Release asset {name} differs from the tested artifact. Use a new version tag; never overwrite it.")
    # A GitHub upload 502 can leave an empty 'starter' asset. Only an unpublished,
    # empty placeholder is disposable; all complete assets were verified above.
    for name, asset_id in starters.items():
        github.api(f"releases/assets/{asset_id}", method="DELETE")
        del assets[name]
    for name, path in expected.items():
        if name not in assets:
            github.upload(tag, path)
    uploaded = github.api(f"releases/{release['id']}")
    assets = {asset["name"]: asset for asset in uploaded["assets"]}
    for name, path in expected.items():
        if name not in assets or assets[name].get("state") != "uploaded" or github.asset_hash(tag, assets[name]) != sha256(path):
            raise ValueError(f"Uploaded {name} failed verification; the draft remains unpublished.")
    if uploaded["draft"]:
        latest = github.api("releases/latest", missing_ok=True)
        promote = latest is None or tuple(map(int, version.split("."))) > tuple(
            map(int, product_version(latest["tag_name"].removeprefix("v")).split(".")))
        uploaded = github.api(f"releases/{release['id']}", method="PATCH", data={
            "draft": False, "make_latest": "true" if promote else "false",
        })
    return uploaded["html_url"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", type=Path, required=True)
    args = parser.parse_args()
    try:
        if os.environ.get("GITHUB_EVENT_NAME") != "push" or os.environ.get("GITHUB_REF_TYPE") != "tag":
            raise ValueError("Only an intentional pushed version tag may publish an installer release.")
        tag = os.environ["GITHUB_REF_NAME"]
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        root = Path(__file__).resolve().parents[1]
        notes = release_notes(root, tag.removeprefix("v"))
        if (args.distribution / "release-notes.md").read_text(encoding="utf-8").strip() != notes.strip():
            raise ValueError("Packaged release notes differ from the tagged source.")
        print(publish(GitHub(os.environ["GITHUB_REPOSITORY"]), args.distribution, tag, commit, notes))
    except (ValueError, RuntimeError) as error:
        parser.exit(1, f"Installer release: {error}\n")


if __name__ == "__main__":
    main()
