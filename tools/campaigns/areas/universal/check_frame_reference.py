"""Compare the raw neutral frame under the benchmark's saved load cases with its recorded CAD reference."""
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "beamng.cad/Standalone"))
import neutral
import neutral_properties
from check_neutral import benchmark
from check_seat_camera import ARCHIVE_SHA, FIXTURE
from components import read_geometry
from frame_harness.build import node_table
from frame_harness.cad import audit_body, extract_member, read_bodies
from frame_harness.generation import scenario
from frame_harness.reference import build_frame, solve_frame
from prepare_frame import write_dae


def run(parent, output):
    output.mkdir()
    assert benchmark.digest(FIXTURE / "capture.zip") == ARCHIVE_SHA
    recipe = benchmark.read(FIXTURE / "recipe.json")
    benchmark.verify_recipe(recipe)
    selected, = [c for c in recipe["components"] if c["role"] == "frame"]
    source = neutral.load_project(parent/"measured.json", benchmark.digest(parent/"measured.json"))
    components = neutral_properties.materialize(source, output/"geometry")
    frame, = [c for c in components if c["Id"] == selected["id"]]
    meshes, _, _ = read_geometry(frame)
    # The fixture producer explicitly specifies this synthetic material for the named Roadster frame.
    material = benchmark.MATERIAL
    for record, _ in meshes:
        assert record["DensityKgM3"] == material["density_kg_m3"]
    dae = output/"frame.dae"
    write_dae(dae, meshes)
    sections = {}
    for body in read_bodies(dae):
        audited, check = audit_body(body)
        assert check["valid"], body.name
        sections[body.name] = extract_member(audited)
    assert sections.keys() == {r["Id"] for r,_ in meshes}
    frame_model = build_frame(sections, materials={key:material for key in sections})
    strengths = {k:material["yield_pa"] for k in sections}
    sealed = parent/"sealed/frame"
    part, = benchmark.read(sealed/"identity/source.jbeam").values()
    positions = {key:np.array(row["position"]) for key,row in node_table(part).items()}
    config = benchmark.read(sealed/"calibration/reference.json")
    results = benchmark.read(sealed/"calibration/report.json")["responses"]
    assert set(config["reference_cases"]) == results.keys()
    maximum = dict(compliance_m_n=0., first_yield_force_n=0.)
    witnesses = {}
    observed = {}
    yield_member_differences = []
    # Same discretized geometry and loads. Permit one part per million for exporter and solver rounding.
    limit = 1e-6
    for name in config["reference_cases"]:
        value = solve_frame(frame_model, positions, scenario(config, name), strengths)
        target = results[name]["reference"]
        assert (value["welds"], value["reference_nodes"]) == (target["welds"], target["reference_nodes"])
        if value["first_yield_member"] != target["first_yield_member"]:
            yield_member_differences.append([name, value["first_yield_member"], target["first_yield_member"]])
        for field in maximum:
            relative = abs(value[field] / target[field] - 1.)
            if relative > maximum[field]:
                maximum[field], witnesses[field] = relative, name
            if relative > limit:
                raise ValueError(f"{name}: {field} actual {value[field]}, target {target[field]}, relative {relative}, limit {limit}")
        observed[name] = {k:value[k] for k in maximum}
    softened = dict(material, young_pa=material["young_pa"]/2, shear_pa=material["shear_pa"]/2)
    softer_frame = build_frame(sections, materials={key:softened for key in sections})
    ratios = {name:solve_frame(softer_frame, positions, scenario(config, name), strengths)["compliance_m_n"]
              / observed[name]["compliance_m_n"] for name in ("flex", "torsion")}
    np.testing.assert_allclose(list(ratios.values()), [2., 2.], atol=1e-10, rtol=0)
    report = dict(frames=1, members=len(sections), cases=len(results), material=material["name"],
                  relative_limit=limit, max_relative_error=maximum, worst_case=witnesses,
                  flex=observed["flex"], torsion=observed["torsion"], yield_member_differences=yield_member_differences,
                  half_modulus_compliance_ratios=ratios, sealed_sha256=ARCHIVE_SHA)
    (output/"result.json").write_text(json.dumps(report,indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
