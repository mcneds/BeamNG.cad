"""Verify that published structural lessons still contain actual solver output."""
import importlib.util
import json
from pathlib import Path
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("docs_structural_exporter", ROOT / "tools/generate-docs-structural.py")
EXPORTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORTER)


class StructuralDocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.published = json.loads((ROOT / "website/src/data/structural-examples.json").read_text(encoding="utf-8"))
        cls.regenerated = EXPORTER.export()

    def compare_tree(self, actual, expected, path=""):
        if isinstance(expected, dict):
            self.assertEqual(actual.keys(), expected.keys(), path)
            for key, value in expected.items():
                # The published runtime is historical provenance; numerical
                # compatibility is checked when another supported runtime runs.
                if key == "runtime":
                    continue
                if key == "relative_error" and path.startswith("/shell/"):
                    # The primary compliance is compared across runtimes below.
                    # Subtracting nearly equal normalized values magnifies
                    # relative round-off in this derived diagnostic.
                    for label, result in (("actual", actual), ("expected", expected)):
                        self.assertEqual(result[key], abs(result["compliance_m_n"] / result["beam_limit_m_n"] - 1),
                                         f"{path}/{key} ({label})")
                else:
                    self.compare_tree(actual[key], value, f"{path}/{key}")
        elif isinstance(expected, list):
            self.assertEqual(len(actual), len(expected), path)
            for index, value in enumerate(expected):
                self.compare_tree(actual[index], value, f"{path}/{index}")
        elif isinstance(expected, float):
            # Rigid eigenvalues and residuals fluctuate near machine zero.
            numerical_zero = any(key in path for key in ("frequencies_hz", "residual", "force_error"))
            np.testing.assert_allclose(actual, expected, rtol=2e-8, atol=1e-6 if numerical_zero else 1e-11, err_msg=path)
        else:
            self.assertEqual(actual, expected, path)

    def test_published_data_reproduces_production_solutions_and_hashes(self):
        self.compare_tree(self.regenerated, self.published)

    def test_shell_comparison_accepts_primary_roundoff_but_rejects_drift(self):
        for index, expected in enumerate(self.published["shell"]):
            path = f"/shell/{index}"
            with self.subTest(path=path):
                # The failed hosted run had 1.49e-9 relative compliance variation,
                # within its unchanged 2e-8 relative comparison tolerance.
                compatible = dict(expected, compliance_m_n=expected["compliance_m_n"] * (1 + 1.5e-9))
                compatible["relative_error"] = abs(compatible["compliance_m_n"] / compatible["beam_limit_m_n"] - 1)
                self.compare_tree(compatible, expected, path)

                drifted = dict(expected, compliance_m_n=expected["compliance_m_n"] * (1 + 1e-6))
                drifted["relative_error"] = abs(drifted["compliance_m_n"] / drifted["beam_limit_m_n"] - 1)
                with self.assertRaises(AssertionError):
                    self.compare_tree(drifted, expected, path)

                inconsistent = dict(expected, relative_error=expected["relative_error"] + 1e-6)
                with self.assertRaises(AssertionError):
                    self.compare_tree(inconsistent, expected, path)
                with self.assertRaises(AssertionError):
                    self.compare_tree(expected, inconsistent, path)

    def test_condensation_preserves_work_and_reconstructs_an_unloaded_interior(self):
        patch = self.published["membrane"]
        reduction = patch["condensation"]
        matrix = np.array(patch["stiffness_n_m"])
        displacement = np.array(patch["displacement_m"]).ravel()
        forces = matrix @ displacement
        np.testing.assert_allclose(forces[-2:], 0, atol=1e-8)
        np.testing.assert_allclose(np.array(reduction["matrix_n_m"]) @ displacement[:8], forces[:8], atol=1e-8)
        recovered = -np.linalg.solve(matrix[8:, 8:], matrix[8:, :8] @ displacement[:8])
        np.testing.assert_allclose(recovered, [5e-5, 0], atol=1e-16)
        np.testing.assert_allclose(reduction["energy_j"], patch["analytical_energy_j"], rtol=1e-12)
        self.assertGreater(reduction["clamped_center_energy_j"], 2*reduction["energy_j"])
        nodal = forces.reshape(-1, 2)
        np.testing.assert_allclose(nodal.sum(axis=0), 0, atol=1e-8)
        xy = np.array(patch["points_m"])
        self.assertAlmostEqual(float(np.sum(xy[:, 0]*nodal[:, 1]-xy[:, 1]*nodal[:, 0])), 0, places=8)

    def test_shell_refinement_uses_equivalent_loads_and_the_independent_beam_limit(self):
        coarse, fine = self.published["shell"]
        for result in (coarse, fine):
            np.testing.assert_allclose(np.sum(result["loads_n"], axis=0), [0, 0, 1], atol=1e-15)
            expected = 1/(3*205e9*.2*.002**3/12)
            np.testing.assert_allclose(result["beam_limit_m_n"], expected, rtol=1e-12)
            self.assertEqual(result["poisson"], 0)
        self.assertLess(fine["relative_error"], coarse["relative_error"]/5)
        self.assertLess(fine["relative_error"], .002)

    def test_graph_static_work_and_modal_scaling_have_independent_comparators(self):
        graph = self.published["graph"]
        expected = (.8**2+1/3)/(3*10000*.8**2)
        np.testing.assert_allclose(graph["compliance_m_n"], expected, rtol=1e-12)
        np.testing.assert_allclose(np.sum(graph["reaction_n"], axis=0), [0, 0, 1], atol=1e-12)
        np.testing.assert_allclose(graph["energy_j"], expected/2, rtol=1e-12)
        cases = self.published["modal"]["cases"]
        baseline = np.sqrt(120*(1/2+1/3))/(2*np.pi)
        np.testing.assert_allclose([case["frequencies_hz"][-1] for case in cases],
                                   [baseline, 2*baseline, baseline/2], rtol=1e-12)
        self.assertEqual(sum(frequency < 1e-6 for frequency in graph["frequencies_hz"]), 6)


if __name__ == "__main__":
    unittest.main()
