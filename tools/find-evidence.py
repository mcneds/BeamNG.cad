"""Find historical Mochi findings, reviewed report summaries and verification procedures by question."""
import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = Path("tools/mochi_campaign")
INSIGHTS = CAMPAIGN / "key-insights.md"
PROCEDURES = (CAMPAIGN / "native-testing.md", CAMPAIGN / "README.md")
ARCHIVE = Path("artifacts/mochi-driving-campaign")
REFERENCE = re.compile(r"^\[([^\]]+)\]:\s*(\S+)", re.M)
LINK = re.compile(r"\[([^\]]+)\](?:\(([^)]+)\)|\[([^\]]*)\])")
STOP = set("a an and are as at be before by did do does for from how i in into is it its of on or that the their there to was were what when which with would".split())


@dataclass
class Passage:
    file: Path
    line: int
    heading: str
    body: str
    evidence: tuple


def blocks(text):
    """Keep Markdown paragraphs, list items and table rows separate from fenced code."""
    heading = ""
    paragraph = []
    start = 0
    fence = ""
    for line, raw in enumerate([*text.splitlines(), ""], 1):
        value = raw.strip()
        marker = re.match(r"^(`{3,}|~{3,})", value)
        if fence:
            if value.startswith(fence) and not value.strip(fence[0]):
                fence = ""
            continue
        is_row = value.startswith(("- ", "* ", "|"))
        boundary = not value or marker or value.startswith("#") or REFERENCE.match(value) or is_row
        if boundary and paragraph:
            yield start, heading, " ".join(paragraph)
            paragraph.clear()
        if marker:
            fence = marker[1]
        elif value.startswith("#"):
            heading = value.lstrip("# ").strip()
        elif is_row:
            if re.search(r"\w", value):
                yield line, heading, value.strip("-* |")
        elif value and not REFERENCE.match(value):
            if not paragraph:
                start = line
            paragraph.append(value)


def passages(root, file):
    text = (root / file).read_text(encoding="utf-8-sig")
    references = {key.casefold(): value for key, value in REFERENCE.findall(text)}
    for line, heading, raw in blocks(text):
        evidence = []
        for match in LINK.finditer(raw):
            target = match[2] or references.get((match[3] or match[1]).casefold(), "")
            path = unquote(target.split("#")[0]).strip("<>")
            if not path or re.match(r"^[a-zA-Z][\w+.-]*:|^[/\\]", path):
                continue
            candidate = (root / file.parent / path).resolve()
            if candidate.is_relative_to(root / ARCHIVE) and candidate.is_file():
                relative = candidate.relative_to(root)
                if relative not in evidence:
                    evidence.append(relative)
        body = LINK.sub(r"\1", raw).replace("`", "")
        yield Passage(file, line, heading, body, tuple(evidence))


def corpus(root):
    insights = list(passages(root, INSIGHTS))
    yield from insights
    # Only summaries cited by maintained findings enter the historical index.
    reports = sorted({p for item in insights for p in item.evidence if p.suffix.lower() == ".md"})
    for file in reports:
        summary = next(passages(root, file), None)
        if summary:
            yield summary
    for file in PROCEDURES:
        yield from passages(root, file)


def search(root, question, limit):
    words = [w for w in dict.fromkeys(re.findall(r"[^\W_]+", question.casefold())) if w not in STOP]
    if not words:
        return []
    items = list(corpus(root))
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(body, heading, tokenize='porter unicode61')")
        db.executemany("INSERT INTO docs(rowid,body,heading) VALUES(?,?,?)",
                       ((i, p.body, p.heading) for i, p in enumerate(items, 1)))
        hits = db.execute(
            "SELECT rowid, snippet(docs,0,'','',' … ',26) FROM docs WHERE docs MATCH ? "
            "ORDER BY bm25(docs,1.0,0.3),rowid LIMIT ?",
            (" OR ".join(f'"{w}"' for w in words), limit))
        return [(items[i-1], excerpt) for i, excerpt in hits]
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, choices=(1, 2, 3), default=1,
                        help="number of ranked passages to show (default 1)")
    parser.add_argument("--details", action="store_true",
                        help="include the source heading, named runtimes and linked evidence")
    parser.add_argument("--read", action="store_true",
                        help="include the cited Markdown report's opening summary, up to 850 characters")
    parser.add_argument("question", nargs="+")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    hits = search(ROOT, " ".join(args.question), args.limit)
    for item, excerpt in hits:
        primary = None
        if args.read and item.file.is_relative_to(ARCHIVE):
            primary = item
        elif args.read and item.file == INSIGHTS and len(item.evidence) == 1 and item.evidence[0].suffix.lower() == ".md":
            primary = next(passages(ROOT, item.evidence[0]), None)
        if primary:
            print(f"{primary.file.as_posix()}:{primary.line}")
            print("  " + (primary.body if len(primary.body) <= 850 else primary.body[:849] + "…"))
            if primary.file != item.file:
                print(f"  Indexed finding: {excerpt.strip()}")
        elif item.file == INSIGHTS and len(item.evidence) == 1:
            print(item.evidence[0].as_posix())
        else:
            print(f"{item.file.as_posix()}:{item.line}")
        if not primary:
            print(f"  {excerpt.strip()}")
            if item.evidence and not args.details and (item.file != INSIGHTS or len(item.evidence) > 1):
                for path in item.evidence[:2]:
                    print(f"  Evidence: {path.as_posix()}")
        if args.details:
            runtimes = re.findall(r"\b(?:BeamNG\.(?:drive|tech)|Drive|Tech)\b", item.body)
            print(f"  Context: {item.heading} | Runtime mentioned: {', '.join(dict.fromkeys(runtimes)) or 'unspecified'}")
            print(f"  Passage: {item.file.as_posix()}:{item.line}")
            for path in item.evidence:
                print(f"  Evidence: {path.as_posix()}")
    if not hits:
        print("No matching evidence.")


if __name__ == "__main__":
    main()
