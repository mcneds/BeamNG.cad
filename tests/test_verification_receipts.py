import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
import verification_receipts as module


class VerificationReceiptTests(unittest.TestCase):
    def save_scored_attempts(self, result, manifest):
        from frame_harness.build import write_json
        from frame_harness.vehicle_protocols import SCENARIO_LIMITS
        for row in result['runs']:
            folder = Path(row['directory'])
            folder.mkdir()
            trace = folder / 'vehicle.csv'
            trace.write_bytes(b't\n0\n')
            checks = {'completed_fixture': True, **{key: True for key in SCENARIO_LIMITS.get(row['scenario'], {})}}
            row.update(telemetry_sha256=module.digest(trace), checks=checks,
                       qualification_status='scenario_verified')
            write_json(folder/'result.json', row)
            write_json(folder/'build_manifest.json', json.loads(manifest.read_bytes()))
            write_json(folder/'completion.json', dict(status='completed', job_id=folder.name, session_id='session'))

    def test_late_windows_diagnostic_does_not_strand_the_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            evidence = root / "archive-spawn.json"
            evidence.write_bytes(b"evidence")
            remove = module.shutil.rmtree
            attempts = []
            def simulate_late_write(profile):
                attempts.append(profile)
                if len(attempts) == 1:
                    (profile / "beamng-dxDiag.txt").write_text("pending")
                    error = OSError("directory not empty")
                    error.winerror = 145
                    raise error
                remove(profile)
            issues = []
            with patch.object(module.shutil, "rmtree", side_effect=simulate_late_write):
                with module.spawn_profile(root, issues) as profile:
                    self.assertTrue(profile.is_dir())
            self.assertEqual(attempts, [profile, profile])
            self.assertFalse(profile.exists())
            self.assertEqual(issues, [])
            self.assertEqual(evidence.read_bytes(), b"evidence")

    def test_spawn_binds_revision_device_ratio_and_instance(self):
        variant = dict(revision="A", deviceId="rear", effectiveRatio=-7)
        job = dict(id="job", expected_api_variant=variant)
        receipt = dict(job_id="job", session_id="session", vehicleId=2, api_observed=dict(variant, vehicleId=2))
        self.assertTrue(module.spawn_identity_matches(receipt, job, "session"))
        unit = dict(variant, effectiveRatio=1, runtimeDevice="rear_diff")
        request = dict(job, expected_api_variant=unit)
        observation = dict(unit, vehicleId=1)
        completion = dict(receipt, vehicleId=1, api_observed=observation)
        self.assertTrue(module.spawn_identity_matches(completion, request, "session"))
        for field, wrong in (("runtimeDevice", "front_diff"), ("effectiveRatio", True), ("vehicleId", True)):
            self.assertFalse(module.spawn_identity_matches(
                dict(completion, api_observed=dict(observation, **{field: wrong})), request, "session"))
        for key, value in (("revision", "B"), ("deviceId", "front"), ("effectiveRatio", 7), ("vehicleId", 3)):
            with self.subTest(key=key):
                self.assertFalse(module.spawn_identity_matches(
                    dict(receipt, api_observed=dict(receipt["api_observed"], **{key:value})), job, "session"))
        for key, value in (("session_id", "other"), ("job_id", "old"), ("vehicleId", None)):
            self.assertFalse(module.spawn_identity_matches(dict(receipt, **{key:value}), job, "session"))
        self.assertFalse(module.spawn_identity_matches(dict(receipt, api_observed=None), job, "session"))
        self.assertTrue(module.spawn_identity_matches(dict(receipt, api_observed=None), {"id":"job"}, "session"))

    def test_spawn_rejects_stale_pins_before_reserving_a_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "manifest.json"
            manifest.write_bytes(b"{}")
            record = dict(zip_sha256="a"*64, component_manifest_sha256=module.digest(manifest))
            with patch.object(module, "completed_build", return_value=(record, root/"mod.zip")):
                for zip_hash, manifest_hash, reason in [
                    ("b"*64, module.digest(manifest), "wrong_archive"),
                    ("a"*64, "b"*64, "wrong_manifest")
                ]:
                    with self.assertRaisesRegex(ValueError, reason):
                        module.check_archive_spawn(manifest, root/"game", archive_sha256=zip_hash,
                                                   manifest_sha256=manifest_hash, store=root/"evidence")
            self.assertFalse((root/"evidence").exists())

    def test_attachment_check_rejects_a_changed_fastener_before_staging(self):
        import attachment_check
        import components
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            saved = root / "project.json"
            original = {"Components": [], "Connections": [{"Id": "panel-bolt", "Template": "fixed"}]}
            manifest = dict(capabilities=["mounts"], mounts=[], project_fingerprint=components.fingerprint(original))
            with patch.object(attachment_check, "pinned_package", return_value=(
                    {}, root / "archive.zip", json.dumps(manifest).encode(), "manifest")):
                saved.write_text(json.dumps(original))
                previous = module.digest(saved)
                original["Connections"][0]["Template"] = "breakable"
                saved.write_text(json.dumps(original))
                for pin, reason in [(previous, "wrong_project"), (module.digest(saved), "stale_project")]:
                    with self.assertRaisesRegex(ValueError, reason):
                        attachment_check.check(root / "manifest.json", saved, "a"*64, "b"*64, pin,
                                               root / "game", root / "evidence")
            self.assertFalse((root / "evidence").exists())

    def test_attachment_score_requires_identified_measurements(self):
        from attachment_check import score_attempt
        result = dict(recording_status="completed", checks=dict(compiled_nodes=True, settled=True, capture_final=False))
        self.assertEqual(score_attempt(result), "passed")
        for malformed in ("false", 1, None):
            self.assertEqual(score_attempt(dict(result, checks={"settled": malformed})), "unscored")
        result["checks"]["settled"] = False
        self.assertEqual(score_attempt(result), "failed")
        result["checks"]["compiled_nodes"] = False
        self.assertEqual(score_attempt(result), "unscored")
        self.assertEqual(score_attempt(dict(recording_status="failed", checks={})), "unscored")

    def test_only_full_attachment_protocol_updates_the_relocatable_index(self):
        import attachment_check
        import zipfile
        manifest = {"model": "fixture", "mounts": [], "project_fingerprint": "kept"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "frozen.zip"
            with zipfile.ZipFile(archive, "w"):
                pass
            store = root / "evidence"
            def incomplete(staged, game, profile, repeats, save_report, *, evidence_root, scenario):
                record = dict(results=[], verifier_sha256={}, verifier_unchanged=True, recording_status="incomplete",
                              status="failed", scope="mounting", qualification_status="not_qualified")
                (evidence_root / "component-verification.json").write_text(json.dumps(record))
                return record
            with patch.object(attachment_check, "pinned_inputs", return_value=(
                    {"component_files":[]}, archive, json.dumps(manifest).encode())), \
                 patch("frame_harness.component_tests.verify", side_effect=incomplete):
                args = (None, None, "a"*64, "b"*64, "c"*64, root/"game", store)
                result, path = attachment_check.check(*args)
                self.assertEqual(result["numericalAcceptance"], "unscored")
                pointer, = store.glob("latest-attachments-*.json")
                original = pointer.read_bytes()
                index = json.loads(original)
                self.assertEqual(path, store / index["path"])
                self.assertEqual(index["sha256"], module.digest(path))
                attachment_check.check(*args, scenario="component_settle", repeats=1)
                self.assertEqual(pointer.read_bytes(), original)
                self.assertEqual(list(store.glob("bncad-*")), [])

    def test_attachment_error_disposes_staging_and_keeps_external_inputs(self):
        import attachment_check
        import zipfile
        manifest = {"model": "fixture", "mounts": [], "project_fingerprint": "kept"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "frozen.zip"
            member = "vehicles/fixture/source.jbeam"
            with zipfile.ZipFile(archive, "w") as package:
                package.writestr(member, b"{}")
            before = module.digest(archive)
            assets = {"component_files": [member]}
            owned = []
            def interrupted(staged, game, profile, *args, **kwargs):
                self.assertEqual((staged.parent / member).read_bytes(), b"{}")
                self.assertTrue(profile.is_dir())
                owned.extend([staged.parent, profile])
                raise OSError("interrupted write")
            with patch.object(attachment_check, "pinned_inputs", return_value=(assets, archive, json.dumps(manifest).encode())), \
                 patch("frame_harness.component_tests.verify", side_effect=interrupted):
                with self.assertRaisesRegex(OSError, "interrupted write"):
                    attachment_check.check(None, None, before, "b"*64, "c"*64, root/"game", root/"evidence")
            self.assertEqual(len(owned), 2)
            self.assertFalse(any(path.exists() for path in owned))
            self.assertEqual(list((root/"evidence").iterdir()), [])
            self.assertEqual(module.digest(archive), before)

    def test_worker_checks_recorded_evidence_before_promoting_build(self):
        import component_worker
        from frame_harness.vehicle import SCENARIOS
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);manifest=root/'manifest.json';manifest.write_text('{"capabilities":["vehicle"]}')
            (root/'tests').mkdir()
            record=dict(status='succeeded',generation_status='succeeded',qualification_status='diagnostic')
            evidence=dict(status='passed',recording_status='completed',verifier_unchanged=True,
                          manifest_sha256=module.digest(manifest),required_runs=3*len(SCENARIOS),completed_runs=3*len(SCENARIOS),
                          runs=[dict(status='passed',recording_status='completed',scenario=name,directory=str(root/'tests'/f'{name}-{i}')) for name in SCENARIOS for i in range(3)])
            self.save_scored_attempts(evidence, manifest)
            args=['worker','verify','--manifest',str(manifest),'--game',str(root/'game'),'--profile',str(root/'profile')]
            with patch.object(sys,'argv',args), patch.object(component_worker,'completed_build',return_value=(record,root/'mod.zip')), \
                 patch.object(module,'completed_build',return_value=(record,root/'mod.zip')), \
                 patch('frame_harness.vehicle.run_acceptance',return_value=evidence):
                (root/'tests/acceptance.json').write_text(json.dumps(evidence))
                component_worker.main()
                saved=json.loads((root/'static_frame_build.json').read_text())
                self.assertEqual(saved['qualification_status'],'template_acceptance_passed')
                self.assertEqual(saved['vehicle_verification_sha256'],module.digest(root/'tests/acceptance.json'))
                before=(root/'static_frame_build.json').read_bytes()
                evidence['manifest_sha256']='changed'
                (root/'tests/acceptance.json').write_text(json.dumps(evidence))
                with self.assertRaisesRegex(ValueError,'different manifest'):component_worker.main()
                self.assertEqual((root/'static_frame_build.json').read_bytes(),before)

    def test_failed_repeat_withdraws_pass_and_pilots_cannot_requalify(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);manifest=root/'manifest.json';manifest.write_text('{}');evidence=root/'check.json'
            record=dict(status='succeeded',generation_status='succeeded',qualification_status='template_acceptance_passed')
            result=dict(status='failed',manifest_sha256=module.digest(manifest),verifier_unchanged=True,
                        runs=[dict(status='failed',recording_status='completed')])
            with patch.object(module,'completed_build',side_effect=lambda p:(copy.deepcopy(record),root/'mod.zip')):
                evidence.write_text(json.dumps(result));record=module.record_vehicle_check(manifest,evidence)
                self.assertEqual(record['qualification_status'],'failed')
                self.assertEqual(record['recording_status'],'completed')
                self.assertEqual(record['generation_status'],'succeeded')
                result['status']='passed';result['runs'][0]['status']='passed';evidence.write_text(json.dumps(result))
                record=module.record_vehicle_check(manifest,evidence)
                self.assertEqual(record['qualification_status'],'failed')
                result.update(required_runs=2,completed_runs=1);evidence.write_text(json.dumps(result))
                with self.assertRaisesRegex(ValueError,'incomplete'):module.record_vehicle_check(manifest,evidence,'acceptance')
                from frame_harness.vehicle import SCENARIOS
                result.update(recording_status='completed',required_runs=3*len(SCENARIOS),completed_runs=3*len(SCENARIOS),
                              runs=[dict(status='passed',recording_status='completed',scenario=name,directory=str(root/f'{name}-{i}')) for name in SCENARIOS for i in range(3)])
                before = (root/'static_frame_build.json').read_bytes()
                evidence.write_text(json.dumps(result))
                with self.assertRaisesRegex(ValueError, 'original passing scored result'):
                    module.record_vehicle_check(manifest, evidence, 'acceptance')
                self.assertEqual((root/'static_frame_build.json').read_bytes(), before)
                self.save_scored_attempts(result, manifest)
                evidence.write_text(json.dumps(result))
                record=module.record_vehicle_check(manifest,evidence,'acceptance')
                self.assertEqual(record['qualification_status'],'template_acceptance_passed')
                from frame_harness.component_tests import compact_success
                first = Path(result['runs'][0]['directory'])
                compact_success(first)
                self.assertFalse((first/'vehicle.csv').exists())
                record = module.record_vehicle_check(manifest, evidence, 'acceptance')
                self.assertEqual(record['qualification_status'], 'template_acceptance_passed')
                before = (root/'static_frame_build.json').read_bytes()
                completion = Path(result['runs'][1]['directory']) / 'completion.json'
                original = completion.read_bytes()
                completion.write_bytes((first/'completion.json').read_bytes())
                with self.assertRaisesRegex(ValueError, 'independent completed runtime attempts'):
                    module.record_vehicle_check(manifest, evidence, 'acceptance')
                self.assertEqual((root/'static_frame_build.json').read_bytes(), before)
                completion.write_bytes(original)
                def interrupted_write(path, data):
                    path.write_bytes(b'partial')
                    raise OSError('interrupted receipt')
                with patch.object(module.c, 'write', side_effect=interrupted_write):
                    with self.assertRaisesRegex(OSError, 'interrupted receipt'):
                        module.record_vehicle_check(manifest, evidence, 'acceptance')
                self.assertEqual((root/'static_frame_build.json').read_bytes(), before)
                self.assertEqual(list(root.glob('static_frame_build.json.*.tmp')), [])
                result['runs'][1]['directory']=result['runs'][0]['directory']
                evidence.write_text(json.dumps(result))
                with self.assertRaisesRegex(ValueError,'independent'):module.record_vehicle_check(manifest,evidence,'acceptance')

    def test_receipt_write_requires_issued_check_and_revalidates_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / 'manifest.json'
            manifest.write_bytes(b'{}')
            evidence = root / 'check.json'
            evidence.write_text(json.dumps(dict(status='failed', manifest_sha256=module.digest(manifest),
                                                verifier_unchanged=True, runs=[])))
            receipt = root / 'static_frame_build.json'
            original = b'{"qualification_status":"not_qualified"}'
            receipt.write_bytes(original)
            with self.assertRaisesRegex(TypeError, 'VerifiedVehicleCheck'):
                module._commit_vehicle_check(json.loads(evidence.read_bytes()))
            with patch.object(module, 'completed_build', return_value=(json.loads(original), root / 'mod.zip')):
                issued = module.VerifiedVehicleCheck(manifest, evidence)
            with self.assertRaises(AttributeError):
                issued.path = root / 'other.json'
            evidence.write_bytes(b'changed after validation')
            with self.assertRaisesRegex(ValueError, 'changed before receipt publication'):
                module._commit_vehicle_check(issued)
            self.assertEqual(receipt.read_bytes(), original)
            self.assertEqual(list(root.glob('static_frame_build.json.*.tmp')), [])

    def test_acceptance_rejects_failed_or_replaced_recording_sources_without_writes(self):
        from frame_harness.vehicle import SCENARIOS
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / 'manifest.json'
            manifest.write_bytes(b'{}')
            receipt = root / 'static_frame_build.json'
            receipt.write_text(json.dumps(dict(status='succeeded', qualification_status='not_qualified')))
            before = receipt.read_bytes()
            result = dict(status='passed', recording_status='completed', verifier_unchanged=True,
                          manifest_sha256=module.digest(manifest), required_runs=3*len(SCENARIOS), completed_runs=3*len(SCENARIOS),
                          runs=[dict(status='passed', recording_status='completed', scenario=name,
                                     directory=str(root/f'{name}-{number}')) for name in SCENARIOS for number in range(3)])
            self.save_scored_attempts(result, manifest)
            evidence = root / 'acceptance.json'
            evidence.write_text(json.dumps(result))
            folder = Path(result['runs'][0]['directory'])
            sources = [evidence, folder/'result.json', folder/'completion.json', folder/'vehicle.csv', folder/'build_manifest.json']
            original = {path: path.read_bytes() for path in sources}
            changes = [
                (folder/'completion.json', dict(status='failed', job_id=folder.name, session_id='session'), 'completed runtime attempts'),
                (folder/'result.json', dict(result['runs'][0], checks={'completed_fixture': False}), 'original passing scored result'),
                (folder/'vehicle.csv', b'replaced trace', 'scored telemetry'),
                (folder/'build_manifest.json', {'different': 'package'}, 'different build manifest'),
                (evidence, dict(result, recording_status='incomplete'), 'incomplete'),
                (evidence, dict(result, verifier_unchanged='true'), 'implementation changed'),
            ]
            with patch.object(module, 'completed_build', return_value=(json.loads(before), root/'mod.zip')):
                for path, replacement, reason in changes:
                    with self.subTest(path=path.name, reason=reason):
                        path.write_bytes(replacement if isinstance(replacement, bytes) else json.dumps(replacement).encode())
                        with self.assertRaisesRegex(ValueError, reason):
                            module.record_vehicle_check(manifest, evidence, 'acceptance')
                        self.assertEqual(receipt.read_bytes(), before)
                        self.assertEqual(list(root.glob('static_frame_build.json.*.tmp')), [])
                        for source, raw in original.items():
                            source.write_bytes(raw)
                truncated = copy.deepcopy(result)
                truncated['runs'][0]['checks'] = {'completed_fixture': True}
                (folder/'result.json').write_text(json.dumps(truncated['runs'][0]))
                evidence.write_text(json.dumps(truncated))
                with self.assertRaisesRegex(ValueError, 'omitted named protocol checks'):
                    module.record_vehicle_check(manifest, evidence, 'acceptance')
                self.assertEqual(receipt.read_bytes(), before)
                result['runs'][0]['checks']['completed_fixture'] = False
                (folder/'result.json').write_text(json.dumps(result['runs'][0]))
                evidence.write_text(json.dumps(result))
                with self.assertRaisesRegex(ValueError, 'original passing scored result'):
                    module.record_vehicle_check(manifest, evidence, 'acceptance')
                self.assertEqual(receipt.read_bytes(), before)

    def test_diagnostic_cannot_promote_or_withdraw_and_stale_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);manifest=root/'manifest.json';manifest.write_text('{}');evidence=root/'check.json'
            result=dict(status='failed',manifest_sha256=module.digest(manifest),verifier_unchanged=True,
                        runs=[dict(status='failed',diagnostic='balance_ballast')])
            evidence.write_text(json.dumps(result))
            for status in ('diagnostic','template_acceptance_passed'):
                with patch.object(module,'completed_build',return_value=(dict(qualification_status=status),root/'mod.zip')):
                    record=module.record_vehicle_check(manifest,evidence)
                    self.assertEqual(record['qualification_status'],status)
                    self.assertEqual(record['latest_diagnostic']['diagnostic'],'balance_ballast')
            manifest.write_text('{"changed":true}')
            with self.assertRaisesRegex(ValueError,'different manifest'):module.record_vehicle_check(manifest,evidence)


if __name__=='__main__':unittest.main()
