"""Reopen fresh project/profile pairs and compare their contents across the real buttons and offline client."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def content_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_saved_projects(run, build_dir, client_names):
    seed = run / "native-project.json"
    seed_profile = Path(str(seed) + ".profile.json")
    doc = Path(read(seed)["SourceDocument"])
    catalog_file = build_dir / "FramePipeline/template_catalog.json"
    catalog = read(catalog_file)
    defaults = {s["id"]: s["default"] for s in catalog["mvp_template_sets"]}
    selected = read(run / "layout-choices.json")
    require(set(selected) == {"front_suspension", "rear_suspension"}, "Review the two suspension layout choices")
    selected = defaults | selected
    require(selected != defaults, "Seed fixture must exercise a changed layout")
    proof = {}
    identities = {read(seed)["Identity"]["id"]}
    for mode in ("authored", "legacy", "layout"):
        choices = selected if mode == "layout" else defaults
        expected_roles = set(catalog["mvp_base_roles"])
        for category in catalog["mvp_template_sets"]:
            option, = (o for o in category["options"] if o["id"] == choices[category["id"]])
            expected_roles.update(option["roles"])
        if mode in ("authored", "layout"):
            expected_roles -= {"front_diff", "fl_halfshaft", "rear_final_drive", "rr_halfshaft", "engine",
                               "fr_halfshaft", "cvt", "front_propshaft", "rl_halfshaft"}
        roles = [role["id"] for role in catalog["mvp_roles"] if role["required"] and role["id"] in expected_roles]
        clients = {}
        for client in client_names:
            path = run / (client + "-" + mode + ".beamng-project.json")
            profile_path = Path(str(path) + ".profile.json")
            receipt_path = run / (client + "-" + mode + "-receipt.json")
            p, profile, receipt = read(path), read(profile_path), read(receipt_path)
            ids = [c["Id"] for c in p["Components"]]
            identity = p["Identity"]
            require(len(set(ids)) == len(ids) and all(re.fullmatch("[0-9a-f]{32}", item) for item in ids), "Invalid component IDs")
            require(re.fullmatch("[0-9a-f]{32}", identity["id"]) and identity["id"] not in identities
                    and identity["namespace"].endswith("_" + identity["id"][:8]), "Fresh identity was reused")
            identities.add(identity["id"])
            facts = {"Version": 1, "Operation": "project.createFresh", "ProjectPath": str(path.resolve()),
                     "ProjectId": identity["id"], "VehicleNamespace": identity["namespace"], "Document": str(doc),
                     "DocumentSha256": digest(doc), "CatalogSha256": digest(catalog_file), "ProjectSha256": digest(path),
                     "ProfileSha256": digest(profile_path), "TemplateChoices": choices,
                     "SeedProjectSha256": digest(seed) if mode == "layout" else None,
                     "SeedProfileSha256": digest(seed_profile) if mode == "layout" else None,
                     "ComponentIds": ids, "ComponentRoles": roles, "AuthoringMode": "legacy" if mode == "legacy" else "authored"}
            for key, expected in facts.items():
                require(receipt[key] == expected, f"{client}/{mode}: receipt mismatch in {key}")
            require(p["JointWorkspace"]["Mode"] == facts["AuthoringMode"] and Path(p["SourceDocument"]) == doc
                    and [c["MvpRole"] for c in p["Components"]] == roles, "Incorrect workspace mode, assembly or groups")
            require(not p.get("Anchors") and not p.get("Connections") and all(not p.get(k) for k in (
                "FrameBuildReceipt", "LastBuildReceipt", "PhysicsBuildReceipt", "PhysicsTemplateReceipt", "TemplateDefinitionPath")), "Unexpected imported physics")
            for c in p["Components"]:
                require(all(not c.get(k) for k in ("BodyIds", "Selections", "GeometryDirectory", "AppearanceDirectory", "AppearanceSelections")), "Group already assigned")
                del c["Id"]
            if mode in ("authored", "layout"):
                require(p["Driveline"]["version"] == 3 and p["JointWorkspace"]["RackMotion"]["AxisSource"] == "unconfigured", "Wrong native driveline defaults")
            if mode == "layout":
                require(profile == read(seed_profile), "Seed profile was not preserved")
                saved_choices = {choice["Category"]: choice["Template"] for choice in p["MvpTemplates"]}
                require(all(saved_choices.get(k, defaults[k]) == v for k, v in choices.items()), "Saved layout choices differ")
            else:
                require(profile["Name"] == doc.stem, "Wrong fresh profile label")
            p.pop("Identity")
            clients[client] = {"projectId": identity["id"], "receiptSha256": digest(receipt_path), "projectSha256": digest(path),
                               "profileSha256": digest(profile_path), "normalizedProjectSha256": content_hash(p)}
        proof[mode] = {"roles": roles, "choices": choices, "clients": clients}
    return {"catalogSha256": digest(catalog_file), "documentSha256": digest(doc), "seedSha256": digest(seed),
            "seedProfileSha256": digest(seed_profile), "modes": proof}


def check_guards(run, contention):
    guards = read(run / "fresh-api-guards.json")
    expected = {"stale_document", "invalid_mode", "cancelled", "stale_project", "stale_profile", "wrong_document", "invalid_layout"}
    require(len(guards["blockers"]) == len(expected) and set(guards["blockers"]) == expected, "Guard coverage differs")
    require(not list((run / "fresh-guards").glob("rejected.json*")), "Rejected request left output")
    race = read(contention)
    require(race == {"occupiedRejected": True, "partialProject": False, "occupiedProfilePreserved": True,
                     "accepted": 1, "publishedPair": True}, "Fresh project contention failed")
    require(not list(run.rglob(".fresh-project-*")), "Fresh staging directory survived completion")
    return guards, race


def compare(run, build_dir, contention, output):
    evidence = check_saved_projects(run, build_dir, ("button", "api"))
    for mode, proof in evidence["modes"].items():
        clients = proof["clients"]
        require(clients["button"]["normalizedProjectSha256"] == clients["api"]["normalizedProjectSha256"]
                and clients["button"]["profileSha256"] == clients["api"]["profileSha256"], "Saved outputs differ for " + mode)
    guards, race = check_guards(run, contention)
    host = (run / "capture-host.log").read_text(encoding="utf-8-sig").splitlines()[0]
    pid, dll = re.fullmatch(r"SolidWorks process (\d+); STA; branch assembly (.+)", host).groups()
    require(Path(dll).resolve() == (build_dir / "beamng.cad.dll").resolve() and int(pid) != guards["process"], "Wrong test client or binary")
    receipt = {"version": 1, "operation": "project.createFresh", "nativeRun": run.name,
               "runtime": (run / "fresh-runtime.txt").read_text().strip(), "hostProcess": int(pid),
               "addInSha256": digest(Path(dll)), **evidence, "guards": guards, "contention": race}
    output.write_bytes((json.dumps(receipt, indent=2) + "\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "build_directory", "contention", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    compare(args.run, args.build_directory, args.contention, args.output)
