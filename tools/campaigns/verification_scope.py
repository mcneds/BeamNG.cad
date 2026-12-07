"""Select verification from the trusted base project map, never from candidate policy.

Only edits to existing ordinary Markdown files assigned the prose profile can
omit engineering checks. Unknown profiles, new/deleted paths, executable content
and file-mode changes retain the complete verification suite.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile

if __package__:
    from .git_tree import git
else:
    from git_tree import git

PROSE_CHECKS = {"scope", "project-map", "python", "handbook"}
FULL_CHECKS = PROSE_CHECKS | {"add-in", "add-in-build", "python-tests",
                            "installer.yml/scope", "installer.yml/package", "installer.yml/package-build"}


def tree(ref):
    result = {}
    for row in filter(None, git("ls-tree", "-r", "-z", ref).split("\0")):
        metadata, path = row.split("\t", 1)
        result[path] = metadata.split()
    return result


def project_map_at(ref):
    # Import the local, trusted loader. Only JSON blobs are read from the ref.
    tools = str(Path(__file__).resolve().parents[1])
    if tools not in sys.path:
        sys.path.insert(0, tools)
    from project_map import load_project_map

    with tempfile.TemporaryDirectory(prefix="beamng-verification-map-") as temporary:
        root = Path(temporary)
        for name in ("project-map.json", "project-map.schema.json"):
            (root / name).write_text(git("show", f"{ref}:{name}"), encoding="utf-8")
        return load_project_map(root)


def prose_change(before, after):
    # Astro accepts YAML/TOML frontmatter after a BOM or leading blank lines.
    # Compare its complete bytes, not YAML keys: metadata can inject scripts,
    # styles or encoded HTML. Unchanged metadata permits ordinary body edits.
    header = re.compile(r"(?:\A\ufeff?|\A\s*\n)(?:---|\+\+\+)([\s\S]*?\n)(?:---|\+\+\+)")
    parts = []
    for text in (before, after):
        match = header.match(text)
        if match:
            parts.append((match[0], text[match.end():]))
        elif re.match(r"\A[\ufeff\s]*(?:---|\+\+\+)", text):
            return False  # Ambiguous or unterminated metadata stays conservative.
        else:
            parts.append(("", text))
    if parts[0][0] != parts[1][0]:
        return False
    # Raw HTML and module statements stay full, including in examples.
    return all("\0" not in body and not re.search(
        r"<\s*[/!]?[a-z][^>]*>|^\s*(?:import|export)\s", body, re.IGNORECASE | re.MULTILINE
    ) for _, body in parts)


def classify(base, head, *, policy_ref=None):
    base = git("rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}")
    head = git("rev-parse", "--verify", "--end-of-options", f"{head}^{{commit}}")
    policy_ref = git("rev-parse", "--verify", "--end-of-options", f"{policy_ref}^{{commit}}") if policy_ref else base
    paths = sorted(filter(None, git("diff", "--no-renames", "--name-only", "-z",
                                   f"{base}...{head}", "--").split("\0")))
    before, after = tree(base), tree(head)
    # A legacy base cannot opt into the new low-risk route. This also keeps
    # bootstrap PRs conservative until the map and classifier have landed.
    trusted = tree(policy_ref)
    rules = (project_map_at(policy_ref).rules_for(paths)
             if "project-map.json" in trusted and "project-map.schema.json" in trusted else {})
    selected = {}
    for path in paths:
        rule = rules.get(path)
        profile = "full"
        if (rule and rule.verification_profiles == ("prose",) and path.endswith(".md")
                and before.get(path, [])[:2] == ["100644", "blob"]
                and after.get(path, [])[:2] == ["100644", "blob"]):
            if prose_change(*(git("show", f"{revision}:{path}") for revision in (base, head))):
                profile = "prose"
        selected[path] = profile
    profiles = set(selected.values()) or {"full"}
    full = "full" in profiles
    return {"base": base, "head": head, "policy": policy_ref, "paths": selected,
            "profiles": sorted(profiles), "full": full,
            "checks": sorted(FULL_CHECKS if full else PROSE_CHECKS)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--branch", help="PR head branch; defaults to the current local branch")
    parser.add_argument("--target", default="main")
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    # Use the same complete plan as the trusted reporter, including base campaign
    # requirements and main's policy for an integration target.
    if __package__:
        from .policy import route
    else:
        from policy import route
    result = route(args.base, args.head, args.branch or git("branch", "--show-current"), args.target)
    print(json.dumps(result, indent=2))
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as output:
            print("full=" + str(result["verification"]["full"]).lower(), file=output)


if __name__ == "__main__":
    main()
