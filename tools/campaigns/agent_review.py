"""Owner-published evidence of an independent agent's review of one PR revision."""
import json
import re

MARKER = "<!-- beamng-campaign-agent-review-v1 -->"


def validate(record):
    keys = {"version", "pr", "base", "head", "reviewer", "verdict", "summary", "checks", "findings"}
    if not isinstance(record, dict) or set(record) != keys or record["version"] != 1:
        raise ValueError("Invalid agent review receipt fields or version")
    if type(record["pr"]) != int or record["pr"] < 1:
        raise ValueError("Review needs a PR number")
    for field in ("base", "head"):
        if not isinstance(record[field], str) or not re.fullmatch("[0-9a-f]{40}", record[field]):
            raise ValueError(f"Review requires full {field} SHA")
    for field in ("reviewer", "summary"):
        if not isinstance(record[field], str) or not record[field].strip():
            raise ValueError(f"Missing review {field}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", record["reviewer"]):
        raise ValueError("Use a short reviewer role or agent identifier")
    for field in ("checks", "findings"):
        items = record[field]
        if not isinstance(items, list) or not all(isinstance(s, str) and s.strip() for s in items):
            raise ValueError(f"Review {field} must be a list of concrete observations")
    if not record["checks"]:
        raise ValueError("Record what the reviewer examined")
    if record["verdict"] not in {"approved", "changes-requested"}:
        raise ValueError("Expected approved or changes-requested")
    if bool(record["findings"]) != (record["verdict"] == "changes-requested"):
        raise ValueError("Open findings require changes-requested; approval needs zero open findings")
    return record


def body(record):
    validate(record)
    return (MARKER + "\n### Independent agent merge review\n\n"
            + "```json\n" + json.dumps(record, indent=2, ensure_ascii=False) + "\n```")


def current(pr, comments):
    records = {}
    for c in comments:
        if (c.get("author_association") != "OWNER" or c.get("user", {}).get("type") == "Bot"
                or not c["body"].startswith(MARKER)):
            continue
        try:
            prefix, sep, payload = c["body"].partition("\n```json\n")
            if not sep or not payload.rstrip().endswith("```"):
                continue
            record = validate(json.loads(payload.rstrip()[:-3]))
        except (ValueError, TypeError):
            continue
        if (record["pr"], record["base"], record["head"]) == (
                pr["number"], pr["base"]["sha"], pr["head"]["sha"]):
            records[record["reviewer"]] = record
    return records


def follow_up(pr, records):
    """Return all outstanding fixes for this revision, grouped by the reviewing agent."""
    findings = {role: record["findings"] for role, record in records.items()
                if record["verdict"] == "changes-requested"}
    if findings:
        return {"pr": pr["html_url"], "base": pr["base"]["sha"], "head": pr["head"]["sha"],
                "findings": findings,
                "next": "Assign the findings to the implementing agent in the registered worktree. "
                        "Verify and publish the fixes, then obtain a fresh independent review."}
    return None
