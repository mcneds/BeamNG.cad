"""Complete synthetic vehicle inputs for offline production-worker regressions.

The fixture combines the existing frame and template-graph test geometry. Its
calibration artifact is a package-integrity fixture, not a measured calibration
or native simulation result. It never opens a CAD document or game process.
"""
from pathlib import Path
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "beamng.cad/FramePipeline"),
               str(ROOT / "dependencies/cad-calibration/Test Harness")]

from test_static_frame import fixture as prepared_frame_fixture
from test_vehicle_template_graph import fixture as template_graph_fixture
from test_components import box_geometry
from test_solidworks_materials import material
from frame_harness.build import node_table, sha256, write_json
from frame_harness.cad import read_bodies
from prepare_frame import write_stl
from vehicle_templates import frame_mount_plan
import calibration_worker
import build_static_frame

CONFIGURATION = "PortableFixture"
PROJECT_ID = "d" * 32
MODEL = "portable_synthetic"
LIMITATION = "Synthetic package-integrity fixture; no native or physical qualification."


def _calibration_fixture(generation):
    """Use the existing calibration test's sealed artifact pattern."""
    from rigid_bracing import budget_connections

    case = generation / "study/4130-annealed"
    case.mkdir(parents=True)
    parts = json.loads((generation / "source/mochi_raw.jbeam").read_bytes())
    graph = parts["mochi"]
    nodes = {name: dict(position=value["position"], options=dict(nodeWeight=value["mass"]))
             for name, value in node_table(graph).items()}
    baseline = budget_connections(graph, nodes, [], limit=1e30)["baseline_step_eigenvalue"]
    # As in test_vehicle_template_graph, establish a safe synthetic sealed
    # block before exercising assembly. This is not a physical fit.
    scale = min(1., 1.6 / baseline)
    for section in ("beams", "torsionbars"):
        for value in graph.get(section, [])[1:]:
            options = value if isinstance(value, dict) else value[-1] if isinstance(value[-1], dict) else {}
            for key in ("beamSpring", "beamDamp", "spring", "damp"):
                if key in options:
                    options[key] *= scale
    write_json(case / "mochi.jbeam", parts)
    hashes = json.loads((generation / "snapshot.json").read_bytes())["source_sha256"]
    report = dict(offline_accepted=True, fixture=LIMITATION, synthetic_stiffness_scale=scale)
    write_json(case / "report.json", report)
    specification = dict(version=1, source_hashes=hashes, vehicle_file="mochi.jbeam",
                         vehicle_sha256=sha256(case / "mochi.jbeam"),
                         offline_accepted=True, geometry_valid=True, reference_config={},
                         condition_case="4130-annealed", report_sha256=sha256(case / "report.json"),
                         local_mount_reference_qualified=False, fixture=LIMITATION)
    write_json(case / "calibration.json", specification)
    write_json(generation / "study/calibration-study.json",
               dict(status="offline_complete", limitations=[LIMITATION], config={}, identity=dict(source=hashes),
                    candidates={"4130-annealed": dict(report, artifact_sha256=sha256(case / "calibration.json"))}))


def make_vehicle_inputs(directory):
    """Write a complete saved project and a production-packaged frame receipt."""
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    project, _, definition, moments = template_graph_fixture("primary")
    definition.update(kind="vehicle_template", version=1)
    # Optional panels are covered by their own tests. The saved primary recipe's
    # weightless nose has no independently owned physical attachment.
    project["Components"] = [c for c in project["Components"] if not c["Id"].startswith("panel_")]
    definition["components"] = [c for c in definition["components"] if not c["id"].startswith("panel_")]
    definition["fixed_mounts"] = {key: value for key, value in definition["fixed_mounts"].items()
                                  if not key.startswith("panel_")}
    project.update(Version=4, Identity=dict(id=PROJECT_ID, namespace=MODEL),
                   SourceDocument="unavailable/portable_fixture.SLDASM", Anchors=[], Connections=[],
                   MvpTemplates=[dict(Category=key, Template=value)
                                 for key, value in definition["templates"].items()])
    for component in project["Components"]:
        owner = component["Id"]
        mass, center, inertia = moments(component)[1]
        diagonal = np.diag(inertia) * 12 / mass
        extent = np.sqrt(np.maximum(0, diagonal.sum() / 2 - diagonal))
        geometry = directory / owner
        box_geometry(geometry, extent, center, mass)
        component.update(GeometryDirectory=str(geometry), Configuration=CONFIGURATION,
                         BodyIds=[owner], Method="convex", Spacing=.04)
        index = json.loads((geometry / "geometry.json").read_bytes())
        index.update(Format="beamng-cad-frame-geometry", Version=1, Units="metres",
                     CoordinateSystem="assembly", SourceDocument=project["SourceDocument"],
                     Configuration=CONFIGURATION, Assignment=dict(Id=owner), Fixture=LIMITATION)
        write_json(geometry / "geometry.json", index)

    frame = next(c for c in project["Components"] if c["Id"] == "frame")
    frame.update(Template="calibrated_frame", BodyIds=["fixture_frame"])
    prepared = directory / "prepared"
    prepared_frame_fixture(prepared)
    row = material("fixture_frame")
    row.update(name="Synthetic test material", database="synthetic-fixture",
               assignment="synthetic", configuration=CONFIGURATION)
    material_snapshot = dict(format="solidworks-body-materials", version=1, units="SI",
                             bodies=[row], fixture=LIMITATION)
    write_json(prepared / "material-snapshot.json", material_snapshot)
    write_json(prepared / "frame-mounts.json", frame_mount_plan(definition, project["Components"]))
    body = read_bodies(prepared / "mochi.dae")[0]
    triangles = body.vertices[body.faces]
    # The existing capture contract stores STL vertices in assembly coordinates.
    cad = triangles[:, :, [0, 2, 1]].copy()
    cad[:, :, 2] *= -1
    write_stl(directory / "frame/body.stl", cad)

    generation = directory / "calibration-generation"
    calibration_worker.prepare(prepared, generation)
    graph = json.loads((generation / "source/mochi_raw.jbeam").read_bytes())["mochi"]
    index = dict(Format="beamng-cad-frame-geometry", Version=1, Units="metres",
                 CoordinateSystem="assembly", SourceDocument=project["SourceDocument"],
                 Configuration=CONFIGURATION, Assignment=dict(Id="frame"), Fixture=LIMITATION,
                 Meshes=[dict(Id="fixture_frame", File="body.stl", Body="Synthetic frame",
                              MassKg=sum(v["mass"] for v in node_table(graph).values()))])
    write_json(directory / "frame/geometry.json", index)
    write_json(directory / "frame/material-snapshot.json", material_snapshot)
    _calibration_fixture(generation)
    calibration_worker.package(generation, "4130-annealed", directory / "packaged-frame")

    write_json(directory / "definition.json", definition)
    write_json(directory / "profile.json", dict(Name="Portable synthetic fixture", Brand="Test fixture",
               Author="BeamNG.cad tests", Description=LIMITATION, Configuration=CONFIGURATION))
    path = directory / "project.json"
    write_json(path, project)
    build_static_frame.customize(directory / "packaged-frame/static_frame_build.json",
                                 directory / "profile.json", directory / "owned-frame", path)
    project.update(FrameBuildReceipt=str(directory / "owned-frame/static_frame_build.json"),
                   TemplateDefinitionPath=str(directory / "definition.json"))
    write_json(path, project)
    return path
