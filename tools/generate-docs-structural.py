"""Export small public teaching fixtures through the production structural solvers.

Run from any directory with NumPy and SciPy installed:
    python tools/generate-docs-structural.py --output <fresh-output.json>

Review the result before copying it to website/src/data/structural-examples.json.
No CAD files, native applications, recordings or browser-side Python are used.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import itertools
import json
from pathlib import Path
import sys

import numpy as np
import scipy
from scipy.linalg import null_space
from scipy.sparse.linalg import spsolve

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "dependencies/cad-calibration/Test Harness"
sys.path.insert(0, str(HARNESS))

from frame_harness import membrane, shell  # noqa: E402
from frame_harness.calibration import graph_response  # noqa: E402
from frame_harness.models import TestScenario  # noqa: E402
from frame_harness.projection import axial_columns, modal_frequencies  # noqa: E402
from frame_harness.reference import build_frame, solve_frame, transfer  # noqa: E402


IMPLEMENTATION_REVISION = "cdf91006fcb0b88dfefb47f661b938b0e258bf9f"
SOURCES = [
    "dependencies/cad-calibration/Test Harness/frame_harness/reference.py",
    "dependencies/cad-calibration/Test Harness/frame_harness/membrane.py",
    "dependencies/cad-calibration/Test Harness/frame_harness/shell.py",
    "dependencies/cad-calibration/Test Harness/frame_harness/projection.py",
    "dependencies/cad-calibration/Test Harness/frame_harness/calibration.py",
    "dependencies/cad-calibration/Test Harness/frame_harness/models.py",
    "tests/test_welded_panels.py",
    "dependencies/cad-calibration/Test Harness/tests/test_projection.py",
    "tools/generate-docs-structural.py",
]


def sheet_patch():
    """The five-node shear patch in tests/test_welded_panels.py."""
    points = np.array([[0., 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [.5, .5, 0]])
    faces = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]])
    young, poisson, thickness, gamma = 205e9, .29, .002, .0001
    matrix = membrane.stiffness(points[:, :2], faces, young, poisson, thickness).toarray()
    displacement = np.column_stack((gamma*points[:, 1], np.zeros(len(points)))).ravel()
    expected_energy = .5*young/(2*(1+poisson))*thickness*gamma**2
    energy = float(displacement @ matrix @ displacement/2)
    np.testing.assert_allclose(energy, expected_energy, rtol=1e-12)

    # All four outer vertices are retained. The centre has no applied load.
    boundary, interior = np.arange(8), np.arange(8, 10)
    kbb = matrix[np.ix_(boundary, boundary)]
    kbi = matrix[np.ix_(boundary, interior)]
    kii = matrix[np.ix_(interior, interior)]
    schur = kbb-kbi @ np.linalg.solve(kii, kbi.T)
    reconstructed = -np.linalg.solve(kii, kbi.T @ displacement[boundary])
    reduced_energy = float(displacement[boundary] @ schur @ displacement[boundary]/2)
    full_force = matrix @ displacement
    reduced_force = schur @ displacement[boundary]
    np.testing.assert_allclose(reconstructed, displacement[interior], atol=1e-18)
    np.testing.assert_allclose(reduced_force, full_force[boundary], atol=1e-10)
    np.testing.assert_allclose(full_force[interior], 0, atol=1e-10)
    np.testing.assert_allclose(reduced_energy, energy, rtol=1e-12)
    return dict(
        points_m=points.tolist(), faces=faces.tolist(), young_pa=young, poisson=poisson,
        thickness_m=thickness, shear_strain=gamma, displacement_m=displacement.reshape(-1, 2).tolist(),
        strain=[0., 0., gamma], shear_stress_pa=young/(2*(1+poisson))*gamma,
        stiffness_n_m=matrix.tolist(), reaction_n=full_force.reshape(-1, 2).tolist(),
        energy_j=energy, analytical_energy_j=expected_energy,
        condensation=dict(
            retained_dofs=boundary.tolist(), internal_dofs=interior.tolist(),
            matrix_n_m=schur.tolist(), reconstructed_center_m=reconstructed.tolist(),
            boundary_reaction_n=reduced_force.reshape(-1, 2).tolist(), energy_j=reduced_energy,
            clamped_center_energy_j=float(displacement[boundary] @ kbb @ displacement[boundary]/2),
            boundary_force_error_n=float(np.max(abs(reduced_force-full_force[boundary]))),
            interior_residual_n=float(np.max(abs(full_force[interior]))),
        ),
    )


def frame_patch(sheet):
    """Production tube-plus-membrane reference from the same existing fixture."""
    points = np.array(sheet["points_m"])
    spans = [[0, 1, "a"], [1, 2, "b"], [2, 3, "c"], [3, 0, "d"]]
    sections = {name: dict(a=points[a], b=points[b], area_m2=1e-4, Iy_m4=1e-8,
                          Iz_m4=1e-8, J_m4=2e-8, radius_m=.012) for a, b, name in spans}
    plain = build_frame(sections)
    braced = copy.deepcopy(plain)
    panel = dict(name="Teaching patch", body="sheet", xyz=points, uv=points[:, :2],
                 faces=sheet["faces"], axes=np.eye(3)[:2], thickness_m=sheet["thickness_m"], spans=spans)
    membrane.add_panels(braced, [panel], {"sheet": dict(young_pa=sheet["young_pa"], poisson=sheet["poisson"])})
    coordinates = dict(left=points[0], right=points[1], upper_left=points[3], upper_right=points[2],
                       brace=np.array([0., 0., .1]))
    case = TestScenario("shear", 1, 1, ["left", "right", "brace"], ["upper_left", "upper_right"], 1,
                        load_vectors={"upper_left": [.5, 0., 0.], "upper_right": [.5, 0., 0.]})
    states = []
    for label, frame in (("Tube perimeter", plain), ("Tube perimeter + membrane", braced)):
        result = solve_frame(frame, coordinates, case, 300e6)
        constraints = np.vstack([transfer(coordinates[n], frame["positions"]) for n in case.fixed_nodes])
        basis = null_space(constraints)
        load = sum(transfer(coordinates[n], frame["positions"]).T @ value
                   for n, value in case.resolved_load_vectors().items())
        displacement = basis @ np.linalg.solve(basis.T @ frame["matrix"] @ basis, basis.T @ load)
        np.testing.assert_allclose(load @ displacement, result["compliance_m_n"], rtol=1e-9)
        states.append(dict(label=label, compliance_m_n=result["compliance_m_n"],
                           displacements_m=displacement.reshape(-1, 6)[:, :3].tolist(),
                           rotations_rad=displacement.reshape(-1, 6)[:, 3:].tolist()))
    assert 0 < states[1]["compliance_m_n"] < states[0]["compliance_m_n"]*.5
    return dict(points_m=plain["positions"].tolist(),
                elements=[[e["a"], e["b"]] for e in plain["elements"]],
                supports_m=[coordinates[n].tolist() for n in case.fixed_nodes],
                loads=[dict(point_m=coordinates[n].tolist(), force_n=v) for n, v in case.resolved_load_vectors().items()],
                area_m2=1e-4, second_moment_m4=1e-8, torsion_constant_m4=2e-8,
                states=states)


def shell_strip(length_steps, width_steps):
    """Exactly the Poisson-zero thin strip in the production regression."""
    young, thickness, width = 205e9, .002, .2
    points = np.array([[x, y, 0.] for x in np.linspace(0, 1, length_steps+1)
                       for y in np.linspace(0, width, width_steps+1)])
    faces = []
    for i in range(length_steps):
        for j in range(width_steps):
            a = i*(width_steps+1)+j
            b, c = a+1, a+width_steps+1
            faces.extend(([a, c, b], [b, c, c+1]))
    matrix = shell.stiffness(points, faces, young, 0, thickness)
    free = np.arange(6*(width_steps+1), matrix.shape[0])
    load = np.zeros(matrix.shape[0])
    tip = np.arange(len(points)-width_steps-1, len(points))*6+2
    load[tip] = 1/width_steps
    load[tip[[0, -1]]] *= .5
    displacement = np.zeros(matrix.shape[0])
    displacement[free] = spsolve(matrix[free, :][:, free], load[free])
    actual = float(load @ displacement)
    expected = 1/(3*young*width*thickness**3/12)
    residual = float(np.max(abs(matrix[free, :] @ displacement-load[free])))
    assert residual < 1e-6
    return dict(length_steps=length_steps, width_steps=width_steps,
                points_m=points.tolist(), faces=faces, thickness_m=thickness,
                young_pa=young, poisson=0., loads_n=load.reshape(-1, 6)[:, :3].tolist(),
                displacement_m=displacement.reshape(-1, 6)[:, :3].tolist(),
                rotations_rad=displacement.reshape(-1, 6)[:, 3:].tolist(),
                compliance_m_n=actual, beam_limit_m_n=expected,
                relative_error=abs(actual/expected-1), equilibrium_residual_n=residual)


def tetrahedron():
    """A declared synthetic graph; no CAD geometry or fitted material claim."""
    points = np.array([[-.5, -np.sqrt(3)/6, 0.], [.5, -np.sqrt(3)/6, 0.],
                       [0., np.sqrt(3)/3, 0.], [0., 0., .8]])
    edges = list(itertools.combinations(range(4), 2))
    columns, lengths, _ = axial_columns(points, edges)
    springs = np.full(len(edges), 10000.)
    masses = np.array([2., 2., 2., 2.])
    names = ["a", "b", "c", "tip"]
    case = TestScenario("vertical", 1, 1, names[:3], ["tip"], 1,
                        load_vectors={"tip": [0., 0., -1.]})
    compliance, forces = graph_response(columns, springs, names, case)
    matrix = (columns*springs) @ columns.T
    displacement = np.zeros(12)
    displacement[9:] = np.linalg.solve(matrix[9:, 9:], [0., 0., -1.])
    reaction = matrix @ displacement-np.array([0.]*11+[-1.])
    expected = lengths[-1]**2/(3*springs[-1]*.8**2)
    np.testing.assert_allclose(compliance, expected, rtol=1e-12)
    np.testing.assert_allclose(forces, springs*(columns.T @ displacement), rtol=1e-12, atol=1e-12)
    frequencies = modal_frequencies(columns, masses, springs)
    weighted = columns/np.repeat(np.sqrt(masses), 3)[:, None]
    eigenvalues, eigenvectors = np.linalg.eigh((weighted*springs) @ weighted.T)
    highest_shape = eigenvectors[:, -1]/np.repeat(np.sqrt(masses), 3)
    highest_shape /= np.max(np.linalg.norm(highest_shape.reshape(-1, 3), axis=1))
    return dict(points_m=points.tolist(), edges=edges, lengths_m=lengths.tolist(),
                springs_n_m=springs.tolist(), masses_kg=masses.tolist(),
                free_matrix_n_m=matrix[9:, 9:].tolist(),
                displacement_m=displacement.reshape(-1, 3).tolist(),
                reaction_n=reaction.reshape(-1, 3).tolist(), signed_connection_force_n=forces.tolist(),
                compliance_m_n=compliance, analytical_compliance_m_n=expected,
                energy_j=compliance/2, frequencies_hz=frequencies.tolist(),
                highest_mode_shape=highest_shape.reshape(-1, 3).tolist(),
                eigen_residual=float(np.linalg.norm(((weighted*springs) @ weighted.T) @ eigenvectors[:, -1]
                                                    -eigenvalues[-1]*eigenvectors[:, -1])))


def two_masses():
    columns, _, _ = axial_columns([[0, 0, 0], [1, 0, 0]], [[0, 1]])
    cases = []
    for stiffness_scale, mass_scale in ((1., 1.), (4., 1.), (1., 4.)):
        masses = np.array([2., 3.])*mass_scale
        stiffness = 120*stiffness_scale
        actual = modal_frequencies(columns, masses, [stiffness])
        expected = np.sqrt(stiffness*np.sum(1/masses))/(2*np.pi)
        np.testing.assert_allclose(actual[-1], expected, rtol=1e-12)
        cases.append(dict(stiffness_scale=stiffness_scale, mass_scale=mass_scale,
                          masses_kg=masses.tolist(), spring_n_m=stiffness,
                          frequencies_hz=actual.tolist(), analytical_hz=expected))
    return dict(points_m=[[0., 0., 0.], [1., 0., 0.]], shape_x=[1., -2/3], cases=cases)


def export():
    sheet = sheet_patch()
    strips = [shell_strip(4, 2), shell_strip(16, 3)]
    assert strips[1]["relative_error"] < min(.002, strips[0]["relative_error"]/5)
    return dict(schema_version=1,
                label="Synthetic teaching fixtures evaluated with the production offline solvers",
                implementation_revision=IMPLEMENTATION_REVISION,
                runtime=dict(numpy=np.__version__, scipy=scipy.__version__),
                sources=[dict(path=path, sha256=hashlib.sha256((ROOT/path).read_bytes()).hexdigest()) for path in SOURCES],
                membrane=sheet, cad_reference=frame_patch(sheet), shell=strips,
                graph=tetrahedron(), modal=two_masses())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New output file; existing evidence is never overwritten")
    args = parser.parse_args()
    result = export()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(f"Exported production-derived teaching fixtures to {args.output}")
    print(f"CST shear energy: {result['membrane']['energy_j']:.9g} J")
    print(f"Shell coarse/fine error: {result['shell'][0]['relative_error']:.3%} / {result['shell'][1]['relative_error']:.3%}")
    print(f"Graph compliance: {result['graph']['compliance_m_n']*1e6:.9g} um/N")


if __name__ == "__main__":
    main()
