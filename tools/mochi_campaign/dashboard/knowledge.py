"""Project reviewed campaign questions and Markdown findings into the owner report."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re


CAMPAIGN = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[([^\]]+)\](?:\(([^)]+)\)|\[([^\]]+)\])")
DEFINITION = re.compile(r"^\[([^\]]+)\]:\s*(\S+)", re.MULTILINE)
PRIVATE_PATH = re.compile(
    r"(?:[a-zA-Z]:[\\/]|\\|(?:^|\s|[<(])(?:~?/|\.\.?/)[\w.]|\b(?:artifacts|docs|tools)/"
    r"|[\w.-]+/(?:[\w.-]+/)*[\w-]+\.[A-Za-z]{2,}\b|\w+://|\b[a-fA-F0-9]{32,}\b)"
)


def display_text(text):
    if not isinstance(text, str) or not text.strip() or PRIVATE_PATH.search(text):
        raise ValueError("Invalid public campaign text")
    return text.strip()


def trial_id(path, root):
    key = path.relative_to(root).as_posix()
    return "trial-" + hashlib.sha256(key.encode()).hexdigest()[:20]


def project(root, history, insights_file=None, register_file=None):
    root = root.resolve()
    insights_file = insights_file or CAMPAIGN / "key-insights.md"
    register_file = register_file or CAMPAIGN / "open-problems.json"
    by_folder = {}
    for path, trial in history.items():
        trial["id"] = trial_id(path, root)
        by_folder.setdefault(path.parent, []).append(trial["id"])

    def evidence(label, path):
        result = {"label": display_text(label)}
        if path in history:
            result["trial"] = history[path]["id"]
        elif path is not None and len(ids := by_folder.get(path.parent, [])) == 1:
            result["trial"] = ids[0]
        return result

    register = json.loads(register_file.read_bytes())
    problems = []
    ids = set()
    active_sources = set()
    for item in register:
        key, status = item["id"], item["status"]
        if (not re.fullmatch(r"[a-z][a-z0-9-]*", key) or key in ids or
                status not in {"active", "open", "resolved"}):
            raise ValueError("Invalid campaign problem ID or status")
        ids.add(key)
        problem = {k: display_text(item[k]) for k in ("system", "question", "finding", "closure")}
        problem.update(id=key, status=status, updated=date.fromisoformat(item["updated"]).isoformat())
        if status == "active":
            problem["next"] = display_text(item["next"])
        if not item["evidence"]:
            raise ValueError("Campaign problem needs evidence")
        problem["sources"] = []
        for label, source in item["evidence"]:
            path = (root / source).resolve()
            if not path.is_relative_to(root):
                raise ValueError("Problem evidence is outside the campaign directory")
            problem["sources"].append(evidence(label, path))
            if status == "active":
                active_sources.add(path)
        problems.append(problem)

    markdown = insights_file.read_text(encoding="utf-8-sig")
    definitions = dict(DEFINITION.findall(markdown))
    topics = {}
    topic = None
    latest = next(iter(history), None)
    for line in markdown.splitlines():
        if line.startswith("## "):
            topic = topics.setdefault(display_text(line[3:]), [])
        elif line.startswith("- "):
            if topic is None:
                raise ValueError("Campaign finding needs a topic")
            sources = []
            relevant = False
            for link in LINK.finditer(line):
                label, target, reference = link.groups()
                target = target or definitions[reference]
                path = None
                if not re.match(r"\w+:", target):
                    path = (insights_file.parent / target).resolve()
                sources.append(evidence(label, path))
                if path in active_sources or (latest and path and path.parent == latest.parent):
                    relevant = True
            # Source links follow the authored finding, separated by middle dots or slashes.
            words = LINK.sub("", line[2:]).rstrip(" \t·/")
            finding = {"text": display_text(words), "sources": sources}
            if relevant:
                finding["relevant"] = True
            topic.append(finding)
    return {"problems": problems, "learnings": topics}
