"""Find reusable project tools by scenario, filename and header description."""
import argparse
import ast
from collections import Counter
import math
from pathlib import Path
import re
import subprocess
import tokenize


ROOT = Path(__file__).resolve().parents[1]
STOP = set("a an and are as at by do does for from how i in is it of on or that the to what which with".split())


def words(text):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOP


def description(path):
    if path.suffix.lower() == ".py":
        with tokenize.open(path) as source:
            for token in tokenize.generate_tokens(source.readline):
                if token.type in (tokenize.NL, tokenize.COMMENT):
                    continue
                if token.type == tokenize.STRING:
                    value = ast.literal_eval(token.string)
                    if isinstance(value, str):
                        return " ".join(value.strip().split("\n\n")[0].split())
                break
    else:
        with path.open(encoding="utf-8-sig", errors="replace") as source:
            header = source.read(8192)
        match = re.search(r"(?im)^[ \t]*#?[ \t]*\.SYNOPSIS\b[ \t]*(?:\r?\n[ \t]*#?[ \t]*)?([^\r\n]+)", header)
        if match:
            return match[1].strip()
    return ""


def search(query):
    # Include new tools in the working tree while respecting ignored build and run output.
    listing = subprocess.check_output(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "--", "tools"], cwd=ROOT)
    documents = []
    frequencies = Counter()
    for name in sorted(set(listing.decode("utf-8").split("\0"))):
        path = ROOT / name
        if path.suffix.lower() not in (".ps1", ".py") or path == Path(__file__).resolve() or not path.is_file():
            continue
        try:
            summary = description(path)
        except (OSError, UnicodeError, SyntaxError, ValueError, tokenize.TokenError):
            # A new or partially edited script can still be found by filename.
            summary = ""
        title = words(path.stem)
        terms = title | words(summary)
        frequencies.update(terms)
        documents.append((name, summary, title, terms))

    keywords = words(query)
    results = []
    for name, summary, title, terms in documents:
        matches = terms & keywords
        if matches:
            score = sum((1 + (term in title)) * math.log1p(len(documents) / frequencies[term])
                        for term in sorted(matches))
            results.append((-score, name, summary))
    return sorted(results)[:3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", nargs="+")
    args = parser.parse_args()
    results = search(" ".join(args.scenario))
    for _, name, summary in results:
        if len(summary) > 200:
            summary = summary[:197] + "..."
        print(f"{name}  {summary or '(filename match)'}")
    if not results:
        print("No matching tool.")


if __name__ == "__main__":
    main()
