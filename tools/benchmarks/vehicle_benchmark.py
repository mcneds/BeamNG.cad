"""Original analytic vehicle fixture at the existing capture/worker boundary.

No native CAD application or simulator is used.  Names such as
``NativeUnitDensityProperties`` and ``solidworks-body-materials`` belong to the
existing interchange contract: all values emitted here are explicitly synthetic
analytic inputs, never measurements made by SolidWorks or a physical test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/benchmarks/analytic-roadster-v1"
PIPELINE_REVISION = "3d966f406beee793965c9d2ee6cfcfe72e97dfe5"
PROJECT_ID = "a0a11c00000040008000000000000001"
CONFIGURATION = "AnalyticRoadster"
SOURCE_DOCUMENT = "recipe.json"
IDENTITY = {"id": PROJECT_ID, "namespace": "analytic_roadster_v1"}
PROVENANCE = "Original procedural analytic fixture; no native CAD or physical measurements"
MATERIAL = {
    "name": "Synthetic isotropic steel model",
    "density_kg_m3": 7850.0,
    "young_pa": 205000000000.0,
    "poisson": 0.29,
    "shear_pa": 205000000000.0 / (2 * 1.29),
    "yield_pa": 360000000.0,
    "ultimate_pa": 560000000.0,
    "model": "linear_isotropic",
    "provenance": PROVENANCE,
    "validation": "assumed engineering inputs, not measured material properties",
}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def value_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def write_material_database(path):
    # The existing material provenance field hashes actual database bytes.
    # This canonical encoding is also the reviewed synthetic entry encoding.
    Path(path).write_bytes(json.dumps(MATERIAL,sort_keys=True,allow_nan=False).encode("utf-8"))


def verify_recipe(recipe):
    actual = value_digest({key:value for key,value in recipe.items() if key != "recipe_sha256"})
    if recipe.get("recipe_sha256") != actual:
        raise ValueError("Recipe digest differs from its analytic geometry and configuration")
    return actual


def assert_analytic_matches(actual, expected, path="Analytic values"):
    """Compare recomputed JSON values without relaxing source or byte identity.

    Float64 arithmetic can vary in its last bits across NumPy versions.  The
    relative tolerance matches the moment audit; the smaller absolute floor
    covers cancellation near zero without masking small inertia/section terms.
    JSON structure and non-floating scalar types and values remain exact.
    """
    import numpy as np
    if isinstance(expected,(float,np.floating)):
        if (not isinstance(actual,(float,np.floating))
                or not math.isfinite(actual) or not math.isfinite(expected)
                or not math.isclose(actual,expected,rel_tol=1e-12,abs_tol=1e-15)):
            raise ValueError(f"{path} differs: {actual!r} != {expected!r}")
    elif type(actual) is not type(expected):
        raise ValueError(f"{path} has a different type: {type(actual).__name__} != {type(expected).__name__}")
    elif isinstance(expected,dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"{path} has different keys")
        for key in expected:
            assert_analytic_matches(actual[key],expected[key],f"{path}.{key}")
    elif isinstance(expected,list):
        if len(actual) != len(expected):
            raise ValueError(f"{path} has a different length")
        for index,(value,goal) in enumerate(zip(actual,expected)):
            assert_analytic_matches(value,goal,f"{path}[{index}]")
    elif actual != expected:
        raise ValueError(f"{path} differs: {actual!r} != {expected!r}")


def use_pipeline(root):
    root = Path(root).resolve()
    pipeline = root / "beamng.cad/FramePipeline"
    if not pipeline.is_dir():
        raise ValueError("--pipeline-root must identify a BeamNG.cad checkout")
    for candidate in (root / "dependencies/cad-calibration/Vehicle Wizard",
                      root / "dependencies/cad-calibration/Test Harness", pipeline):
        sys.path.insert(0, str(candidate))
    return root


def primitive_moments(shape, density, thickness=0.0):
    """Closed-form mass, COM and central inertia, in BeamNG X/Y/Z metres."""
    import numpy as np
    kind = shape["kind"]
    if kind in ("box", "sheet"):
        size = np.array(shape["size"], dtype=float)
        if kind == "sheet":
            size[2] = thickness
        mass = float(np.prod(size)) * density
        inertia = mass / 12 * np.diag([
            size[1] ** 2 + size[2] ** 2,
            size[0] ** 2 + size[2] ** 2,
            size[0] ** 2 + size[1] ** 2,
        ])
        return mass, np.array(shape["center"], dtype=float), inertia
    if kind not in ("tube", "cylinder"):
        raise ValueError("Unsupported analytic primitive: " + kind)
    a, b = np.array(shape["a"], dtype=float), np.array(shape["b"], dtype=float)
    length = float(np.linalg.norm(b - a))
    axis = (b - a) / length
    outer = float(shape["radius"])
    inner = outer - float(shape["wall"]) if kind == "tube" else 0.0
    if not length > 0 or not 0 <= inner < outer:
        raise ValueError("Invalid analytic tube dimensions")
    mass = density * math.pi * (outer ** 2 - inner ** 2) * length
    axial = mass * (outer ** 2 + inner ** 2) / 2
    transverse = mass * (3 * (outer ** 2 + inner ** 2) + length ** 2) / 12
    inertia = transverse * np.eye(3) + (axial - transverse) * np.outer(axis, axis)
    return mass, (a + b) / 2, inertia


def native_boundary_measure(shape):
    """IBody2.GetMassProperties index 4: solid area or sheet perimeter.

    The existing contract uses SI units: square metres for a solid's complete
    boundary, and metres for a sheet's perimeter.  Tube area includes the inner
    and outer cylindrical walls and both annular end faces.
    """
    kind = shape["kind"]
    if kind == "box":
        x,y,z = shape["size"]
        return 2*(x*y+x*z+y*z)
    if kind == "sheet":
        x,y = shape["size"][:2]
        return 2*(x+y)
    if kind not in ("tube","cylinder"):
        raise ValueError("Unsupported analytic primitive: " + kind)
    length = math.dist(shape["a"],shape["b"])
    outer = shape["radius"]
    inner = outer-shape["wall"] if kind == "tube" else 0.
    return 2*math.pi*(outer+inner)*length + 2*math.pi*(outer**2-inner**2)


def combined_moments(moments):
    """Parallel-axis sum, independent of production mass fitting."""
    import numpy as np
    moments = list(moments)
    mass = sum(item[0] for item in moments)
    center = sum(m * p for m, p, _ in moments) / mass if mass else moments[0][1].copy()
    inertia = np.zeros((3, 3))
    for m, p, tensor in moments:
        delta = p - center
        inertia += tensor + m * (float(delta @ delta) * np.eye(3) - np.outer(delta, delta))
    return float(mass), center, inertia


def component_moments(item, material=MATERIAL):
    density = material["density_kg_m3"]
    thickness = item.get("thickness", 0.0)
    if item.get("surface_mass_mode") == "ignore":
        thickness = 0.0
    return combined_moments(primitive_moments(s, density, thickness) for s in item["primitives"])


def moment_record(moment):
    return {"mass_kg": moment[0], "center_m": moment[1].tolist(),
            "inertia_kg_m2": moment[2].tolist()}


def triangles(shape, sides=64):
    """Deterministic original triangle meshes; no external model assets."""
    import numpy as np
    kind = shape["kind"]
    if kind in ("box", "sheet"):
        center = np.array(shape["center"], dtype=float)
        size = np.array(shape["size"], dtype=float)
        if kind == "sheet":
            vertices = center + np.array([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]]) * size / 2
            return vertices[np.array([[0,1,2],[0,2,3]])]
        vertices = center + np.array([[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],
                                      [-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]]) * size / 2
        faces = [[0,2,1],[0,3,2],[4,5,6],[4,6,7],[0,1,5],[0,5,4],
                 [1,2,6],[1,6,5],[2,3,7],[2,7,6],[3,0,4],[3,4,7]]
        return vertices[np.array(faces)]
    a, b = np.array(shape["a"], dtype=float), np.array(shape["b"], dtype=float)
    axis = (b - a) / np.linalg.norm(b - a)
    reference = np.eye(3)[int(np.argmin(np.abs(axis)))]
    u = np.cross(axis, reference)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    angles = np.arange(sides) * (2 * math.pi / sides)
    radial = np.cos(angles)[:, None] * u + np.sin(angles)[:, None] * v
    outer = shape["radius"]
    inner = outer - shape["wall"] if kind == "tube" else 0.0
    rings = np.concatenate((a + outer * radial, b + outer * radial,
                            a + inner * radial, b + inner * radial))
    faces = []
    for i in range(sides):
        j = (i + 1) % sides
        faces.extend([[i,j,sides+j],[i,sides+j,sides+i]])
        if inner:
            faces.extend([[2*sides+i,3*sides+j,2*sides+j],
                          [2*sides+i,3*sides+i,3*sides+j]])
            faces.extend([[i,2*sides+j,j],[i,2*sides+i,2*sides+j],
                          [sides+i,sides+j,3*sides+j],[sides+i,3*sides+j,3*sides+i]])
        else:
            faces.extend([[i,2*sides+i,j],[sides+i,sides+j,3*sides+i]])
    return rings[np.array(faces)]


def write_mesh(path, points):
    """Binary STL in the existing contract's SolidWorks assembly coordinates."""
    import numpy as np
    # p_beamng = C p_contract.  Row-vector inverse is p_contract = p_beamng C.
    conversion = np.array([[1.,0.,0.],[0.,0.,-1.],[0.,1.,0.]])
    points = points @ conversion
    with Path(path).open("wb") as stream:
        stream.write(b"BeamNG.cad original analytic benchmark; synthetic geometry".ljust(80, b" "))
        stream.write(struct.pack("<I", len(points)))
        for triangle in points:
            normal = np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
            normal /= np.linalg.norm(normal)
            stream.write(struct.pack("<12fH", *normal, *triangle.ravel(), 0))


def geometry_record(owner, index, shape, item, material=MATERIAL):
    import numpy as np
    body = f"{owner}_body_{index:03d}"
    surface = shape["kind"] == "sheet"
    unit_mass, center, tensor = primitive_moments(shape, 1., 1. if surface else 0.)
    if surface:
        # Native surface properties describe a zero-thickness lamina; the
        # supported component reader adds the declared thickness separately.
        width, length = shape["size"][:2]
        tensor = unit_mass / 12 * np.diag([length**2, width**2, width**2+length**2])
    conversion = np.array([[1.,0.,0.],[0.,0.,-1.],[0.,1.,0.]])
    contract_center = conversion.T @ center
    contract_tensor = conversion.T @ tensor @ conversion
    native = [*contract_center, unit_mass, native_boundary_measure(shape), unit_mass,
              *np.diag(contract_tensor), -contract_tensor[0,1],
              -contract_tensor[0,2], -contract_tensor[1,2]]
    mass = primitive_moments(shape, material["density_kg_m3"], item.get("thickness", 0.0))[0]
    return dict(Id=body, Body=body, Component=owner, File=body+".stl",
                SourceDocument=SOURCE_DOCUMENT,Configuration=CONFIGURATION,
                BodyKind="surface" if surface else "solid", DensityKgM3=material["density_kg_m3"],
                MassKg=None if surface else mass, NativeUnitDensityProperties=native,
                NativeAxesAssembly=np.eye(3).tolist(), NativeCenterAssembly=contract_center.tolist(),
                MassSource=PROVENANCE, GeometrySource="procedural_analytic",
                SourceValidation="synthetic_not_native_cad")


def material_snapshot(records, material=MATERIAL):
    entry_hash = value_digest(material)
    bodies = []
    for record in records:
        bodies.append(material | dict(body_id=record["Id"], body=record["Body"],
            component=record["Component"], database="synthetic-material.json",
            database_sha256=entry_hash, entry_sha256=entry_hash, configuration=CONFIGURATION,
            assignment="synthetic_analytic_fixture", source_kind="synthetic_analytic"))
    return dict(format="solidworks-body-materials", version=1, units="SI", bodies=bodies,
                provenance=PROVENANCE, schema_note="Legacy transport schema, not a native application capture")


def analytic_expectations(recipe):
    import numpy as np
    per_component = {item["id"]: component_moments(item) for item in recipe["components"]}
    total = combined_moments(per_component.values())
    wheelbase = recipe["dimensions"]["wheelbase"]
    track = recipe["dimensions"]["track"]
    gravity = 9.80665
    rear = total[0] * gravity * total[1][1] / wheelbase
    front = total[0] * gravity - rear
    # This is an ideal bicycle/Ackermann geometric reference, not a prediction
    # that the recipe's finite-link steering realizes ideal Ackermann angles.
    reference_steer = math.radians(20.)
    radius = wheelbase / math.tan(reference_steer)
    inner = math.degrees(math.atan(wheelbase / (radius-track/2)))
    outer = math.degrees(math.atan(wheelbase / (radius+track/2)))
    member = next(item for item in recipe["components"] if item["id"] == "frame")["primitives"][0]
    length = float(np.linalg.norm(np.array(member["b"])-member["a"]))
    ro, ri = member["radius"], member["radius"]-member["wall"]
    area = math.pi * (ro**2-ri**2)
    second = math.pi / 4 * (ro**4-ri**4)
    return dict(format="beamng.cad.analytic-benchmark", version=1, provenance=PROVENANCE,
        components={key: moment_record(value) for key,value in per_component.items()},
        assembly=moment_record(total),
        static_axle_loads=dict(gravity_m_s2=gravity, wheelbase_m=wheelbase,
            front_n=front, rear_n=rear, front_fraction=front/(front+rear),
            assumptions="Level ground; rigid assembly; front axle Y=0, rear axle Y=wheelbase; no acceleration or aerodynamic loads"),
        ideal_steering=dict(wheelbase_m=wheelbase,track_m=track,bicycle_steer_deg=20.,
            turn_radius_m=radius,inside_deg=inner,outside_deg=outer,
            cotangent_difference=track/wheelbase,
            scope="Ideal geometric reference; no dynamic handling or finite-link steering validation"),
        elastic_coupon=dict(source_component="frame",primitive_index=0,length_m=length,
            outer_radius_m=ro,inner_radius_m=ri,area_m2=area,second_moment_m4=second,
            young_pa=MATERIAL["young_pa"],shear_pa=MATERIAL["shear_pa"],
            axial_stiffness_n_m=MATERIAL["young_pa"]*area/length,
            cantilever_tip_compliance_m_n=length**3/(3*MATERIAL["young_pa"]*second),
            torsional_stiffness_nm_rad=MATERIAL["shear_pa"]*2*second/length,
            scope="Linear homogeneous isolated tube; ideal supports; Euler-Bernoulli bending and Saint-Venant torsion"))


def reviewed_definition(recipe, components):
    import numpy as np
    fixed, halfshafts, shafts = {}, {}, {}
    component_by_id = {c["Id"]: c for c in components}
    for item in recipe["components"]:
        owner = item["id"]
        if owner not in component_by_id:
            continue
        if owner.endswith("_halfshaft"):
            shape = item["primitives"][0]
            halfshafts[owner] = dict(corner=owner[:2].upper(), inner=shape["a"], outer=shape["b"], plunge_m=.06)
            continue
        if owner in ("front_propshaft", "cvt_output_shaft"):
            shape = item["primitives"][0]
            shafts[owner] = dict(inner_role="front_diff" if owner == "front_propshaft" else "cvt",
                outer_role="rear_final_drive" if recipe["variant"] != "independent_rear" else "rear_diff",
                inner=shape["a"], outer=shape["b"], plunge_m=.03)
            continue
        mass, center, _ = component_moments(item)
        if owner == "frame" or any(token in owner for token in (
                "wishbone", "upright", "trailing_arm", "radius_rod", "tie_rod", "toe_link", "spring_damper", "wheel")) or not mass:
            continue
        xyz = np.concatenate([triangles(shape).reshape(-1,3) for shape in item["primitives"]])
        extent = np.ptp(xyz, axis=0)
        sx, sy = max(.015,extent[0]*.4), max(.015,extent[1]*.4)
        offsets = ([-sx,-sy,0],[sx,-sy,0],[-sx,sy,0],[sx,sy,0]) if owner.startswith("panel_") else ([-sx,-sy,0],[sx,-sy,0],[0,sy,0])
        fixed[owner] = [(center + offset).tolist() for offset in offsets]
    return dict(kind="vehicle_template", version=1, templates=recipe["templates"],
        hardpoints=recipe["hardpoints"],fixed_mounts=fixed,halfshafts=halfshafts,shafts=shafts,
        parameters=dict(travel_m=.16,steer_degrees=28.,tire_radius_m=.28,tire_width_m=.16,
                        frequency_hz=1.5,damping_ratio=.65),
        declaration_source=dict(kind="synthetic_analytic_recipe",recipe_sha256=recipe["recipe_sha256"],provenance=PROVENANCE))


def export_fixture(recipe_path, output, pipeline_root):
    use_pipeline(pipeline_root)
    from prepare_frame import COORDINATE_CONVENTION
    from component_representation import acknowledgement
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    recipe = read(recipe_path)
    verify_recipe(recipe)
    write(output / "recipe.json", recipe)
    write_material_database(output / "synthetic-material.json")
    write(output / "analytic-expectations.json", analytic_expectations(recipe))
    components = []
    hull = dict(Width=3,Height=2,Length=3,Offset=.01,Weld=.08,ProxyDivisor=7.,
                ProxyOffsetRatio=100.,Symmetry=True,SymmetryBisectFlip=False,
                SymmetryMergeDistance=.0001,Orientation="X-ZY",CoordinateConvention=COORDINATE_CONVENTION)
    for item in recipe["components"]:
        owner = item["id"]
        folder = output / "geometry" / owner
        folder.mkdir(parents=True)
        records = []
        for index, shape in enumerate(item["primitives"]):
            record = geometry_record(owner,index,shape,item)
            write_mesh(folder/record["File"],triangles(shape))
            records.append(record)
        geometry = dict(Format="beamng-cad-frame-geometry",Version=1,Units="metres",
                        MaterialSource="solidworks",Configuration=CONFIGURATION,Meshes=records,
                        SourceDocument=SOURCE_DOCUMENT,CoordinateSystem="assembly",
                        Assignment=dict(Id=owner,Configuration=CONFIGURATION,Hull=hull),Provenance=PROVENANCE,
                        CaptureKind="synthetic_analytic_contract_fixture")
        write(folder/"geometry.json", geometry)
        write(folder/"material-snapshot.json", material_snapshot(records))
        template = "calibrated_frame" if owner == "frame" else "panel" if owner.startswith("panel_") else "bulk"
        component = dict(Id=owner,Name=owner,MvpRole="panel" if owner.startswith("panel_") else owner,
                         Template=template,GeometryDirectory=str(folder),Configuration=CONFIGURATION,
                         CadSourceDocument=SOURCE_DOCUMENT,
                         BodyIds=[r["Id"] for r in records],SurfaceMassMode=item["surface_mass_mode"],
                         Thickness=item["thickness"],MassPolicy="cad",Representation="physical",Method="auto")
        if owner == "steering_rack":
            component["Method"] = "rigid"
        if item["surface_mass_mode"] == "ignore":
            component.update(Representation="visual_only",VisualParentId="frame")
            component["MassAcknowledgement"] = acknowledgement(component)
        components.append(component)
    project = dict(Version=3,Identity=IDENTITY,SourceDocument=SOURCE_DOCUMENT,Components=components,Anchors=[],Connections=[],
                   MvpTemplates=[dict(Category=k,Template=v) for k,v in recipe["templates"].items()],
                   TemplateDefinitionPath=str(output/"definition.json"),
                   Provenance=PROVENANCE)
    from mvp_inventory import configuration
    _, active, _ = configuration(read(Path(pipeline_root)/"beamng.cad/FramePipeline/template_catalog.json"),project)
    project["Components"] = [c for c in components if c["MvpRole"] in active]
    write(output/"definition.json", reviewed_definition(recipe,project["Components"]))
    write(output/"project.json",project)
    settings = output/"settings"
    write(settings/"main.materials.json",{})
    write(settings/"vehicle_info_settings.json",dict(modelId="mochi",mainPartName="mochi",generatedPartName="mochi",
        generatedJBeam="mochi.jbeam",defaultConfig="base",name="Analytic Roadster V1",brand="Synthetic",
        author="BeamNG.cad benchmark contributors",country="Other",description=PROVENANCE,bodyStyle="Frame",type="Car",
        years=dict(min=2026,max=2026),defaultPaintName1="Steel",paints={"Steel":dict(baseColor=[.35,.55,.65,1.])}))
    return project


def calibrate_fixture(source, output, pipeline_root, blender, cgal):
    use_pipeline(pipeline_root)
    from prepare_frame import prepare
    from vehicle_templates import frame_mount_plan
    import calibration_worker
    from build_static_frame import customize
    source, output = Path(source).resolve(), Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    project = read(source/"project.json")
    frame = next(c for c in project["Components"] if c["Template"] == "calibrated_frame")
    prepare(Path(frame["GeometryDirectory"])/"geometry.json",source/"settings",output/"prepared",blender,cgal,validate_sections=True)
    definition = read(source/"definition.json")
    write(output/"prepared/frame-mounts.json",frame_mount_plan(definition,project["Components"]))
    calibration_worker.prepare(output/"prepared",output/"generation")
    review = read(output/"generation/review.json")
    review.update(approved=True,approval_source="Deterministic analytic fixture; generated support and load selection reviewed by benchmark tool")
    write(output/"generation/review.json",review)
    calibration_worker.calibrate(output/"generation",live=False,save_report=False)
    calibration_worker.package(output/"generation","solidworks-assigned",output/"frame-package")
    profile = dict(Name="Analytic Roadster V1",Brand="Synthetic",Author="BeamNG.cad benchmark contributors",
                   Description=PROVENANCE,Configuration=CONFIGURATION,PreviewImage="")
    write(output/"profile.json",profile)
    customize(output/"frame-package/static_frame_build.json",output/"profile.json",output/"frame-namespaced",source/"project.json")
    project["FrameBuildReceipt"] = str(output/"frame-namespaced/static_frame_build.json")
    project["LastBuildReceipt"] = project["FrameBuildReceipt"]
    write(output/"project.json",project)
    return output/"project.json"


def canonical_zip(path):
    """Normalize container metadata only; preserve every packaged asset byte."""
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    with zipfile.ZipFile(path, "w") as archive:
        for name in sorted(contents):
            entry = zipfile.ZipInfo(name, date_time=(1980,1,1,0,0,0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, contents[name], compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as archive:
        if contents != {name:archive.read(name) for name in archive.namelist()}:
            raise AssertionError("Container normalization changed packaged asset bytes")


def capture_fixture(project_path, output, pipeline_root, source_root):
    """Create a new public synthetic capture using the existing capture API.

    The private working capture is preserved until publication completes.  The
    new dataset replaces location strings with logical relative locators and
    normalizes the frame ZIP headers.  It updates the affected inventory and
    receipt digests, then verifies them using the unchanged production reader.
    Calibration results, geometry, material values and JBeam remain unchanged.
    """
    use_pipeline(pipeline_root)
    import capture_manifest
    from vehicle_capture import publish_vehicle
    from build_static_frame import completed_build
    project_path, output = Path(project_path).resolve(), Path(output).resolve()
    source_root = Path(source_root).resolve()
    if output.exists():
        raise FileExistsError("Use a fresh benchmark capture directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = str(source_root)
    replaced = set()

    def locations(value):
        if isinstance(value, str):
            if value == prefix or value.startswith(prefix + os.sep):
                replaced.add(value.removeprefix(prefix).replace(os.sep,"/"))
                return "source-tree" + value.removeprefix(prefix).replace(os.sep,"/")
            return value
        if isinstance(value, list):
            return [locations(v) for v in value]
        if isinstance(value, dict):
            return {locations(k):locations(v) for k,v in value.items()}
        return value

    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary)/"capture"
        publish_vehicle(project_path,CONFIGURATION,stage)
        manifest = read(stage/"capture.json")
        for file in stage.rglob("*.json"):
            original = read(file)
            rewritten = locations(original)
            if rewritten != original:
                write(file,rewritten)
        manifest = locations(manifest)
        historical = list(manifest["vehicleBindings"]["geometry"]) + list(manifest["vehicleBindings"]["external"])
        if any(Path(path).is_absolute() for path in historical):
            raise ValueError("--source-root must contain every captured source location")
        receipt_path = stage/"frame/receipt.json"
        receipt = read(receipt_path)
        archive = receipt_path.parent/receipt["zip_file"]
        canonical_zip(archive)
        receipt["zip_sha256"] = digest(archive)
        receipt["calibration_files_sha256"] = {
            name:digest(receipt_path.parent/name) for name in receipt["calibration_files_sha256"]}
        write(receipt_path,receipt)
        source = Path(read(project_path)["TemplateDefinitionPath"]).parent
        for name in ("recipe.json","synthetic-material.json","analytic-expectations.json"):
            shutil.copyfile(source/name,stage/name)
            if name == "synthetic-material.json":
                if read(stage/name) != MATERIAL:
                    raise ValueError("Source material differs from the original synthetic fixture")
                write_material_database(stage/name)
            manifest["files"].append(dict(id="benchmark-"+name.removesuffix(".json"),kind="benchmark-input",path=name,sha256=digest(stage/name)))
        notices = [(ROOT/"LICENSE","licenses/GPL-3.0.txt"),
                   (ROOT/"LICENSE-EXCEPTION.txt","licenses/LICENSE-EXCEPTION.txt"),
                   (ROOT/"THIRD-PARTY-NOTICES.md","licenses/THIRD-PARTY-NOTICES.md"),
                   (FIXTURE/"LICENSE.txt","licenses/ASSET-LICENSE.txt")]
        for index,(source_notice,relative) in enumerate(notices):
            target = stage/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source_notice,target)
            manifest["files"].append(dict(id="license-"+str(index),kind="license",path=relative,sha256=digest(target)))
        provenance = dict(format="beamng.cad.synthetic-dataset",version=1,source_kind="procedural_analytic",
            native_cad_capture=False,simulator_recording=False,physical_validation=False,
            source_recipe_module="beamng.cad/FramePipeline/synthetic_vehicle.py",
            source_recipe_sha256=read(stage/"recipe.json")["recipe_sha256"],
            transformations=["Absolute fixture working locators replaced by source-tree relative logical locators",
                             "Frame ZIP timestamps, entry order and permission metadata normalized without changing asset bytes",
                             "Synthetic material database serialized canonically to match its recorded byte digest",
                             "Affected capture inventory and frame receipt hashes recomputed and verified"],
            locator_suffixes=sorted(replaced),provenance=PROVENANCE)
        write(stage/"benchmark-provenance.json",provenance)
        manifest["files"].append(dict(id="benchmark-provenance",kind="benchmark-provenance",path="benchmark-provenance.json",sha256=digest(stage/"benchmark-provenance.json")))
        for entry in manifest["files"]:
            entry["sha256"] = digest(stage/entry["path"])
        write(stage/"capture.json",manifest)
        capture_manifest.verify(stage/"capture.json")
        completed_build(receipt_path)
        # A public dataset must not retain an absolute source-machine locator.
        for file in stage.rglob("*.json"):
            if prefix in file.read_text(encoding="utf-8"):
                raise ValueError("Unnormalized source locator in " + str(file.relative_to(stage)))
        os.rename(stage,output)
    return capture_manifest.verify(output/"capture.json")


def bound_project(manifest_path):
    """Resolve only the contract's declared geometry bindings for offline audits."""
    import capture_manifest
    from vehicle_capture import geometry_fields
    manifest_path = Path(manifest_path).resolve()
    capture_manifest.verify(manifest_path)
    manifest = read(manifest_path)
    root = manifest_path.parent
    indexed = {entry["path"] for entry in manifest["files"]}
    project = read(root/"project.json")
    for owner, field in geometry_fields(project):
        relative = manifest["vehicleBindings"]["geometry"][owner[field]]
        if relative + "/geometry.json" not in indexed:
            raise ValueError("Uninventoried geometry binding: " + relative)
        owner[field] = str(root/relative)
    return project


def audit_capture(manifest_path, pipeline_root):
    use_pipeline(pipeline_root)
    import numpy as np
    import components
    from frame_harness.cad import Body,audit_body
    from frame_harness.materials import load_snapshot
    import capture_manifest
    manifest_path = Path(manifest_path).resolve()
    root = manifest_path.parent
    capture_manifest.verify(manifest_path)
    manifest = read(manifest_path)
    if manifest["projectId"] != PROJECT_ID:
        raise ValueError("This check accepts the original analytic benchmark identity only")
    provenance = read(root/"benchmark-provenance.json")
    if provenance.get("native_cad_capture") is not False or provenance.get("physical_validation") is not False:
        raise ValueError("Synthetic benchmark provenance must remain explicit")
    recipe = read(root/"recipe.json")
    recipe_hash = verify_recipe(recipe)
    if provenance.get("source_recipe_sha256") != recipe_hash:
        raise ValueError("Dataset provenance does not identify its actual recipe")
    if read(root/"synthetic-material.json") != MATERIAL:
        raise ValueError("Benchmark material differs from its declared synthetic model")
    if digest(root/"synthetic-material.json") != value_digest(MATERIAL):
        raise ValueError("Synthetic material database bytes do not match the recorded material provenance")
    expected = read(root/"analytic-expectations.json")
    assert_analytic_matches(expected,analytic_expectations(recipe),"Analytic expectations")
    project = bound_project(manifest_path)
    if project.get("SourceDocument") != SOURCE_DOCUMENT:
        raise ValueError("Project source document must identify the original analytic recipe")
    assert_analytic_matches(read(root/"definition.json"),reviewed_definition(recipe,project["Components"]),
                            "Reviewed joints, mounts or configuration")
    reports = {}
    read_moments = []
    recipe_components = {item["id"]:item for item in recipe["components"]}
    for component in project["Components"]:
        meshes,moments,geometry = components.read_geometry(component)
        assignment = geometry.get("Assignment") or {}
        if (geometry.get("Format") != "beamng-cad-frame-geometry" or geometry.get("Version") != 1
                or geometry.get("Units") != "metres" or geometry.get("CoordinateSystem") != "assembly"
                or geometry.get("SourceDocument") != SOURCE_DOCUMENT or geometry.get("Configuration") != CONFIGURATION
                or assignment.get("Id") != component["Id"] or assignment.get("Configuration") != CONFIGURATION
                or component.get("CadSourceDocument") != SOURCE_DOCUMENT or component.get("Configuration") != CONFIGURATION
                or component.get("BodyIds") != [r["Id"] for r,_ in meshes]):
            raise ValueError("Geometry ownership or coordinates differ for " + component["Id"])
        item = recipe_components[component["Id"]]
        if len(meshes) != len(item["primitives"]):
            raise ValueError("Body ownership differs from the analytic recipe for " + component["Id"])
        for index,((record,_),shape) in enumerate(zip(meshes,item["primitives"])):
            expected_record = geometry_record(component["Id"],index,shape,item)
            for key in ("Id","Body","Component","File","BodyKind","DensityKgM3","SourceDocument","Configuration"):
                if type(record.get(key)) is not type(expected_record[key]) or record.get(key) != expected_record[key]:
                    raise ValueError("Analytic native properties differ for " + record["Id"] + ": " + key)
            for key in ("MassKg","NativeUnitDensityProperties","NativeAxesAssembly","NativeCenterAssembly"):
                assert_analytic_matches(record.get(key),expected_record[key],
                                        "Analytic native properties for " + record["Id"] + ": " + key)
        read_moments.append(moments)
        goal = expected["components"][component["Id"]]
        np.testing.assert_allclose(moments[0],goal["mass_kg"],rtol=1e-12,atol=1e-12)
        np.testing.assert_allclose(moments[1],goal["center_m"],rtol=0,atol=1e-7 if not moments[0] else 1e-12)
        np.testing.assert_allclose(moments[2],goal["inertia_kg_m2"],rtol=1e-12,atol=1e-12)
        materials_path = Path(component["GeometryDirectory"])/"material-snapshot.json"
        load_snapshot(materials_path,[r["Id"] for r,_ in meshes])
        if read(materials_path) != material_snapshot([r for r,_ in meshes]):
            raise ValueError("Material properties or synthetic provenance differ for " + component["Id"])
        errors = []
        for record,triangles_array in meshes:
            if record["BodyKind"] == "surface":
                continue
            body = Body(record["Id"],triangles_array.reshape(-1,3),np.arange(triangles_array.size//3).reshape(-1,3))
            _,audit = audit_body(body)
            if not audit["valid"]:
                raise ValueError("Unclosed analytic solid " + record["Id"])
            volume_error = abs(audit["volume_m3"]/record["NativeUnitDensityProperties"][3]-1)
            if volume_error > .002:
                raise ValueError("Tessellation volume error exceeds 0.2% for " + record["Id"])
            errors.append(volume_error)
        reports[component["Id"]] = dict(moment_record(moments),solid_bodies=len(errors),
            max_tessellation_volume_relative_error=max(errors,default=0.))
    combined = combined_moments(read_moments)
    np.testing.assert_allclose(combined[0],expected["assembly"]["mass_kg"],rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(combined[1],expected["assembly"]["center_m"],rtol=0,atol=1e-12)
    np.testing.assert_allclose(combined[2],expected["assembly"]["inertia_kg_m2"],rtol=1e-12,atol=1e-12)
    return dict(capture=capture_manifest.verify(manifest_path),passed=True,components=reports,
                assembly=moment_record(combined),analytic=expected,
                scope="Offline interchange, mesh and analytical consistency; no native CAD or simulator execution")


def packaged_summary(output):
    output = Path(output)
    record = read(output/"static_frame_build.json")
    manifest = read(output/"manifest.json")
    with zipfile.ZipFile(output/record["zip_file"]) as archive:
        payload = {name:hashlib.sha256(archive.read(name)).hexdigest() for name in sorted(archive.namelist())}
    return dict(physics_sha256=record["physics_sha256"],payload_sha256=value_digest(payload),
        zip_sha256=record["zip_sha256"],files=payload,
        explicit_nodes=len(manifest["nodes"]),explicit_beams=manifest["explicit_beams"],
        wheels=len(manifest["wheels"]),joints=len(manifest["joints"]),
        captured_mass_kg=manifest["cad_dry_mass_kg"],generated_mass_kg=manifest["expected_dry_mass_kg"],
        numerical_support_mass_kg=manifest["numerical_mass"]["added_mass_kg"],
        recording_status=record["recording_status"],qualification_status=record["qualification_status"])


def guarded_relocated_build(manifest, output, pipeline_root, cgal, forbidden, evidence):
    """Child-process proof that ordinary Python I/O cannot use old inputs."""
    use_pipeline(pipeline_root)
    import capture_manifest
    from vehicle_capture import build_vehicle
    denied = [Path(path).resolve() for path in forbidden]
    blocked = []

    def deny_original_reads(event, arguments):
        if event != "open" or not arguments or not isinstance(arguments[0],(str,bytes,os.PathLike)):
            return
        path = Path(os.fsdecode(arguments[0])).resolve()
        if any(path == root or path.is_relative_to(root) for root in denied):
            blocked.append(path)
            raise PermissionError("Benchmark relocation guard rejected original input access")

    sys.addaudithook(deny_original_reads)
    # Even a nonexistent path must be rejected by our guard, rather than merely
    # failing with FileNotFoundError.  No user input is renamed or modified.
    for root in denied:
        try:
            with (root/"capture.json").open("rb"):
                pass
        except PermissionError as error:
            if "relocation guard" not in str(error):
                raise
        else:
            raise AssertionError("Relocation guard self-probe did not reject an original input")
    if len(blocked) != len(denied):
        raise AssertionError("Not every original input root was denied")
    data = read(manifest)
    legacy = list(data["vehicleBindings"]["geometry"]) + list(data["vehicleBindings"]["external"])
    if any(Path(path).is_absolute() or Path(path).exists() for path in legacy):
        raise AssertionError("Historical locator unexpectedly resolves outside the capture bindings")
    if any(root.exists() for root in denied[1:]):
        raise AssertionError("Owned original input stage still exists")
    snapshot = capture_manifest.verify(manifest)["snapshot"]
    build_vehicle(manifest,snapshot,output,cgal)
    if len(blocked) != len(denied):
        raise AssertionError("Generator attempted an original input read")
    proof = dict(original_stage_removed=True,original_stage_absent_observed=True,
        original_capture_read_guard=True,read_guard_self_probes_rejected=len(denied),
        unexpected_original_reads=0,historical_locators_absent=len(legacy),
        isolated_working_directory=True,relocated_generation_succeeded=True)
    write(evidence,proof)
    return proof


def unpack_capture(archive_path, output):
    """Expand a fresh original fixture directory without trusting ZIP paths."""
    import capture_manifest
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError("Use a fresh capture extraction directory")
    with zipfile.ZipFile(archive_path) as archive:
        # ZipInfo normalizes backslashes on Windows and truncates at NUL.
        # Validate the actual archive names before using the normalized keys.
        if any(info.orig_filename != info.filename for info in archive.infolist()):
            raise ValueError("Capture archive member name was normalized")
        names = archive.namelist()
        if len(set(name.casefold() for name in names)) != len(names):
            raise ValueError("Duplicate capture archive member")
        targets = []
        for name in names:
            parts = ["capture.json"] if name == "capture.json" else capture_manifest.check_path(name)
            info = archive.getinfo(name)
            if info.is_dir():
                raise ValueError("Capture archives contain files only")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Capture archives cannot contain symbolic links")
            target = output.joinpath(*parts).resolve()
            if not target.is_relative_to(output):
                raise ValueError("Capture archive path escapes its output directory")
            targets.append((info,target))
        if "capture.json" not in names:
            raise ValueError("Archive does not contain capture.json")
        output.mkdir(parents=True)
        for info,target in targets:
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(archive.read(info))
    return output/"capture.json"


def archive_capture(manifest, output, pipeline_root):
    use_pipeline(pipeline_root)
    import capture_manifest
    manifest, output = Path(manifest).resolve(), Path(output).resolve()
    snapshot = capture_manifest.verify(manifest)["snapshot"]
    entries = read(manifest)["files"]
    if output.exists():
        raise FileExistsError("Use a fresh benchmark archive path")
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,"x") as archive:
        for name in sorted(["capture.json",*[entry["path"] for entry in entries]]):
            path = manifest.parent/name
            data = path.read_bytes()
            expected = snapshot if name == "capture.json" else next(e["sha256"] for e in entries if e["path"] == name)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("Capture changed during archival")
            info = zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
    capture_manifest.verify(manifest,snapshot)
    return dict(snapshot=snapshot,archive_sha256=digest(output),artifacts=len(entries))


def run_benchmark(manifest, output, pipeline_root, cgal=None, golden=None):
    """Build twice through the unchanged worker, including a relocated capture."""
    use_pipeline(pipeline_root)
    import capture_manifest
    from vehicle_capture import build_vehicle
    if cgal is not None:
        cgal = str(Path(shutil.which(str(cgal)) or cgal).resolve())
        if not Path(cgal).is_file():
            raise FileNotFoundError("Configured Python executable is unavailable: " + cgal)
    manifest, output = Path(manifest).resolve(), Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    expected_golden = read(golden) if golden is not None else None
    if manifest.suffix.lower() == ".zip":
        if expected_golden and digest(manifest) != expected_golden["capture_archive_sha256"]:
            raise ValueError("Capture archive differs from the pinned golden")
        manifest = unpack_capture(manifest,output/"capture input")
    audit = audit_capture(manifest,pipeline_root)
    write(output/"input-audit.json",audit)
    snapshot = capture_manifest.verify(manifest)["snapshot"]
    if expected_golden and snapshot != expected_golden["snapshot"]:
        raise ValueError("Capture snapshot differs from the pinned golden")
    first_input = output/"original input stage"
    capture_manifest.publish(manifest,first_input,snapshot)
    build_vehicle(first_input/"capture.json",snapshot,output/"first",cgal)
    first = packaged_summary(output/"first")
    relocated = output/"relocated input with spaces"/"capture"
    relocated.parent.mkdir()
    capture_manifest.publish(first_input/"capture.json",relocated,snapshot)
    shutil.rmtree(first_input)
    if first_input.exists():
        raise AssertionError("Original owned input stage could not be removed")
    isolated = output/"isolated relocation cwd"
    isolated.mkdir()
    command = [sys.executable,str(Path(__file__).resolve()),"--pipeline-root",str(Path(pipeline_root).resolve()),
               "_relocated-build",str(relocated/"capture.json"),str(output/"second"),
               "--forbid-input",str(manifest.parent),"--forbid-input",str(first_input),
               "--evidence",str(output/"relocation-proof.json")]
    if cgal:
        command.extend(["--cgal",str(cgal)])
    subprocess.run(command,cwd=isolated,check=True)
    second = packaged_summary(output/"second")
    if first["physics_sha256"] != second["physics_sha256"] or first["files"] != second["files"]:
        raise AssertionError("Relocated generation changed physics or packaged payload bytes")
    expected_mass = audit["assembly"]["mass_kg"]
    for result in (first,second):
        if abs(result["captured_mass_kg"]-expected_mass)>1e-9:
            raise AssertionError("Generated mass input differs from analytic assembly mass")
        if abs(result["generated_mass_kg"]-expected_mass-result["numerical_support_mass_kg"])>.005:
            raise AssertionError("Generated mass does not account for declared numerical support mass")
        if result["wheels"] != 4 or result["recording_status"] != "not_run":
            raise AssertionError("Expected a four-wheel package with no simulator recording")
    comparisons = dict(physics_bytes_equal=True,payload_bytes_equal=True,
                       zip_bytes_equal=first["zip_sha256"]==second["zip_sha256"],
                       capture_unchanged=capture_manifest.verify(manifest)["snapshot"]==snapshot)
    if golden is not None:
        expected = expected_golden
        for key in ("physics_sha256","payload_sha256","explicit_nodes","explicit_beams","wheels","joints"):
            if first[key] != expected["build"][key]:
                raise AssertionError("Pinned golden mismatch for " + key)
        comparisons["golden_matched"] = True
    report = dict(format="beamng.cad.benchmark-result",version=1,passed=True,snapshot=snapshot,
        build=first,relocated_build=second,checks=comparisons,
        relocation=read(output/"relocation-proof.json"),
        producer=read(output/"first/capture-build.json")["producer"],
        pipeline_revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=pipeline_root,text=True).strip(),
        provenance=PROVENANCE,scope="Headless generation and analytical consistency; physical validation and simulator dynamics not run")
    write(output/"result.json",report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline-root",type=Path,default=ROOT)
    commands = parser.add_subparsers(dest="command",required=True)
    export = commands.add_parser("export")
    export.add_argument("output",type=Path)
    export.add_argument("--recipe",type=Path,default=FIXTURE/"recipe.json")
    calibrate = commands.add_parser("calibrate")
    calibrate.add_argument("source",type=Path)
    calibrate.add_argument("output",type=Path)
    calibrate.add_argument("--blender",default=shutil.which("blender"))
    calibrate.add_argument("--cgal",default=sys.executable)
    capture = commands.add_parser("capture")
    capture.add_argument("project",type=Path)
    capture.add_argument("output",type=Path)
    capture.add_argument("--source-root",type=Path,required=True)
    pack = commands.add_parser("pack")
    pack.add_argument("manifest",type=Path)
    pack.add_argument("output",type=Path)
    audit = commands.add_parser("audit")
    audit.add_argument("manifest",type=Path)
    audit.add_argument("--output",type=Path)
    run = commands.add_parser("run")
    run.add_argument("manifest",type=Path)
    run.add_argument("output",type=Path)
    run.add_argument("--cgal",default=sys.executable)
    run.add_argument("--golden",type=Path)
    child = commands.add_parser("_relocated-build",help=argparse.SUPPRESS)
    child.add_argument("manifest",type=Path)
    child.add_argument("output",type=Path)
    child.add_argument("--cgal",default=sys.executable)
    child.add_argument("--forbid-input",type=Path,action="append",required=True)
    child.add_argument("--evidence",type=Path,required=True)
    args = parser.parse_args(argv)
    if args.command == "export":
        export_fixture(args.recipe,args.output,args.pipeline_root)
    elif args.command == "calibrate":
        calibrate_fixture(args.source,args.output,args.pipeline_root,args.blender,args.cgal)
    elif args.command == "capture":
        print(json.dumps(capture_fixture(args.project,args.output,args.pipeline_root,args.source_root)))
    elif args.command == "pack":
        print(json.dumps(archive_capture(args.manifest,args.output,args.pipeline_root)))
    elif args.command == "audit":
        result = audit_capture(args.manifest,args.pipeline_root)
        if args.output:
            write(args.output,result)
        print(json.dumps(dict(passed=result["passed"],components=len(result["components"]),mass_kg=result["assembly"]["mass_kg"])))
    elif args.command == "run":
        result = run_benchmark(args.manifest,args.output,args.pipeline_root,args.cgal,args.golden)
        print(json.dumps(dict(passed=result["passed"],checks=result["checks"],result=str(args.output/"result.json"))))
    elif args.command == "_relocated-build":
        guarded_relocated_build(args.manifest,args.output,args.pipeline_root,args.cgal,args.forbid_input,args.evidence)
    return 0


if __name__ == "__main__":
    if os.environ.get("OPENBLAS_NUM_THREADS") != "1" or os.environ.get("PYTHONHASHSEED") != "0":
        environment = dict(os.environ,OPENBLAS_NUM_THREADS="1",PYTHONHASHSEED="0")
        os.execve(sys.executable,[sys.executable,*sys.argv],environment)
    raise SystemExit(main())
