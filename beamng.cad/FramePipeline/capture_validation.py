"""Check portable input closure and ownership before invoking vehicle workers.

The capture inventory remains v1. Numerical and mechanical acceptance still
belongs to the production geometry readers, compiler and calibrated frame owner.
"""
import hashlib
import json
from pathlib import Path

import capture_manifest as capture
from capture_bindings import normalized_files, source_key


class Inventory:
    def __init__(self, path, snapshot):
        self.path = Path(path)
        self.verified = capture.verify(path, snapshot)
        raw, self.snapshot, files = capture.load_manifest(path, self.verified["snapshot"])
        self.manifest = json.loads(raw)
        self.root = self.path.resolve().parent
        self.files = {entry["path"]: entry for entry in files}

    def file(self, name):
        if name not in self.files:
            capture.fail("missing_binding", str(name), "Include the referenced artifact in the capture inventory")
        return capture.artifact(self.root, name)

    def read(self, name):
        data = self.file(name).read_bytes()
        if hashlib.sha256(data).hexdigest() != self.files[name]["sha256"]:
            capture.fail("changed_artifact", name)
        return data

    def json(self, name):
        raw = self.read(name)
        try:
            value = json.loads(raw)
        except (UnicodeError, ValueError):
            capture.fail("invalid_artifact", name, "Supply the declared JSON artifact")
        if not isinstance(value, dict):
            capture.fail("invalid_artifact", name, "Supply a JSON object")
        return value

    def pinned(self, name, digest):
        self.file(name)
        if self.files[name]["sha256"] != digest:
            capture.fail("incompatible_input", name, "Select the artifact identified by its engineering owner")


def body_ids(value, target, *, allow_empty=False):
    if (not isinstance(value, list) or not allow_empty and not value
            or any(not isinstance(item, str) or not item for item in value)
            or len(set(value)) != len(value)):
        capture.fail("invalid_body_ownership", target, "Capture distinct body IDs for the owning assignment")
    return set(value)


def validate_geometry(index, configuration, target, *, owner=None, document=None,
                      assignment_id=None, expected_bodies=None):
    """Validate index semantics shared by capture inspection and build admission."""
    if index.get("Format") != "beamng-cad-frame-geometry" or type(index.get("Version")) is not int or index["Version"] != 1:
        capture.fail("unsupported_geometry", target, "Use a supported version 1 geometry export")
    if index.get("Configuration") != configuration:
        capture.fail("wrong_configuration", target, "Capture this geometry in the selected assembly configuration")
    if index.get("Units") != "metres" or index.get("CoordinateSystem") != "assembly":
        capture.fail("incompatible_coordinates", target, "Capture geometry in assembly coordinates measured in metres")
    actual_document = index.get("SourceDocument")
    if (not isinstance(actual_document, str) or not actual_document
            or document is not None and source_key(actual_document) != source_key(document)):
        capture.fail("geometry_owner_mismatch", target, "Select the geometry from the assignment's source document")
    assignment = index.get("Assignment")
    if not isinstance(assignment, dict):
        capture.fail("geometry_owner_mismatch", target, "Capture the geometry with its saved assignment")
    if assignment_id is not None and assignment.get("Id") != assignment_id:
        capture.fail("geometry_owner_mismatch", target, "Capture the geometry for the selected component or member")
    if assignment.get("Configuration", configuration) != configuration:
        capture.fail("wrong_configuration", target, "Capture the saved assignment in the selected configuration")
    if owner and owner.get("Configuration", configuration) != configuration:
        capture.fail("wrong_configuration", target, "Select the component's captured configuration")
    meshes = index.get("Meshes")
    if not isinstance(meshes, list) or not all(isinstance(mesh, dict) for mesh in meshes):
        capture.fail("invalid_geometry", target, "Capture the component's mesh inventory")
    ids = body_ids([mesh.get("Id") for mesh in meshes], target)
    if expected_bodies is not None and ids != body_ids(expected_bodies, target):
        capture.fail("geometry_owner_mismatch", target, "Capture exactly the bodies assigned to this owner")
    return meshes


def _mapping(source, bindings, field, *, directory=False):
    mapping = bindings.get(field, {})
    if not isinstance(mapping, dict):
        capture.fail("invalid_binding", field, "Use a source-to-artifact mapping")
    paths = {}
    for locator, relative in mapping.items():
        if not isinstance(locator, str) or not locator or not isinstance(relative, str):
            capture.fail("invalid_binding", field, "Use nonempty source locators and relative artifact paths")
        name = relative + "/geometry.json" if directory else relative
        paths[locator] = source.file(name)
    normalized_files(paths)
    return mapping


def _full_structure(source):
    data = source.manifest
    bindings = data["vehicleBindings"]
    if not isinstance(bindings, dict):
        capture.fail("invalid_binding", "vehicleBindings", "Publish a complete vehicle capture")
    project = capture.project_record(source.read("project.json"), data["projectId"], "project.json")
    if type(project.get("Version")) is not int or project["Version"] not in (2, 3, 4):
        capture.fail("unsupported_project", "project.json", "Use a supported saved vehicle project version")
    from package_identity import validate_identity
    try:
        validate_identity(project["Identity"])
    except ValueError:
        capture.fail("invalid_project", "Identity", "Preserve the project's identity and vehicle namespace")
    config = data["configuration"]
    geometry = _mapping(source, bindings, "geometry", directory=True)
    external = _mapping(source, bindings, "external")
    fits = _mapping(source, bindings, "springFits")
    externals = normalized_files({key: value for key, value in external.items()})

    def sidecar(locator, expected=None):
        key = source_key(locator)
        if key not in externals:
            capture.fail("missing_binding", str(locator), "Include the referenced sidecar in the capture")
        name = externals[key].as_posix()
        if expected is not None:
            source.pinned(name, expected)
        return name

    components = project.get("Components")
    if not isinstance(components, list) or not components or not all(isinstance(c, dict) for c in components):
        capture.fail("invalid_project", "Components", "Supply the saved component inventory")
    ids = body_ids([c.get("Id") for c in components], "Components")
    owners = {c["Id"]: c for c in components}
    workspace = project.get("JointWorkspace") or {}
    if not isinstance(workspace, dict):
        capture.fail("invalid_project", "JointWorkspace")
    if workspace.get("Mode") == "authored" and workspace.get("ScanConfiguration", config) != config:
        capture.fail("wrong_configuration", "JointWorkspace", "Capture the authored joints in the selected configuration")
    indexes = {}
    physical_bodies = set()
    mesh_count = 0
    native_moments = 0
    surfaces = 0
    appearance_count = 0
    missing_optional = []

    def index_for(directory, owner, *, document, assignment_id=None, expected_bodies=None):
        if directory not in geometry:
            capture.fail("missing_binding", str(directory), "Capture this assignment's geometry")
        group = geometry[directory]
        name = group + "/geometry.json"
        index = source.json(name)
        meshes = validate_geometry(index, config, name, owner=owner, document=document,
                                   assignment_id=assignment_id, expected_bodies=expected_bodies)
        for mesh in meshes:
            filename = mesh.get("File")
            if not isinstance(filename, str) or len(capture.check_path(filename)) != 1:
                capture.fail("invalid_path", str(filename))
            source.file(group + "/" + filename)
            for appearance in mesh.get("AppearanceGroups") or []:
                texture = (appearance.get("Appearance") or {}).get("TextureFile")
                if texture:
                    sidecar(texture)
        if group + "/spring-fit.json" in source.files:
            fit = source.json(group + "/spring-fit.json")
            for stage in ("main", "tender"):
                texture = ((fit.get(stage) or {}).get("appearance") or {}).get("TextureFile")
                if texture:
                    sidecar(texture)
        indexes[group] = index
        return index, meshes, group

    for component in components:
        identifier = component["Id"]
        directory = component.get("GeometryDirectory")
        if not directory and identifier in (project.get("OptionalAttachmentGeometryIssues") or {}):
            missing_optional.append(identifier)
        else:
            expected = body_ids(component.get("BodyIds"), identifier)
            if expected & physical_bodies:
                capture.fail("duplicate_body_owner", identifier, "Assign each physical body to one component")
            physical_bodies.update(expected)
            document = component.get("CadSourceDocument") or project.get("SourceDocument")
            if not document:
                capture.fail("geometry_owner_mismatch", identifier, "Retain the assignment's source document identity")
            _, meshes, group = index_for(directory, component, document=document,
                                         assignment_id=identifier, expected_bodies=component["BodyIds"])
            mesh_count += len(meshes)
            native_moments += sum(m.get("NativeUnitDensityProperties") is not None for m in meshes)
            surfaces += sum(m.get("BodyKind") == "surface" for m in meshes)
            if component.get("Template") == "calibrated_frame":
                source.file(group + "/material-snapshot.json")
        if component.get("AppearanceDirectory"):
            # Appearance may use bodies owned physically by another component.
            index_for(component["AppearanceDirectory"], None,
                      document=component.get("AppearanceSourceDocument") or project.get("SourceDocument"),
                      assignment_id=identifier)
            appearance_count += 1
        coilover = component.get("AppearanceCoilover") or {}
        for piece in coilover.get("Pieces") or []:
            index_for(piece.get("GeometryDirectory"), piece,
                      document=piece.get("SourceDocument") or component.get("CadSourceDocument") or project.get("SourceDocument"),
                      expected_bodies=piece.get("BodyIds"))
            appearance_count += 1
        directory = coilover.get("FitGeometryDirectory")
        if directory:
            if directory not in fits:
                capture.fail("missing_binding", directory)
            fit = source.json(fits[directory])
            for stage in ("main", "tender"):
                texture = ((fit.get(stage) or {}).get("appearance") or {}).get("TextureFile")
                if texture:
                    sidecar(texture)

    members = workspace.get("Members") or []
    if not isinstance(members, list) or not all(isinstance(m, dict) for m in members):
        capture.fail("invalid_project", "JointWorkspace.Members")
    body_ids([m.get("Id") for m in members], "JointWorkspace.Members", allow_empty=True)
    for member in members:
        parent = owners.get(member.get("ComponentId"))
        if parent is None or not body_ids(member.get("BodyIds"), member["Id"]) <= set(parent.get("BodyIds") or []):
            capture.fail("geometry_owner_mismatch", member.get("Id"), "Capture members within their physical component owner")
        index_for(member.get("GeometryDirectory"), None,
                  document=parent.get("CadSourceDocument") or project.get("SourceDocument"),
                  assignment_id=member["Id"], expected_bodies=member["BodyIds"])

    if workspace.get("Mode") != "authored":
        definition = source.json("definition.json")
        plan = (definition.get("parameters") or {}).get("rigidity_mass_plan_path")
        if plan:
            sidecar(plan)
    else:
        definition = None
    selected = project.get("VehicleCalibration")
    if selected:
        name = selected.get("File")
        if not isinstance(name, str) or len(capture.check_path(name)) != 1:
            capture.fail("invalid_path", str(name))
        source.pinned("calibration/" + name, selected.get("Sha256"))

    frame = source.json("frame/receipt.json")
    if frame.get("identity") != project["Identity"] or not frame.get("calibration"):
        capture.fail("incompatible_frame", "frame/receipt.json", "Select this project's calibrated frame")
    source.pinned("frame/" + frame.get("zip_file", ""), frame.get("zip_sha256"))
    if frame.get("identity_export"):
        source.file("frame/identity/source.jbeam")
    for name, digest in (frame.get("calibration_files_sha256") or {}).items():
        source.pinned("frame/" + name, digest)
    calibration = frame["calibration"]
    original = str(calibration.get("generation", "")) + "/source/"
    for name in ("cad_source.dae", "material-snapshot.json"):
        sidecar(original + name, calibration.get("input_sha256", {}).get(name))
    if "welded-panels.json" in calibration.get("input_sha256", {}):
        sidecar(original + "welded-panels.json", calibration["input_sha256"]["welded-panels.json"])
    from build_static_frame import completed_build
    try:
        completed_build(source.file("frame/receipt.json"))
    except (OSError, ValueError, KeyError) as error:
        capture.fail("incompatible_frame", "frame/receipt.json", str(error))

    return {
        "components": len(ids), "physicalBodies": len(physical_bodies), "geometryGroups": len(indexes),
        "coverage": {
            "geometry": {"meshes": mesh_count, "units": "metres", "coordinates": "assembly"},
            "assembly": {"components": len(ids), "movingMembers": len(members), "cadFeatureTree": False},
            "joints": {"mode": workspace.get("Mode", "legacy"), "authored": len(workspace.get("Joints") or []),
                       "reviewedDefinition": definition is not None},
            "hardpoints": {"anchors": len(project.get("Anchors") or []), "bindings": len(workspace.get("Bindings") or [])},
            "physicalProperties": {"nativeMomentBodies": native_moments, "surfaceBodies": surfaces,
                                   "validationOwner": "components.read_geometry"},
            "appearances": {"separateAssignments": appearance_count, "externalArtifacts": len(external)},
            "calibration": {"frame": "verified", "vehicleProfile": bool(selected),
                            "historicalQualification": frame.get("qualification_status", "unrecorded")},
            "configuration": {"assembly": config, "projectVersion": project["Version"]},
            "provenance": {"inventory": "sha256", "frameReceipt": "verified"},
        },
        "optionalGeometryIssues": missing_optional,
    }


def validate_structure(manifest, snapshot):
    """Verify v1 bytes; for vehicle captures also check binding closure and owners."""
    source = Inventory(manifest, snapshot)
    from capture_variant import validate_lineage
    validate_lineage(source.manifest, source.root, list(source.files.values()))
    full = "vehicleBindings" in source.manifest
    result = dict(format="beamng.cad.capture-inspection", version=1, snapshot=source.snapshot,
                  projectId=source.manifest["projectId"], configuration=source.manifest["configuration"],
                  artifacts=len(source.files), fullVehicle=full,
                  validation={"inventory": "verified", "structure": "not_applicable",
                              "engineering": "not_run", "nativeCapture": "not_run", "runtime": "not_run"})
    if full:
        try:
            result.update(_full_structure(source))
        except capture.CaptureError:
            raise
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            capture.fail("invalid_vehicle_input", "capture.json", str(error))
        result["validation"]["structure"] = "verified"
    else:
        result["requiredOperation"] = "capture.saved"
    return result


def verify_vehicle(manifest, snapshot):
    """Admit a full portable vehicle input set; retain worker engineering checks."""
    if not isinstance(snapshot, str) or not snapshot:
        capture.fail("missing_snapshot", "capture.json", "Supply the expected capture SHA-256")
    result = validate_structure(manifest, snapshot)
    if not result["fullVehicle"]:
        capture.fail("missing_vehicle_inputs", "capture.json", "Publish a full vehicle capture with resolved inputs")
    return result
