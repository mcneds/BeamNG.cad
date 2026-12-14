"""Project the maintained API inventory and check its completion receipt."""

import hashlib
import json
import re


FINAL = "api-plan-complete"
CRITERION = ("Verify each inventoried engineering action through its public route, review interface-only "
             "classifications, and match the result through an independent client in every migrated family.")
COMPLETE = {"verified", "reviewed"}
PRIVATE = re.compile(r"\b[a-z]:[\\/]|\\\\|\bfile:|(?:^|[\s(\"'`])/[^\s/]+|\b(?:persist\w*ref\w*|nativeRef\w*)\s*[:=]", re.I)


def report_text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or PRIVATE.search(value):
        raise ValueError("Invalid API report text or private reference")
    return value


def inventory(buttons, catalog, wishlist):
    operations = {row["id"] for row in catalog["operations"]}
    if not buttons or not operations or len(operations) != len(catalog["operations"]) or wishlist["version"] != 1:
        raise ValueError("Incomplete API inventory")
    families = {}
    seen = set()
    for row in sorted(buttons, key=lambda item: (item["group"], item["id"])):
        key, coverage = row["id"], row["coverage"]
        if key in seen or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key) or coverage not in {"planned", "interface", "public"}:
            raise ValueError("Invalid button inventory entry")
        seen.add(key)
        routes = row.get("operations", [])
        if not isinstance(routes, list) or not set(routes) <= operations or (coverage == "public" and not routes):
            raise ValueError("Unknown or missing public operation")
        item = {"id": key, "label": report_text(row["label"], 200), "coverage": coverage,
                "description": report_text(row["description"], 2000)}
        if routes:
            item["operations"] = sorted(routes)
        families.setdefault(report_text(row["group"], 100), []).append(item)
    capabilities = []
    seen.clear()
    for row in sorted(wishlist["items"], key=lambda item: item["id"]):
        key, state = row["id"], row["state"]
        if (key in seen or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key)
                or state not in {"available", "planned", "implementing", "candidate", "deferred"}):
            raise ValueError("Invalid API capability entry")
        seen.add(key)
        if state != "available":
            milestone = row.get("milestone")
            capabilities.append({"id": key, "state": state, "title": report_text(row["title"], 200),
                                 "ownerLayer": report_text(row["ownerLayer"], 100),
                                 "acceptance": report_text(row["acceptance"], 2000),
                                 "milestone": None if milestone is None else report_text(milestone, 100)})
    scope = [sorted(buttons, key=lambda row: row["id"]), sorted(catalog["operations"], key=lambda row: row["id"])]
    pin = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(version=1, inventorySha256=pin, families=families, capabilities=capabilities)


def load_inventory(root, campaign):
    def read(path):
        return json.loads(path.read_bytes())

    plan = inventory(read(root / "beamng.cad/UI/button_help.json"),
                     read(root / "beamng.cad/FramePipeline/api_operations.json"), read(campaign / "wishlist.json"))
    plan["prompt"] = report_text((campaign / "GOAL.md").read_text(encoding="utf-8").strip(), 16000)
    return plan


def final_review(root, gate, roadmap, statuses):
    if any(status not in COMPLETE for key, status in statuses.items() if key != FINAL):
        return False
    if any(row["state"] in {"planned", "implementing"} for row in roadmap["capabilities"]):
        return False
    if any(row["coverage"] == "planned" for rows in roadmap["families"].values() for row in rows):
        return False
    try:
        directory = (root / "receipts").resolve()
        receipt = (directory / (FINAL + ".json")).resolve()
        if receipt.parent != directory:
            return False
        raw = receipt.read_bytes()
        if hashlib.sha256(raw).hexdigest() != gate["receiptSha256"]:
            return False
        review = json.loads(raw)
        if review["inventorySha256"] != roadmap["inventorySha256"] or review["version"] != 1:
            return False
        families = roadmap["families"]
        if set(review["families"]) != set(families):
            return False

        def accepted(milestone):
            return milestone != FINAL and statuses.get(milestone) in COMPLETE

        for family, rows in families.items():
            record = review["families"][family]
            routes = {op for row in rows if row["coverage"] == "public" for op in row["operations"]}
            if set(record["routes"]) != routes or not all(accepted(gate_id) for gate_id in record["routes"].values()):
                return False
            if routes:
                proof = record["independentClient"]
                if not accepted(proof["milestone"]) or not all(
                        report_text(proof[key], 2000) for key in ("caller", "matchedResult")):
                    return False
            interface = {row["id"] for row in rows if row["coverage"] == "interface"}
            decisions = record.get("interfaceReview", {})
            if set(decisions) != interface or not all(report_text(reason, 2000) for reason in decisions.values()):
                return False
        return True
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return False
