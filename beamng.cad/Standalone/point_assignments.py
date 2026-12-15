"""Resolve reviewed neutral selections with the vehicle worker's catalog and binding operations."""
import json
from collections import defaultdict
from pathlib import Path

from neutral import Transform, csv_points, valid_name
from attachment_contract import resolve as resolve_mounts
from joint_authoring import _mirror_source, requests, resolve_bindings
from mvp_inventory import configuration
from shaft_chains import SHAFT_ROLES

CATALOG = Path(__file__).resolve().parents[1] / "FramePipeline/template_catalog.json"


def project_for(neutral, setup):
    catalog = json.loads(CATALOG.read_bytes())
    choices = setup["templates"]
    if set(choices) != {group["id"] for group in catalog["mvp_template_sets"]}:
        raise ValueError("Choose every vehicle template category")
    project = dict(MvpTemplates=[dict(Category=g["id"], Template=choices[g["id"]])
                                 for g in catalog["mvp_template_sets"]],
                   Anchors=[], Components=[], Connections=[], JointWorkspace=dict(Mode="authored", Bindings=[]))
    selected, active, _ = configuration(catalog, project)
    options = {g["id"]: next(o for o in g["options"] if o["id"] == selected[g["id"]]["id"])
               for g in catalog["mvp_template_sets"]}
    if any(not option.get("joint_requests") for key, option in options.items() if key.endswith("_suspension")):
        raise ValueError("Selected suspension has no supported hardpoint requests")
    roles = {row["id"]: row for row in catalog["mvp_roles"] if row["id"] in active}
    identifiers = {group["id"] for group in neutral["occurrences"]}
    if set(setup["groups"]) != identifiers:
        raise ValueError("Review the role of every imported occurrence")
    owners = defaultdict(list)
    tagged = defaultdict(list)
    # JSON key order is not an engineering decision. Preserve explicit component numbering across saves.
    order = setup.get("componentOrder", sorted(identifiers))
    if not isinstance(order, list) or len(order) != len(identifiers) or set(order) != identifiers:
        raise ValueError("Review component order against the imported occurrences")
    for key in order:
        group = setup["groups"][key]
        role = group["role"]
        if role not in roles:
            raise ValueError(f"{key}: inactive role {role}")
        representation = group["representation"]
        if representation not in ("physical", "visual_only"):
            raise ValueError(f"{key}: missing physical or appearance decision")
        tagged[role].append(key)
        if representation == "physical":
            owners[role].append(key)
        component = dict(Id=key, Name=key, MvpRole=role, Template=roles[role]["representation"],
                         Representation=representation)
        project["Components"].append(component)
    for role, rule in roles.items():
        if rule["required"] and not owners[role]:
            raise ValueError(f"Assign required role {role}")
        if len(tagged[role]) > 1 and (not rule["repeatable"] or role in SHAFT_ROLES):
            raise ValueError(f"Review multiple owners for {role}")
    return project


def requirements(project, setup):
    rows = {}
    catalog = {}
    physical = {c["Id"]: c for c in project["Components"] if c["Representation"] == "physical"}

    def add(key, owner, parent=None):
        if not valid_name(key) or key in rows or owner not in physical:
            raise ValueError(f"Duplicate request or missing owner for {key}")
        rows[key] = dict(id=key, owner=owner, parent=parent)

    for request in requests(project):
        catalog[request["id"]] = request
        matches = [key for key, c in physical.items() if c["MvpRole"] == request["role"]]
        if len(matches) != 1:
            raise ValueError(f"Review owner of {request['id']}")
        add(request["id"], matches[0])
    for owner, c in physical.items():
        role = c["MvpRole"]
        if role.endswith("_halfshaft"):
            ends = ("inner_joint", "outer_joint")
        elif role in SHAFT_ROLES:
            ends = ("input_joint", "output_joint")
        else:
            continue
        for end in ends:
            key = f"{owner}.{end}"
            add(key, owner)
            catalog[key] = dict(id=key, role=role, marker=end)
            if end == "outer_joint":
                rows[key]["reuse"] = role[:2].upper() + ".hub"
    for key, request in catalog.items():
        opposite = _mirror_source(request, catalog)
        if opposite and setup.get("mirrorPlane") == "vehicle-x=0":
            rows[key]["mirror"] = opposite["id"]
    for site in setup["mounts"]:
        parent, child = site["parent"], site["child"]
        if parent not in physical or parent == child:
            raise ValueError(f"Review parent of {site['id']}")
        add(site["id"], child, parent)
    return rows


def retained_choices(before, after, changes):
    """Recheck ownership, through mirrored and reused dependencies, before retaining any choice."""
    setup = before["setup"]
    # The reviewed setup still owns the original requests even after losing an occurrence.
    previous_roles = {"occurrences": [{"id": key} for key in setup["groups"]]}
    old_rows = requirements(project_for(previous_roles, setup), setup)
    new_ids = {item["id"] for item in after["occurrences"]}
    affected = {owner for entries in changes["bodies"].values() for owner, _ in entries}
    moved = {name for entries in changes["points"].values() for name in entries}
    measured = set(changes["points"]["added"]) | set(changes["points"]["changed"])
    keep = {}
    repair = {}
    for choice in before["selections"]:
        key = choice["id"]
        source = choice["source"]
        row = old_rows[key]
        if choice["owner"] != row["owner"] or key in keep or key in repair:
            raise ValueError(f"Review original owner of {key}")
        if row["owner"] in affected or row["parent"] in affected:
            repair[key] = "Owner geometry changed"
        elif choice["mode"] == "point" and source in moved:
            repair[key] = f"Review location {source}"
        elif key in measured:
            # A newly measured exception can supersede a mirror, a reuse or a manual alias.
            repair[key] = f"Review new measurement {key}"
        else:
            keep[key] = choice
    while True:
        lost = [key for key, choice in keep.items() if choice["mode"] != "point" and choice["source"] not in keep]
        if not lost:
            break
        for key in lost:
            repair[key] = "Review source " + keep.pop(key)["source"]
    after.update(setup=setup, selections=list(keep.values()), repair=repair)
    if new_ids == setup["groups"].keys() and not repair and not before.get("repair"):
        resolve(after, setup, after["selections"])
    else:
        # Keep previous holds until the user explicitly reassigns the point.
        repair.update(before.get("repair", {}))
    return dict(retained=len(keep), repair=repair, groups=sorted(new_ids ^ setup["groups"].keys()))


def review_rows(project, setup):
    rows = requirements(project_for(project, setup), setup)
    if setup == project.get("setup"):
        for choice in project["selections"]:
            row = rows[choice["id"]]
            if row["owner"] != choice["owner"]:
                raise ValueError("Review changed point owner")
            row.update(mode=choice["mode"], source=choice["source"])
        for key, reason in project.get("repair", {}).items():
            if key in rows:
                rows[key]["repair"] = reason
    return list(rows.values())


def resolve(neutral, setup, selections):
    project = project_for(neutral, setup)
    rows = requirements(project, setup)
    transform = Transform(**neutral["transform"])
    locations = {key: transform.vehicle(value).tolist()
                 for key, value in csv_points(neutral["locations"].encode()).items()}
    choices = {}
    for choice in selections:
        key = choice["id"]
        if key in choices or key not in rows or choice["owner"] != rows[key]["owner"]:
            raise ValueError(f"Duplicate request or foreign owner for {key}")
        choices[key] = choice
    missing = rows.keys() - choices.keys()
    if missing:
        raise ValueError(f"Unresolved request {sorted(missing)[0]}")

    def anchor(key, owner, position):
        project["Anchors"].append(dict(Id=key, ComponentId=owner, Name=key, Position=position, Status="resolved"))
        return key

    def bind(key, position=None, mirror=None):
        owner = rows[key]["owner"]
        parent = rows[key]["parent"]
        if parent is not None:
            if mirror:
                raise ValueError("A mount needs an explicitly selected location")
            project["Connections"].append(dict(Id=key, Name=key, Template="fixed",
                AnchorA=anchor("parent:" + key, parent, position), AnchorB=anchor("child:" + key, owner, position)))
            return
        binding = dict(Request=key, ComponentId=owner, Status="resolved")
        if mirror:
            binding.update(Point="mirror", MirrorRequest=mirror)
        else:
            binding.update(Point="anchor", AnchorId=anchor("point:" + key, owner, position))
        project["JointWorkspace"]["Bindings"].append(binding)

    used = set()
    for key, choice in choices.items():
        source = choice["source"]
        if choice["mode"] == "point":
            if source not in locations or source in used:
                raise ValueError(f"{key}: select an existing point or explicitly reuse a request")
            used.add(source)
            bind(key, locations[source])
        elif choice["mode"] == "mirror":
            if setup.get("mirrorPlane") != "vehicle-x=0" or choices.get(source, {}).get("mode") != "point":
                raise ValueError(f"{key}: confirm the vehicle plane and a direct source")
            bind(key, mirror=source)
        elif choice["mode"] != "reuse":
            raise ValueError(f"Unknown assignment for {key}")
    values = resolve_bindings(project)
    values.update({m["id"]: m["position"] for m in resolve_mounts(project)})
    for key, choice in choices.items():
        if choice["mode"] != "reuse":
            continue
        source = choice["source"]
        if source not in values:
            raise ValueError(f"{key}: choose a resolved source for reuse")
        bind(key, values[source])
    values = resolve_bindings(project)
    values.update({m["id"]: m["position"] for m in resolve_mounts(project)})
    if values.keys() != rows.keys():
        raise ValueError("Some requested positions were not resolved by the worker")
    return project, {key: (rows[key]["owner"], position) for key, position in values.items()}
