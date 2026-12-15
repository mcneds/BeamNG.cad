"""Bind reviewed elastic properties to the same bodies as the measured mass properties."""
import hashlib
import json
from pathlib import Path

from neutral import valid_name
from neutral_properties import worker_id
from component_representation import acknowledgement


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, allow_nan=False, indent=2)


def prepare_materials(neutral, project, configuration, hull):
    from frame_harness.materials import load_snapshot

    if not valid_name(configuration):
        raise ValueError("Name the reviewed assembly configuration")
    entries = neutral["properties"]["bodies"]
    by_body = {worker_id(row["occurrence"], row["body"]): row for row in entries}
    for key, body in by_body.items():
        material = body.get("material")
        if not isinstance(material, dict) or not valid_name(material.get("provenance")):
            raise ValueError(f"Review material and provenance for {key}")
        if not valid_name(material.get("name")):
            raise ValueError(f"Review material name for {key}")
    source = digest(neutral["properties"])
    for component in project["Components"]:
        folder = Path(component["GeometryDirectory"])
        geometry = folder / "geometry.json"
        package = json.loads(geometry.read_bytes())
        package.update(Assignment=dict(Id=component["Id"], Hull=hull, Configuration=configuration),
                       SourceDocument=project["SourceDocument"], Configuration=configuration,
                       CaptureKind="reviewed_neutral", MaterialSource="reviewed_neutral",
                       Provenance=project["Provenance"])
        records = []
        for mesh in package["Meshes"]:
            mesh.update(Configuration=configuration, SourceDocument=project["SourceDocument"])
            body = by_body[mesh["Id"]]
            material = body["material"]
            if material.get("density_kg_m3") != mesh["DensityKgM3"]:
                raise ValueError(f"Reviewed material density disagrees with mass properties for {mesh['Id']}")
            records.append(dict(material, body_id=mesh["Id"], body=mesh["Body"], component=component["Id"],
                                database="neutral-properties", database_sha256=source, entry_sha256=digest(material),
                                configuration=configuration, assignment="explicit_body", source_kind="reviewed_neutral"))
        path = folder / "material-snapshot.json"
        write(path, dict(format="beamng.cad.neutral-materials", version=1, units="SI", bodies=records))
        load_snapshot(path, [r["Id"] for r in package["Meshes"]])
        geometry.write_text(json.dumps(package, allow_nan=False, indent=2), encoding="utf-8")
        if component["Representation"] == "visual_only":
            component["MassAcknowledgement"] = acknowledgement(component)
