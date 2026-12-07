"""Versioned campaign manifests and routing over committed Git trees."""
import fnmatch
import json
from pathlib import Path, PurePosixPath
import re
from datetime import date

if __package__:
    from .git_tree import git
    from .verification_scope import FULL_CHECKS, classify
else:
    from git_tree import git
    from verification_scope import FULL_CHECKS, classify

AREA = "tools/campaigns/areas"
MINIMUM = {"add-in", "python", "handbook"}
MANUAL_MERGE = "affected campaign or branch requires manual merge"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def slug(value):
    if not isinstance(value, str) or not SLUG.fullmatch(value) or len(value) > 64:
        raise ValueError(f"Expected a short lowercase identifier, got {value!r}")
    return value


def strings(values, key):
    if not isinstance(values, list) or not all(isinstance(s, str) and s.strip() for s in values):
        raise ValueError(f"{key} must be a list of non-empty strings")
    return values


def manifest(data, name):
    keys = {"version", "id", "goal", "acceptance", "paths", "sharedPaths", "checks",
            "reviewers", "maxOpen", "warnHours", "warnPaths", "autoMerge", "archived",
            "integration", "procedure", "checkpoint"}
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError(f"{name}: manifest fields must be {sorted(keys)}")
    if type(data["version"]) is not int or data["version"] != 1 or slug(data["id"]) != name:
        raise ValueError(f"{name}: unsupported version or mismatched ID")
    for key in ("goal", "acceptance", "procedure", "checkpoint"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ValueError(f"{name}: missing {key}")
    for key in ("paths", "sharedPaths", "checks", "reviewers"):
        strings(data[key], key)
    if not data["paths"]:
        raise ValueError(f"{name}: at least one owned path is required")
    for check in data["checks"]:
        if not re.fullmatch(r"(?:[a-zA-Z0-9_-]+\.ya?ml/)?[a-zA-Z0-9_][a-zA-Z0-9 _.()-]*", check):
            raise ValueError(f"{name}: use a Verify job name or workflow.yml/job name")
    for path in [*data["paths"], *data["sharedPaths"], data["procedure"], data["checkpoint"]]:
        if path.startswith(("/", "-")) or ":" in path or "\\" in path or ".." in PurePosixPath(path).parts:
            raise ValueError(f"{name}: expected a repository-relative path: {path}")
    for key in ("maxOpen", "warnHours", "warnPaths"):
        if type(data[key]) is not int or data[key] < 1:
            raise ValueError(f"{name}: {key} must be a positive integer")
    for key in ("autoMerge", "archived"):
        if type(data[key]) is not bool:
            raise ValueError(f"{name}: {key} must be boolean")
    integration = data["integration"]
    if integration is not None:
        if not isinstance(integration, dict) or set(integration) != {"branch", "owner", "gate", "expires"}:
            raise ValueError(f"{name}: integration needs branch, owner, gate and expires")
        if not all(isinstance(v, str) and v.strip() for v in integration.values()):
            raise ValueError(f"{name}: incomplete integration policy")
        if not integration["branch"].startswith("integration/"):
            raise ValueError(f"{name}: expected integration/<name>")
        slug(integration["branch"].removeprefix("integration/"))
        date.fromisoformat(integration["expires"])
    return data


def validate_page(page, path):
    def has_text(value):
        return isinstance(value, str) and bool(value.strip())

    if not isinstance(page, dict) or set(page) - {"title", "summary", "sections"} or not all(
        has_text(page.get(key)) for key in ("title", "summary")
    ):
        raise ValueError(f"{path}: provide a title and summary and optional sections")
    sections = page.get("sections", [])
    if not isinstance(sections, list) or not all(
        isinstance(section, dict) and set(section) == {"heading", "text"} and all(map(has_text, section.values()))
        for section in sections
    ):
        raise ValueError(f"{path}: each section needs a heading and text")


def at_revision(ref):
    files = git("ls-tree", "-r", "--name-only", ref, "--", AREA).splitlines()
    result = {}
    for path in files:
        if Path(path).name == "campaign.json":
            name = Path(path).parent.name
            if path != f"{AREA}/{name}/campaign.json":
                raise ValueError(f"Unexpected manifest location: {path}")
            result[name] = manifest(json.loads(git("show", f"{ref}:{path}")), name)
            page = f"{AREA}/{name}/page.json"
            if page in files:
                validate_page(json.loads(git("show", f"{ref}:{page}")), page)
            for key in ("procedure", "checkpoint"):
                git("cat-file", "-e", f"{ref}:{result[name][key]}")
    custom = {check.split("/", 1)[0] for area in result.values() for check in area["checks"]
              if "/" in check and check.split("/", 1)[0] != "verify.yml"}
    if custom:
        reporter = "\n".join(git("show", f"{ref}:.github/workflows/campaign-policy.yml").splitlines())
        trigger = re.search(r"^  workflow_run:\s*\n    workflows: (\[.*\])$", reporter, re.MULTILINE)
        if not trigger:
            raise ValueError("Keep the reporter workflow_run names in a one-line JSON array")
        triggers = strings(json.loads(trigger[1]), "workflow_run.workflows")
        for filename in sorted(custom):
            source = "\n".join(git("show", f"{ref}:.github/workflows/{filename}").splitlines())
            name_line = re.search(r"^name: ([\w .()-]+)$", source, re.MULTILINE)
            if not name_line or name_line[1] not in triggers:
                raise ValueError(f"{filename}: register its plain workflow name in the reporter's workflow_run list")
    return result


def route(base, head, branch, target="main"):
    trusted_ref = base if target == "main" else "origin/main"
    trusted = git("rev-parse", "--verify", "--end-of-options", f"{trusted_ref}^{{commit}}")
    scope = classify(base, head, policy_ref=trusted)
    paths = list(scope["paths"])
    areas = at_revision(trusted)
    proposed = at_revision(head)
    owner, _, name = branch.partition("/")
    # Only a registered topic, one-off fix or matching setup may request local landing.
    # Proposed rules cannot relax any policy already in force on the shared base.
    bootstrap = owner not in areas and name == "setup" and owner in proposed
    local_landing = bool(SLUG.fullmatch(name) and (owner in areas or owner == "fix"))
    if bootstrap:
        local_landing = proposed[owner]["autoMerge"] and not proposed[owner]["archived"]
    affected = [area for name, area in areas.items() if name == owner or any(
        fnmatch.fnmatchcase(p, pattern) for p in paths
        for pattern in [*area["paths"], *area["sharedPaths"]])]
    if target == "main" and branch.startswith("integration/"):
        # A registered integration branch can still promote its reviewed changes.
        local_landing = any(a["integration"] and a["integration"]["branch"] == branch
                            and date.fromisoformat(a["integration"]["expires"]) >= date.today()
                            for a in affected)
    if target != "main" and not any(
        a["integration"] and a["integration"]["branch"] == target
        and date.fromisoformat(a["integration"]["expires"]) >= date.today() for a in affected
    ):
        raise ValueError(f"{target}: use a draft stacked PR or a registered integration target")
    campaign_checks = {check for area in affected for check in area["checks"]}
    if campaign_checks:
        # Campaign-specific evidence can require native or numerical work even
        # for prose paths or through branch ownership. Never let the lightweight
        # aggregate aliases satisfy such a requirement without running the work.
        scope["full"] = True
        scope["profiles"] = sorted(set(scope["profiles"]) | {"full"})
        scope["checks"] = sorted(FULL_CHECKS | campaign_checks)
    scope["campaignChecks"] = sorted(campaign_checks)
    return {"areas": [a["id"] for a in affected], "paths": paths,
            "checks": scope["checks"],
            "verification": scope,
            "reviewers": sorted({r.lower() for a in affected for r in a["reviewers"]}),
            "autoMerge": local_landing and all(a["autoMerge"] for a in affected),
            "warnings": [f"{a['id']}: consider splitting {len(paths)} changed paths"
                         for a in affected if len(paths) > a["warnPaths"]]}
