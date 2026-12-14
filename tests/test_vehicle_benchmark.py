"""Original synthetic benchmark checks; no native CAD or simulator launch."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/benchmarks"))
import vehicle_benchmark as benchmark

FIXTURE = ROOT/"tests/fixtures/benchmarks/analytic-roadster-v1"
PIPELINE = Path(os.environ.get("BEAMNG_CAD_BENCHMARK_PIPELINE_ROOT",ROOT)).resolve()


class AnalyticMomentTests(unittest.TestCase):
    def test_wheel_setup_keeps_original_geometry_and_support_policy(self):
        from prepare_balanced_roadster import prepare
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "setup"
            prepare(output, wheel_setup=True)
            original, revised = output / "original", output / "capture"
            expected = benchmark.read(original / "definition.json")
            expected["parameters"].update(tire_pressure_psi=24., front_alignment_toe_in_deg=.25)
            self.assertEqual(expected, benchmark.read(revised / "definition.json"))
            self.assertEqual(benchmark.read(output / "study.json"), benchmark.read(original / "recipe.json"))
            for name in ("frame", "geometry"):
                def inventory(root):
                    return {f.relative_to(root): benchmark.digest(f) for f in (root / name).rglob("*") if f.is_file()}
                self.assertEqual(inventory(original), inventory(revised))

    def test_study_publishes_new_inputs_and_keeps_the_frame(self):
        from prepare_balanced_roadster import prepare
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "design"
            original_cwd = Path.cwd()
            result = prepare(output)
            self.assertEqual(Path.cwd(), original_cwd)
            capture = output / "capture"
            self.assertEqual(result["snapshot"], benchmark.digest(capture / "capture.json"))
            original = benchmark.read(output / "original/definition.json")
            study = benchmark.read(capture / "definition.json")
            self.assertEqual(study["fixed_mounts"], original["fixed_mounts"])
            self.assertEqual(study["parameters"], original["parameters"] | dict(
                minimum_loaded_node_kg=1.5, minimum_wheel_support_node_kg=2.))
            self.assertEqual(benchmark.digest(output / "original/frame/receipt.json"),
                             benchmark.digest(capture / "frame/receipt.json"))
            with self.assertRaises(FileExistsError):
                prepare(output)

    def test_balanced_study_keeps_original_capture_mounts_and_mass(self):
        from prepare_balanced_roadster import balanced_recipe
        with zipfile.ZipFile(FIXTURE / "capture.zip") as archive:
            mounts = json.loads(archive.read("definition.json"))["fixed_mounts"]["engine"]
        original = benchmark.read(FIXTURE / "recipe.json")
        before = benchmark.analytic_expectations(original)["assembly"]
        revised = balanced_recipe(original, mounts)
        self.assertEqual(original, benchmark.read(FIXTURE / "recipe.json"))
        self.assertNotEqual(benchmark.verify_recipe(revised), benchmark.verify_recipe(original))
        after = benchmark.analytic_expectations(revised)["assembly"]
        self.assertGreater(before["center_m"][0], .006)
        np.testing.assert_allclose(after["center_m"], [0, *before["center_m"][1:]], atol=1e-12, rtol=0)
        self.assertAlmostEqual(before["mass_kg"], after["mass_kg"], places=11)
        self.assertEqual([a["id"] for a, b in zip(original["components"], revised["components"])
                          if a != b], ["engine"])
        with self.assertRaisesRegex(ValueError, "mounts"):
            balanced_recipe(original, [[1., 0., 0.], *mounts[1:]])

    def test_native_contract_volume_area_perimeter_and_unit_mass(self):
        # Independent simple dimensions give closed-form contract entries
        # [3:6] = [volume, boundary area, unit-density mass] for solids;
        # for a sheet those entries are [area, perimeter, unit-area mass].
        cases = [
            (dict(kind="box",center=[0.,0.,0.],size=[2.,3.,4.]),[24.,52.,24.]),
            (dict(kind="tube",a=[0.,0.,0.],b=[0.,0.,3.],radius=2.,wall=1.),[9*math.pi,24*math.pi,9*math.pi]),
            (dict(kind="cylinder",a=[0.,0.,0.],b=[0.,0.,3.],radius=2.),[12*math.pi,20*math.pi,12*math.pi]),
            (dict(kind="sheet",center=[0.,0.,0.],size=[2.,3.,0.]),[6.,10.,6.]),
        ]
        for shape,expected in cases:
            with self.subTest(kind=shape["kind"]):
                record = benchmark.geometry_record("measure",0,shape,dict(thickness=.01))
                np.testing.assert_allclose(record["NativeUnitDensityProperties"][3:6],expected,rtol=1e-14)

    def test_box_matches_independent_rectangular_prism_solution(self):
        shape = dict(kind="box",center=[7.,-4.,2.],size=[2.,3.,4.])
        mass,center,inertia = benchmark.primitive_moments(shape,5.)
        self.assertEqual(mass,120.)
        np.testing.assert_array_equal(center,[7.,-4.,2.])
        np.testing.assert_array_equal(inertia,np.diag([250.,200.,130.]))

    def test_hollow_cylinder_rotation_preserves_principal_moments(self):
        # Radius 2, inner radius 1, length 3, density 2: m=18*pi.
        shape = dict(kind="tube",a=[-1.5,0.,0.],b=[1.5,0.,0.],radius=2.,wall=1.)
        mass,center,inertia = benchmark.primitive_moments(shape,2.)
        self.assertAlmostEqual(mass,18*math.pi)
        np.testing.assert_allclose(center,0.,atol=1e-14)
        np.testing.assert_allclose(inertia,np.diag([45.,36.,36.])*math.pi,rtol=1e-14)
        direction = np.array([1.,2.,3.])/math.sqrt(14.)
        rotated = shape | dict(a=(-1.5*direction).tolist(),b=(1.5*direction).tolist())
        _,_,tensor = benchmark.primitive_moments(rotated,2.)
        np.testing.assert_allclose(np.linalg.eigvalsh(tensor),[36*math.pi,36*math.pi,45*math.pi],rtol=1e-14)

    def test_parallel_axis_theorem_and_translation(self):
        first = benchmark.primitive_moments(dict(kind="box",center=[-2.,0.,0.],size=[1.,1.,1.]),3.)
        second = benchmark.primitive_moments(dict(kind="box",center=[2.,0.,0.],size=[1.,1.,1.]),3.)
        mass,center,tensor = benchmark.combined_moments([first,second])
        self.assertEqual(mass,6.)
        np.testing.assert_array_equal(center,[0.,0.,0.])
        np.testing.assert_allclose(tensor,np.diag([1.,25.,25.]),atol=1e-14)
        shift = np.array([30.,-70.,9.])
        translated = benchmark.combined_moments([(m,p+shift,i) for m,p,i in [first,second]])
        np.testing.assert_allclose(translated[1],shift,atol=1e-14)
        np.testing.assert_allclose(translated[2],tensor,atol=1e-14)

    def test_frozen_recipe_digest_and_analytical_equilibrium(self):
        recipe = benchmark.read(FIXTURE/"recipe.json")
        benchmark.verify_recipe(recipe)
        expected = benchmark.analytic_expectations(recipe)
        benchmark.assert_analytic_matches(expected,benchmark.read(FIXTURE/"analytic-expectations.json"))
        weight = expected["assembly"]["mass_kg"]*expected["static_axle_loads"]["gravity_m_s2"]
        axle = expected["static_axle_loads"]
        self.assertAlmostEqual(axle["front_n"]+axle["rear_n"],weight,places=11)
        self.assertAlmostEqual(axle["rear_n"]*axle["wheelbase_m"],weight*expected["assembly"]["center_m"][1],places=11)
        steer = expected["ideal_steering"]
        actual = 1/math.tan(math.radians(steer["outside_deg"]))-1/math.tan(math.radians(steer["inside_deg"]))
        self.assertAlmostEqual(actual,steer["track_m"]/steer["wheelbase_m"],places=12)

    def test_stale_recipe_identity_is_rejected(self):
        recipe = benchmark.read(FIXTURE/"recipe.json")
        recipe["dimensions"]["track"] += .1
        with self.assertRaisesRegex(ValueError,"Recipe digest"):
            benchmark.verify_recipe(recipe)


class AnalyticComparisonTests(unittest.TestCase):
    def test_roundoff_and_numpy_floats_preserve_json_float_semantics(self):
        expected = benchmark.read(FIXTURE/"analytic-expectations.json")
        actual = copy.deepcopy(expected)
        actual["assembly"]["mass_kg"] = math.nextafter(expected["assembly"]["mass_kg"],math.inf)
        actual["static_axle_loads"]["rear_n"] = np.nextafter(expected["static_axle_loads"]["rear_n"],math.inf)
        # A symmetric frame's nominal zero retains tiny cancellation residuals.
        actual["components"]["frame"]["inertia_kg_m2"][0][2] = 0.
        benchmark.assert_analytic_matches(actual,expected)

    def test_meaningful_small_and_large_analytic_drift_is_rejected(self):
        expected = benchmark.read(FIXTURE/"analytic-expectations.json")
        for group,key in (("assembly","mass_kg"),("elastic_coupon","second_moment_m4")):
            with self.subTest(group=group,key=key):
                actual = copy.deepcopy(expected)
                actual[group][key] *= 1.000001
                with self.assertRaisesRegex(ValueError,key):
                    benchmark.assert_analytic_matches(actual,expected)
        # The smallest native off-diagonal inertia is about 4.8e-9 m^5.
        with self.assertRaises(ValueError):
            benchmark.assert_analytic_matches(4.8e-9*1.000001,4.8e-9)
        with self.assertRaises(ValueError):
            benchmark.assert_analytic_matches(1e-14,0.)

    def test_json_structure_and_nonfloat_identities_remain_exact(self):
        expected = dict(version=1,valid=False,source="recipe.json",values=[1.],optional=None)
        cases = [dict(version=1.),dict(version=True),dict(valid=0),dict(source="other.json"),
                 dict(values=[1]),dict(values=[True]),dict(values=[1.,2.]),dict(values=(1.,)),
                 dict(optional=False),dict(extra="unexpected")]
        for change in cases:
            with self.subTest(change=change),self.assertRaises(ValueError):
                benchmark.assert_analytic_matches(expected|change,expected)
        with self.assertRaises(ValueError):
            benchmark.assert_analytic_matches({key:value for key,value in expected.items() if key != "version"},expected)

    def test_nonfinite_values_are_never_equal(self):
        for value in (math.nan,math.inf,-math.inf):
            for actual,expected in ((value,value),(value,0.),(0.,value)):
                with self.subTest(actual=actual,expected=expected),self.assertRaises(ValueError):
                    benchmark.assert_analytic_matches(actual,expected)


class IntegrationBaselineTests(unittest.TestCase):
    def test_only_the_exact_reviewed_mass_sum_can_bridge_the_two_physics_seals(self):
        import check_vehicle_workflow as workflow
        original = dict(contract=dict(cad_dry_mass_kg=227.3150260168636, nodes=dict(mass_kg=1.)), parts={})
        current = copy.deepcopy(original)
        current['contract']['cad_dry_mass_kg'] = 227.31502601686358
        snapshot = dict(value=current, sha256=workflow.physics_digest(current))
        golden = dict(build=dict(physics_sha256=workflow.physics_digest(original)))
        reference = dict(physics_sha256=snapshot['sha256'], physical_snapshot_difference=dict(
            path='/contract/cad_dry_mass_kg', historical=original['contract']['cad_dry_mass_kg'],
            current=current['contract']['cad_dry_mass_kg']))
        workflow.check_physics_transition(snapshot,golden,reference)
        # Re-sealing an unrelated change still fails the original physics seal,
        # even if someone also updates the new current digest.
        current['contract']['nodes']['mass_kg'] = 2.
        snapshot['sha256'] = reference['physics_sha256'] = workflow.physics_digest(current)
        with self.assertRaisesRegex(AssertionError,'beyond the reviewed mass sum'):
            workflow.check_physics_transition(snapshot,golden,reference)

    def test_a_further_mass_ulp_is_not_accepted(self):
        import check_vehicle_workflow as workflow
        reference = benchmark.read(ROOT/'tools/benchmarks/current-baseline.json')
        value = dict(contract=dict(cad_dry_mass_kg=math.nextafter(
            reference['physical_snapshot_difference']['current'],0.)))
        snapshot = dict(value=value,sha256=workflow.physics_digest(value))
        changed_reference = reference|dict(physics_sha256=snapshot['sha256'])
        with self.assertRaisesRegex(AssertionError,'exact reviewed value'):
            workflow.check_physics_transition(snapshot,{},changed_reference)


class ProducerReferenceTests(unittest.TestCase):
    def setUp(self):
        import check_vehicle_workflow as workflow
        self.workflow = workflow
        self.catalog = benchmark.read(workflow.REFERENCE.with_name("producer-references.json"))
        self.golden = benchmark.read(FIXTURE / "golden.json")
        self.reference = benchmark.read(workflow.REFERENCE)

    def test_exact_fingerprint_required_before_build(self):
        select = self.workflow.select_producer
        for producer in self.catalog["producers"]:
            observed = copy.deepcopy(producer["fingerprint"])
            self.assertEqual(select(self.catalog, observed), producer)
            for field in ("python", "interpreter", "numpy", "scipy", "packages", "platform", "blas"):
                with self.subTest(field=field), self.assertRaisesRegex(AssertionError, "Unknown"):
                    select(self.catalog, observed | {field: None})
            for field in ("library", "architecture", "threads"):
                changed = copy.deepcopy(observed)
                changed["blas"][0][field] = "unknown"
                with self.assertRaisesRegex(AssertionError, "Unknown"):
                    select(self.catalog, changed)
            with self.assertRaisesRegex(AssertionError, "ambiguous"):
                select({"producers": [producer, producer]}, observed)

    def test_windows_build_is_part_of_the_producer(self):
        desktop, server = [p for p in self.catalog["producers"] if p["id"].startswith("windows")]
        changed = copy.deepcopy(desktop["fingerprint"])
        changed["platform"]["windows_build"] = 26100
        self.assertEqual(self.workflow.select_producer(self.catalog, changed), server)
        changed["platform"]["windows_build"] = 0
        with self.assertRaisesRegex(AssertionError, "Unknown"):
            self.workflow.select_producer(self.catalog, changed)

    def test_only_main_jbeam_and_pinned_numerical_fields_vary(self):
        baseline = copy.deepcopy(self.golden)
        seals = set()
        for producer in self.catalog["producers"]:
            expected, ref = self.workflow.exact_reference(self.golden, self.reference, producer)
            files = expected["build"]["files"]
            self.assertEqual(files.keys(), baseline["build"]["files"].keys())
            changed = [p for p in files if files[p] != baseline["build"]["files"][p]]
            self.assertEqual(changed, [] if producer["id"] == "linux-skylakex" else
                             ["vehicles/analytic_roadster_v1/analytic_roadster_v1.jbeam"])
            self.assertEqual(ref["physical_snapshot_difference"], self.reference["physical_snapshot_difference"])
            seals.add((ref["physics_sha256"], expected["build"]["physics_sha256"],
                       expected["build"]["payload_sha256"]))
        self.assertEqual(len(seals), 4)
        self.assertEqual(self.golden, baseline)

    def test_cross_producer_payload_and_seals_are_rejected(self):
        from unittest.mock import patch
        references = [self.workflow.exact_reference(self.golden, self.reference, p)
                      for p in self.catalog["producers"]]
        frame = dict(qualification_status="diagnostic", local_mount_reference_qualified=False)
        for expected, ref in references:
            for other, foreign in references:
                if ref == foreign:
                    continue
                with patch.object(benchmark, "packaged_summary", return_value=other["build"]), \
                     patch.object(benchmark, "read", return_value=dict(frame_calibration=frame)), \
                     self.assertRaisesRegex(AssertionError, "package entry bytes"):
                    self.workflow.check_baseline(Path("."), expected, ref)
                with patch.object(self.workflow, "physics_digest", return_value=foreign["physics_sha256"]), \
                     self.assertRaisesRegex(AssertionError, "physics snapshot"):
                    self.workflow.check_physics_transition(
                        {"value": {}, "sha256": foreign["physics_sha256"]}, expected, ref)


class VersionedFixtureTests(unittest.TestCase):
    def test_followon_preflight_identifies_exact_capture_and_scope(self):
        evidence = benchmark.read(FIXTURE/"preflight.json")
        golden = benchmark.read(FIXTURE/"golden.json")
        self.assertEqual(evidence["pipeline_revision"],"df4468da9958cf20a7beff20e89304fcbf802255")
        self.assertEqual(evidence["result"]["snapshot"],golden["snapshot"])
        self.assertEqual(evidence["result"]["components"],33)
        self.assertEqual(evidence["result"]["geometryInputs"],33)
        self.assertEqual(evidence["result"]["artifacts"],149)
        self.assertTrue(evidence["result"]["frameCompatible"])
        for field in ("generationExecuted","nativeCaptureExecuted","runtimeExecuted"):
            self.assertIs(evidence["result"][field],False)

    def test_capture_inventory_and_synthetic_provenance(self):
        golden = benchmark.read(FIXTURE/"golden.json")
        self.assertEqual(benchmark.digest(FIXTURE/"capture.zip"),golden["capture_archive_sha256"])
        with zipfile.ZipFile(FIXTURE/"capture.zip") as archive:
            raw = archive.read("capture.json")
            manifest = json.loads(raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),golden["snapshot"])
            self.assertEqual(len(manifest["files"]),golden["capture_artifacts"])
            names = {entry["path"] for entry in manifest["files"]}
            self.assertEqual(set(archive.namelist()),names|{"capture.json"})
            for entry in manifest["files"]:
                self.assertEqual(hashlib.sha256(archive.read(entry["path"])).hexdigest(),entry["sha256"],entry["path"])
            provenance = json.loads(archive.read("benchmark-provenance.json"))
            self.assertIs(provenance["native_cad_capture"],False)
            self.assertIs(provenance["simulator_recording"],False)
            self.assertIs(provenance["physical_validation"],False)
            database_hash = hashlib.sha256(archive.read("synthetic-material.json")).hexdigest()
            for name in names:
                if name.startswith("geometry/") and name.endswith("/material-snapshot.json"):
                    for body in json.loads(archive.read(name))["bodies"]:
                        self.assertEqual(body["database_sha256"],database_hash)
                        self.assertEqual(body["entry_sha256"],database_hash)
            for value in ("licenses/GPL-3.0.txt","licenses/LICENSE-EXCEPTION.txt","licenses/ASSET-LICENSE.txt"):
                self.assertIn(value,names)
            for name in names|{"capture.json"}:
                if name.endswith(".json"):
                    raw = archive.read(name).decode("utf-8")
                    for machine_root in ("/workspace/","C:\\\\Users\\\\","H:\\\\beamng"):
                        self.assertNotIn(machine_root,raw,name)

    def test_calibration_passes_real_offline_gates_without_native_recording(self):
        with zipfile.ZipFile(FIXTURE/"capture.zip") as archive:
            report = json.loads(archive.read("frame/calibration/report.json"))
            artifact = json.loads(archive.read("frame/calibration/calibration.json"))
            receipt = json.loads(archive.read("frame/receipt.json"))
            study = json.loads(archive.read("frame/calibration/calibration-study.json"))
        self.assertTrue(report["offline_accepted"])
        self.assertTrue(artifact["geometry_valid"])
        self.assertTrue(artifact["offline_accepted"])
        self.assertEqual(receipt["recording_status"],"not_run")
        self.assertEqual(study["runs"],[])
        self.assertLessEqual(report["highest_linear_mode_hz"],350.0000001)
        for case in ("flex","torsion"):
            value = report["responses"][case]
            self.assertLessEqual(abs(value["compliance_m_n"]/value["reference"]["compliance_m_n"]-1),.1)
        self.assertEqual(len(report["local_mount_reference"]),132)
        self.assertTrue(all(x["numerical_ceiling_met"] and x["yield_floor_met"] for x in report["local_mount_reference"].values()))

    def test_generated_baseline_matches_exact_versioned_payload(self):
        golden = benchmark.read(FIXTURE/"golden.json")
        self.assertEqual(benchmark.digest(FIXTURE/"generated-baseline.zip"),golden["build"]["zip_sha256"])
        with zipfile.ZipFile(FIXTURE/"generated-baseline.zip") as archive:
            payload = {name:hashlib.sha256(archive.read(name)).hexdigest() for name in sorted(archive.namelist())}
        self.assertEqual(payload,golden["build"]["files"])
        self.assertEqual(benchmark.value_digest(payload),golden["build"]["payload_sha256"])
        self.assertEqual(golden["pipeline_revision"],benchmark.PIPELINE_REVISION)
        self.assertEqual(golden["producer"]["pythonHashSeed"],"0")
        self.assertEqual(golden["producer"]["openblasThreads"],"1")
        self.assertTrue(golden["relocation"]["original_stage_absent_observed"])
        self.assertEqual(golden["relocation"]["read_guard_self_probes_rejected"],2)
        self.assertEqual(golden["relocation"]["unexpected_original_reads"],0)
        build = golden["build"]
        self.assertAlmostEqual(build["generated_mass_kg"],build["captured_mass_kg"]+build["numerical_support_mass_kg"],places=9)
        self.assertGreater(build["numerical_support_mass_kg"],0.)


class AnalyticExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        benchmark.use_pipeline(PIPELINE)
        cls.temporary = tempfile.TemporaryDirectory(prefix="analytic-benchmark-")
        cls.source = Path(cls.temporary.name)/"source"
        cls.project = benchmark.export_fixture(FIXTURE/"recipe.json",cls.source,PIPELINE)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_existing_component_reader_preserves_all_analytic_moments(self):
        import components
        expected = benchmark.read(FIXTURE/"analytic-expectations.json")
        read_moments = []
        for component in self.project["Components"]:
            _,moment,_ = components.read_geometry(component)
            goal = expected["components"][component["Id"]]
            np.testing.assert_allclose(moment[0],goal["mass_kg"],rtol=1e-12,atol=1e-12)
            np.testing.assert_allclose(moment[1],goal["center_m"],rtol=0,atol=1e-7 if not moment[0] else 1e-12)
            np.testing.assert_allclose(moment[2],goal["inertia_kg_m2"],rtol=1e-12,atol=1e-12)
            read_moments.append(moment)
        self.assertEqual(len(read_moments),33)
        combined = benchmark.combined_moments(read_moments)
        np.testing.assert_allclose(combined[2],expected["assembly"]["inertia_kg_m2"],rtol=1e-12,atol=1e-12)

    def test_exported_frame_uses_explicit_reviewed_configuration(self):
        geometry = benchmark.read(self.source/"geometry/frame/geometry.json")
        self.assertEqual(geometry["Configuration"],benchmark.CONFIGURATION)
        self.assertEqual(geometry["SourceDocument"],"recipe.json")
        self.assertEqual(self.project["SourceDocument"],"recipe.json")
        self.assertEqual(geometry["CoordinateSystem"],"assembly")
        self.assertEqual(geometry["Assignment"]["Id"],"frame")
        self.assertEqual(geometry["Assignment"]["Configuration"],benchmark.CONFIGURATION)
        self.assertEqual([geometry["Assignment"]["Hull"][key] for key in ("Width","Height","Length")],[3,2,3])
        self.assertEqual(geometry["CaptureKind"],"synthetic_analytic_contract_fixture")


class PortableCaptureTests(unittest.TestCase):
    def setUp(self):
        benchmark.use_pipeline(PIPELINE)
        self.temporary = tempfile.TemporaryDirectory(prefix="portable-benchmark-")
        self.root = Path(self.temporary.name)
        self.manifest = benchmark.unpack_capture(FIXTURE/"capture.zip",self.root/"capture")

    def tearDown(self):
        self.temporary.cleanup()

    def reseal(self,relative):
        manifest = benchmark.read(self.manifest)
        next(e for e in manifest["files"] if e["path"]==relative)["sha256"] = benchmark.digest(self.manifest.parent/relative)
        benchmark.write(self.manifest,manifest)

    def test_full_capture_analytic_and_mesh_audit(self):
        report = benchmark.audit_capture(self.manifest,PIPELINE)
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["components"]),33)
        self.assertLess(max(v["max_tessellation_volume_relative_error"] for v in report["components"].values()),.002)

    def test_resealed_recomputed_float_roundoff_is_accepted(self):
        relative = "analytic-expectations.json"
        path = self.manifest.parent/relative
        expected = benchmark.read(path)
        expected["assembly"]["mass_kg"] = math.nextafter(expected["assembly"]["mass_kg"],math.inf)
        benchmark.write(path,expected)
        self.reseal(relative)

        relative = "definition.json"
        path = self.manifest.parent/relative
        definition = benchmark.read(path)
        point = definition["fixed_mounts"]["engine"][0]
        point[0] = math.nextafter(point[0],math.inf)
        benchmark.write(path,definition)
        self.reseal(relative)

        relative = "geometry/1/geometry.json"
        path = self.manifest.parent/relative
        geometry = benchmark.read(path)
        record = geometry["Meshes"][0]
        record["MassKg"] = math.nextafter(record["MassKg"],math.inf)
        record["NativeUnitDensityProperties"][6] = math.nextafter(record["NativeUnitDensityProperties"][6],math.inf)
        record["NativeCenterAssembly"][0] = math.nextafter(record["NativeCenterAssembly"][0],math.inf)
        record["NativeAxesAssembly"][0][0] = math.nextafter(record["NativeAxesAssembly"][0][0],math.inf)
        benchmark.write(path,geometry)
        self.reseal(relative)
        self.assertTrue(benchmark.audit_capture(self.manifest,PIPELINE)["passed"])

    def test_resealed_analytic_drift_and_schema_type_changes_are_rejected(self):
        relative = "analytic-expectations.json"
        path = self.manifest.parent/relative
        original = benchmark.read(path)
        for field in ("mass","section","version","float_type"):
            with self.subTest(field=field):
                expected = copy.deepcopy(original)
                if field == "mass":
                    expected["assembly"]["mass_kg"] *= 1.000001
                elif field == "section":
                    expected["elastic_coupon"]["second_moment_m4"] *= 1.000001
                elif field == "version":
                    expected["version"] = True
                else:
                    expected["ideal_steering"]["bicycle_steer_deg"] = 20
                benchmark.write(path,expected)
                self.reseal(relative)
                with self.assertRaisesRegex(ValueError,"Analytic expectations"):
                    benchmark.audit_capture(self.manifest,PIPELINE)

    def test_inventory_rejects_modified_mesh(self):
        import capture_manifest
        manifest = benchmark.read(self.manifest)
        entry = next(e for e in manifest["files"] if e["kind"]=="mesh")
        path = self.manifest.parent/entry["path"]
        path.write_bytes(path.read_bytes()+b"changed")
        with self.assertRaisesRegex(capture_manifest.CaptureError,"changed_artifact"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_stale_recipe_is_rejected(self):
        path = self.manifest.parent/"recipe.json"
        recipe = benchmark.read(path)
        recipe["dimensions"]["track"] += .1
        benchmark.write(path,recipe)
        self.reseal("recipe.json")
        with self.assertRaisesRegex(ValueError,"Recipe digest"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_material_change_is_rejected(self):
        relative = "geometry/1/material-snapshot.json"
        path = self.manifest.parent/relative
        material = benchmark.read(path)
        material["bodies"][0]["young_pa"] *= .1
        material["bodies"][0]["shear_pa"] *= .1
        benchmark.write(path,material)
        self.reseal(relative)
        with self.assertRaisesRegex(ValueError,"Material properties or synthetic provenance"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_joint_change_is_rejected(self):
        path = self.manifest.parent/"definition.json"
        definition = benchmark.read(path)
        definition["hardpoints"]["FL"]["tie_outer"][0] += .01
        benchmark.write(path,definition)
        self.reseal("definition.json")
        with self.assertRaisesRegex(ValueError,"Reviewed joints"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_incorrect_native_boundary_measure_is_rejected(self):
        relative = "geometry/1/geometry.json"
        path = self.manifest.parent/relative
        geometry = benchmark.read(path)
        geometry["Meshes"][0]["NativeUnitDensityProperties"][4] *= 1.25
        benchmark.write(path,geometry)
        self.reseal(relative)
        with self.assertRaisesRegex(ValueError,"Analytic native properties"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_small_native_inertia_drift_is_rejected(self):
        relative = "geometry/9/geometry.json"
        path = self.manifest.parent/relative
        geometry = benchmark.read(path)
        inertia = geometry["Meshes"][0]["NativeUnitDensityProperties"]
        self.assertGreater(inertia[6],0.)
        self.assertLess(inertia[6],1e-8)
        inertia[6] *= 1.000001
        benchmark.write(path,geometry)
        self.reseal(relative)
        with self.assertRaisesRegex(ValueError,"Analytic native properties"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_declared_density_roundoff_is_rejected(self):
        relative = "geometry/1/geometry.json"
        path = self.manifest.parent/relative
        geometry = benchmark.read(path)
        record = geometry["Meshes"][0]
        record["DensityKgM3"] = math.nextafter(record["DensityKgM3"],math.inf)
        benchmark.write(path,geometry)
        self.reseal(relative)
        with self.assertRaisesRegex(ValueError,"Analytic native properties.*DensityKgM3"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_geometry_ownership_and_coordinate_changes_are_rejected(self):
        relative = "geometry/1/geometry.json"
        path = self.manifest.parent/relative
        original = benchmark.read(path)
        cases = [dict(SourceDocument="unrelated-recipe.json"),dict(CoordinateSystem="part"),
                 dict(Assignment=original["Assignment"]|dict(Id="frame")),
                 dict(Assignment=original["Assignment"]|dict(Configuration="Other"))]
        for changes in cases:
            with self.subTest(changes=changes):
                benchmark.write(path,original|changes)
                self.reseal(relative)
                with self.assertRaisesRegex(ValueError,"Geometry ownership or coordinates"):
                    benchmark.audit_capture(self.manifest,PIPELINE)
        benchmark.write(path,original)
        self.reseal(relative)

    def test_resealed_project_source_document_change_is_rejected(self):
        path = self.manifest.parent/"project.json"
        project = benchmark.read(path)
        project["SourceDocument"] = "unrelated-recipe.json"
        benchmark.write(path,project)
        self.reseal("project.json")
        with self.assertRaisesRegex(ValueError,"Project source document"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_resealed_material_database_byte_drift_is_rejected(self):
        path = self.manifest.parent/"synthetic-material.json"
        benchmark.write(path,benchmark.read(path))
        self.reseal("synthetic-material.json")
        with self.assertRaisesRegex(ValueError,"database bytes"):
            benchmark.audit_capture(self.manifest,PIPELINE)

    def test_zip_extraction_uses_existing_windows_safe_capture_paths(self):
        for index,name in enumerate(("../outside","/outside","C:/outside","a:stream","a/./b","a/../b","a\\b","CON")):
            with self.subTest(name=name):
                archive_path = self.root/f"bad-{index}.zip"
                with zipfile.ZipFile(archive_path,"w") as archive:
                    archive.writestr("capture.json","{}")
                    # ZipFile.writestr normalizes backslashes on Windows. Set
                    # the on-disk name explicitly so every host tests the same ZIP.
                    member = zipfile.ZipInfo("invalid")
                    member.filename = name
                    archive.writestr(member,"invalid")
                with zipfile.ZipFile(archive_path) as archive:
                    self.assertEqual(archive.infolist()[-1].orig_filename,name)
                output = self.root/f"bad-output-{index}"
                with self.assertRaises(ValueError):
                    benchmark.unpack_capture(archive_path,output)
                self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
