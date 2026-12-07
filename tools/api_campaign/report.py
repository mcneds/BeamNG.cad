"""Project reviewed local gate evidence into a private dashboard checkpoint."""
import hashlib
import json
import os
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from .verdict import verdict
else:
    from verdict import verdict

ROOT = Path(__file__).resolve().parent
URL = "https://mochi.mcneds.dev/api/architecture"


def report(root):
    checkpoint = json.loads((root / "checkpoint.json").read_bytes())
    if checkpoint["version"] != 1:
        raise ValueError("Unsupported API checkpoint version")
    rows = []
    seen = set()
    for gate in checkpoint["milestones"]:
        identity = gate["id"]
        if identity in seen:
            raise ValueError("Duplicate milestone: " + identity)
        seen.add(identity)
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
            except (OSError, ValueError, AttributeError):
                status = "failed"
        rows.append(dict(label=gate["label"], status=status))
    next_step = checkpoint["next"]
    if any(row["status"] == "failed" for row in rows):
        next_step = "Review failed milestone evidence."
    snapshot = dict(milestones=rows, next=next_step)
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    return dict(observed=checkpoint["observed"], digest=digest, snapshot=snapshot)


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


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    payload = report(ROOT)
    if args.publish:
        publish(payload)
    print(json.dumps(payload))
