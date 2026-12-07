"""Resolve traceable Windows installer identities without publishing a release."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
RELEASE_UPGRADE_CODE = "40A6355E-E55E-4EBD-9421-04DB79F1EE98"
DEVELOPMENT_UPGRADE_CODE = "90A498C5-0BB0-4869-BDD2-63C4949B7DD4"
VERSION_PATTERN = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
NOTES_SECTIONS = (
    "Highlights", "Fixes", "Compatibility and native evidence", "Dependencies",
    "Migration and data contracts", "Known limitations",
)


def product_version(value: str) -> str:
    if not re.fullmatch(VERSION_PATTERN, value):
        raise ValueError("Use a three-part numeric version without leading zeroes.")
    parts = tuple(map(int, value.split(".")))
    if parts == (0, 0, 0) or any(v > limit for v, limit in zip(parts, (255, 255, 65535))):
        raise ValueError("MSI versions must be above 0.0.0 and at most 255.255.65535.")
    return value


def positive_integer(value: str, name: str, maximum: int | None = None) -> int:
    if not re.fullmatch(r"[1-9][0-9]*", value or ""):
        raise ValueError(f"{name} must be a positive integer.")
    number = int(value)
    if maximum is not None and number > maximum:
        raise ValueError(f"{name} exceeds {maximum}; change the version allocation before building, never wrap it.")
    return number


def development_version(run_number: str, run_attempt: str) -> str:
    run = positive_integer(run_number, "GITHUB_RUN_NUMBER", 65535)
    attempt = positive_integer(run_attempt, "GITHUB_RUN_ATTEMPT", 65535)
    return f"{run // 256}.{run % 256}.{attempt}"


def resolve_identity(env: dict[str, str], commit: str, dirty: bool, *,
                     local_version: str | None = None, local_ref: str = "HEAD") -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A full built Git commit SHA is required.")
    channel = "development"
    purpose = "local"
    pr = pr_head = run_id = run = attempt = run_url = None
    ref = local_ref
    if local_version is not None:
        if env.get("GITHUB_ACTIONS") == "true":
            raise ValueError("CI must resolve its event identity, not use a local version override.")
        version = product_version(local_version)
        label = f"development-local-v{version}"
    else:
        if dirty:
            raise ValueError("CI installer identity requires a clean checkout.")
        event = env.get("GITHUB_EVENT_NAME")
        ref = env.get("GITHUB_REF", "")
        ref_type = env.get("GITHUB_REF_TYPE")
        ref_name = env.get("GITHUB_REF_NAME", "")
        if not ref.startswith("refs/") or "\n" in ref or "\r" in ref:
            raise ValueError("GITHUB_REF must identify the checked-out event ref.")
        run_id = positive_integer(env.get("GITHUB_RUN_ID", ""), "GITHUB_RUN_ID")
        run = positive_integer(env.get("GITHUB_RUN_NUMBER", ""), "GITHUB_RUN_NUMBER", 65535)
        attempt = positive_integer(env.get("GITHUB_RUN_ATTEMPT", ""), "GITHUB_RUN_ATTEMPT", 65535)
        repository = env.get("GITHUB_REPOSITORY", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("GITHUB_REPOSITORY must be owner/repository.")
        run_url = f"https://github.com/{repository}/actions/runs/{run_id}/attempts/{attempt}"
        if event == "push" and ref_type == "tag":
            if not ref_name.startswith("v") or ref != f"refs/tags/{ref_name}":
                raise ValueError("Use a vMAJOR.MINOR.PATCH release tag.")
            version = product_version(ref_name[1:])
            channel = purpose = "release"
            label = f"release-{ref_name}"
        else:
            version = development_version(str(run), str(attempt))
            if event == "pull_request":
                purpose = "pr"
                pr = positive_integer(env.get("PR_NUMBER", ""), "PR_NUMBER")
                pr_head = env.get("PR_HEAD_SHA", "")
                if not re.fullmatch(r"[0-9a-f]{40}", pr_head):
                    raise ValueError("A full PR_HEAD_SHA is required for a preview.")
                label = f"development-pr-{pr}"
            elif event == "push" and ref == "refs/heads/main" and ref_type == "branch":
                purpose = "main"
                label = "development-main"
            elif event == "workflow_dispatch":
                purpose = "manual"
                label = "development-manual"
            else:
                raise ValueError(f"Unsupported installer event/ref: {event!r} / {ref!r}.")
        label += f"-r{run}-a{attempt}"
    build_id = f"{label}-g{commit[:12]}" + ("-dirty" if dirty else "")
    return {
        "schema_version": 1,
        "channel": channel,
        "purpose": purpose,
        "version": version,
        "product_name": "BeamNG.cad" + (" Development" if channel == "development" else ""),
        "upgrade_code": DEVELOPMENT_UPGRADE_CODE if channel == "development" else RELEASE_UPGRADE_CODE,
        "build_id": build_id,
        "source_commit": commit,
        "source_ref": ref,
        "source_dirty": dirty,
        "pull_request": pr,
        "pull_request_head": pr_head,
        "run_id": run_id,
        "run_number": run,
        "run_attempt": attempt,
        "run_url": run_url,
        "artifact_name": f"BeamNG.cad-{build_id}-windows-x64",
        "msi_name": "BeamNG.cad-x64.msi" if channel == "release" else f"BeamNG.cad-{build_id}-x64.msi",
    }


def release_notes(root: Path, version: str) -> str:
    path = root / "installer" / "release-notes" / f"v{product_version(version)}.md"
    if not path.is_file():
        raise ValueError(f"Prepare {path.relative_to(root)} from installer/release-notes-template.md before tagging.")
    notes = path.read_text(encoding="utf-8").strip()
    if "REPLACE BEFORE TAGGING" in notes:
        raise ValueError("Complete the release notes template before tagging.")
    sections = dict(re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", notes, re.M | re.S))
    for heading in NOTES_SECTIONS:
        if not sections.get(heading, "").strip():
            raise ValueError(f"Release notes need a nonempty '{heading}' section.")
    return notes + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-version", help="Explicit local development MSI version; never publishes a release")
    args = parser.parse_args()
    def git(*arguments: str) -> str:
        return subprocess.check_output(["git", "-C", str(ROOT), *arguments], text=True).strip()
    try:
        identity = resolve_identity(dict(os.environ), git("rev-parse", "HEAD"),
                                    bool(git("status", "--porcelain", "--untracked-files=normal")),
                                    local_version=args.local_version,
                                    local_ref=git("rev-parse", "--symbolic-full-name", "HEAD"))
        if identity["channel"] == "release":
            release_notes(ROOT, identity["version"])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(identity, stream, indent=2)
            stream.write("\n")
        if os.environ.get("GITHUB_OUTPUT") and args.local_version is None:
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
                for key in ("channel", "build_id", "artifact_name", "msi_name"):
                    stream.write(f"{key}={identity[key]}\n")
        print(f"{identity['product_name']}: {identity['build_id']} (MSI {identity['version']})")
    except (ValueError, FileExistsError) as error:
        parser.exit(1, f"Installer identity: {error}\n")


if __name__ == "__main__":
    main()
