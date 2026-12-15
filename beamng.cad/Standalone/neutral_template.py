"""Compile reviewed neutral references into the worker's v1 reviewed-template intake."""
import json

from attachment_contract import resolve as resolve_mounts
from component_representation import acknowledgement
from component_worker import validate_project
from full_vehicle_worker import ValidatedTemplateInput
from joint_authoring import requests
from neutral import valid_name
from neutral_properties import materialize, positive
from point_assignments import resolve
from shaft_chains import SHAFT_ROLES


def assemble(neutral, engineering, job):
    """Prepare an isolated worker project. The caller owns the disposable job directory."""
    if neutral.get("repair") or neutral.get("propertyRepair"):
        raise ValueError("Repair changed point or body inputs before preparation")
    if not neutral.get("selections") or not neutral.get("properties"):
        raise ValueError("Review point assignments and body properties before preparation")
    if engineering["steering"] != "frame_fixed_rack" or not valid_name(engineering["provenance"]):
        raise ValueError("This reviewed-template adapter requires a declared fixed rack and source")
    setup = neutral["setup"]
    project, resolved = resolve(neutral, setup, neutral["selections"])
    owners = {c["Id"]: c for c in project["Components"]}
    if engineering["components"].keys() != owners.keys():
        raise ValueError("Review the component settings of every occurrence")
    geometry = materialize(neutral, job / "geometry")
    for record in geometry:
        owner = record["Id"]
        component = owners[owner]
        options = engineering["components"][owner]
        if set(options) - {"Method", "VisualParentId"}:
            raise ValueError(f"Unsupported reviewed component setting on {owner}")
        component.update(record, Configuration=engineering["configuration"], **options)
        if component["Representation"] == "visual_only":
            parent = owners.get(options.get("VisualParentId"))
            if not parent or parent["Representation"] != "physical":
                raise ValueError(f"Choose the physical parent of {owner}")
            component["MassAcknowledgement"] = acknowledgement(component)
        elif "VisualParentId" in options:
            raise ValueError(f"Physical component {owner} cannot declare a visual parent")

    frame, = [key for key, c in owners.items() if c["MvpRole"] == "frame" and c["Representation"] == "physical"]
    fixed = {}
    mounts = {mount["id"]: mount for mount in resolve_mounts(project)}
    for site in setup["mounts"]:
        mount = mounts[site["id"]]
        if mount["parent"] != frame:
            raise ValueError("A v1 fixed frame mount must retain its declared frame parent")
        fixed.setdefault(mount["child"], []).append(mount["position"])

    hardpoints = {}
    for request in requests(project):
        corner, label = request["id"].split(".", 1)
        hardpoints.setdefault(corner, {})[label] = resolved[request["id"]][1]
    shafts, halfshafts = {}, {}
    for owner, component in owners.items():
        role = component["MvpRole"]
        if component["Representation"] != "physical" or (not role.endswith("_halfshaft") and role not in SHAFT_ROLES):
            continue
        spec = engineering["shafts"][owner]
        plunge = positive(spec["plunge_m"], "shaft plunge")
        if role.endswith("_halfshaft"):
            if set(spec) != {"plunge_m"}:
                raise ValueError(f"Unexpected halfshaft setting on {owner}")
            halfshafts[owner] = dict(corner=role[:2].upper(), inner=resolved[owner+".inner_joint"][1],
                                     outer=resolved[owner+".outer_joint"][1], plunge_m=plunge)
        else:
            if set(spec) != {"inner_role", "outer_role", "plunge_m"}:
                raise ValueError(f"Review both housing roles for {owner}")
            housed = {owners[k]["MvpRole"] for k in fixed}
            expected = {"front_diff", "rear_final_drive"} if role == "front_propshaft" else {
                "cvt", "rear_final_drive" if setup["templates"]["drivetrain"] == "cvt_rear_front_output" else "rear_diff"}
            if {spec["inner_role"], spec["outer_role"]} != expected or not expected <= housed:
                raise ValueError(f"Review the mounted housing roles for {owner}")
            shafts[owner] = dict(inner=resolved[owner+".input_joint"][1], outer=resolved[owner+".output_joint"][1], **spec)
    if set(engineering["shafts"]) != shafts.keys() | halfshafts.keys():
        raise ValueError("Review current shaft ownership")
    definition = dict(kind="vehicle_template", version=1, templates=setup["templates"], hardpoints=hardpoints,
                      fixed_mounts=fixed, halfshafts=halfshafts, shafts=shafts, parameters=engineering["parameters"])
    path = job / "definition.json"
    path.write_text(json.dumps(definition, allow_nan=False), encoding="utf-8")
    # The single-piece rack fixture uses the established reviewed JSON input route.
    # The neutral project persists every reviewed request, source and owner.
    project["JointWorkspace"]["Mode"] = "legacy"
    project.update(Version=3, Identity=dict(id=neutral["projectId"], namespace=engineering["namespace"]),
                   TemplateDefinitionPath=str(path.resolve()), Provenance=engineering["provenance"])
    validate_project(project)
    worker = ValidatedTemplateInput(project, packaging=True)
    return project, worker
