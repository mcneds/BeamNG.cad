"""Project reviewed local gate evidence into a private dashboard checkpoint."""
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from .verdict import verdict
    from .roadmap import CRITERION, FINAL, final_review, load_inventory, report_text
else:
    from verdict import verdict
    from roadmap import CRITERION, FINAL, final_review, load_inventory, report_text

ROOT = Path(__file__).resolve().parent
URL = "https://mochi.mcneds.dev/api/architecture"


def report(root, inventory_root=None, observed=None):
    checkpoint = json.loads((root / "checkpoint.json").read_bytes())
    if checkpoint["version"] != 1:
        raise ValueError("Unsupported API checkpoint version")
    rows = []
    seen = set()
    final_gate = None
    for gate in checkpoint["milestones"]:
        identity = gate["id"]
        if identity in seen:
            raise ValueError("Duplicate milestone: " + identity)
        seen.add(identity)
        if identity == FINAL and inventory_root is not None:
            final_gate = gate
            continue
        status = "pending"
        if "evidence" in gate:
            path = (root / gate["evidence"]).resolve()
            if not path.is_relative_to((root / "evidence").resolve()):
                raise ValueError("Evidence must belong to this campaign")
            try:
                raw = path.read_bytes()
                evidence = json.loads(raw)
                status = "failed"
                if evidence.get("gate") == identity and hashlib.sha256(raw).hexdigest() == gate.get("evidenceSha256"):
                    status = verdict(root, gate, evidence)
            except (OSError, ValueError, AttributeError, KeyError, TypeError):
                status = "failed"
        row = dict(label=report_text(gate["label"], 100), status=status)
        if inventory_root is not None:
            row["id"] = identity
            if gate.get("acceptance"):
                row["acceptance"] = report_text(gate["acceptance"], 2000)
        rows.append(row)
    next_step = checkpoint["next"]
    if any(row["status"] == "failed" for row in rows):
        next_step = "Review failed milestone evidence."
    next_step = report_text(next_step, 4000)
    if len(next_step) > 400:
        next_step = next_step[:399].rstrip() + "…"
    snapshot = dict(milestones=rows, next=next_step)
    if inventory_root is not None:
        roadmap = load_inventory(inventory_root, root)
        roadmap["complete"] = final_gate is not None and final_review(
            root, final_gate, roadmap, {row["id"]: row["status"] for row in rows})
        rows.append(dict(id=FINAL, label="Complete API plan review", acceptance=CRITERION,
                         status="reviewed" if roadmap["complete"] else "pending"))
        snapshot["roadmap"] = roadmap
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    observed = observed or checkpoint["observed"]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z", observed):
        raise ValueError("Expected a UTC observation time")
    datetime.fromisoformat(observed.replace("Z", "+00:00"))
    return dict(observed=observed, digest=digest, snapshot=snapshot)


class FixedEndpoint(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def publish(payload):
    token = os.environ["MOCHI_PUBLISH_TOKEN"]
    request = Request(URL, json.dumps(payload).encode(), method="POST",
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                               "User-Agent": "BeamNG.cad-MochiPublisher/1.0"})
    with build_opener(FixedEndpoint()).open(request, timeout=15) as result:
        if result.status != 204 or result.headers.get("X-Architecture-Digest") != payload["digest"]:
            raise ValueError("Stored architecture checkpoint did not match the submission")


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--milestones-only", action="store_true")
    mode.add_argument("--roadmap", action="store_true", help="include the roadmap in a published checkpoint")
    parser.add_argument("--observed", help="UTC observation time for a reviewed report update")
    args = parser.parse_args(argv)
    if args.publish and args.roadmap and not args.observed:
        parser.error("--publish --roadmap requires an explicit --observed UTC time newer than the stored checkpoint")
    include_roadmap = args.roadmap or (not args.publish and not args.milestones_only)
    payload = report(ROOT, ROOT.parents[1] if include_roadmap else None, args.observed)
    if args.publish:
        publish(payload)
    print(json.dumps(payload))


if __name__ == "__main__":
    main()
