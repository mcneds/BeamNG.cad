import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('crash_probe', ROOT / 'tools/probe-crash-instability.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
spec = importlib.util.spec_from_file_location('crash_analysis', ROOT / 'tools/analyze-crash-instability.py')
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


class CrashFixtureTests(unittest.TestCase):
    def test_staging_refuses_source_overlap_before_creating_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            original = b'{"car":{"beams":[[]]}}'
            (source / 'car.jbeam').write_bytes(original)
            before = set(root.rglob('*'))
            for destination, run in ((source / 'profile/vehicle', root / 'run'),
                                     (root / 'staged', source / 'run'),
                                     (root, root / 'run')):
                with self.subTest(destination=destination, run=run), \
                        self.assertRaisesRegex(ValueError, 'outside the source tree'):
                    probe.stage(source, destination, {'model': 'car'}, run, 'baseline')
                self.assertEqual(set(root.rglob('*')), before)
                self.assertEqual((source / 'car.jbeam').read_bytes(), original)

    def test_cli_rejects_source_profile_or_output_overlap_before_intake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            manifest = source / 'build_manifest.json'
            manifest.write_text('{}')
            for profile, output in ((source / 'profile', root / 'run'),
                                    (root / 'profile', source / 'run'),
                                    (root, root / 'run')):
                with self.subTest(profile=profile, output=output), \
                        patch.object(probe.sys, 'argv', ['probe', str(manifest), '--profile', str(profile),
                                                       '--output', str(output)]), \
                        patch.object(probe, 'intake') as intake, \
                        patch.object(probe, 'HarnessProject') as project, \
                        redirect_stderr(io.StringIO()) as stderr, \
                        self.assertRaises(SystemExit) as caught:
                    probe.main()
                self.assertEqual(caught.exception.code, 2)
                self.assertIn('outside the source tree', stderr.getvalue())
                intake.assert_not_called()
                project.assert_not_called()
                self.assertFalse(output.exists())
                self.assertEqual(manifest.read_text(), '{}')

    def test_interruption_stops_owned_process_before_archiving_and_remains_visible(self):
        for interruption, archive_failure in ((KeyboardInterrupt(), False),
                                              (SystemExit(4), False),
                                              (KeyboardInterrupt(), True)):
            with self.subTest(interruption=type(interruption).__name__, archive_failure=archive_failure), \
                    tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                source, output, profile = root / 'source', root / 'run', root / 'profile'
                source.mkdir(); output.mkdir()
                mod = profile / 'mods/unpacked/vehicle_harness/lua'
                (mod / 'vehicle/extensions/vehicleharness').mkdir(parents=True)
                (mod / 'ge/extensions').mkdir(parents=True)
                part = dict(refNodes=[[], ['ref']],
                            nodes=[[], ['ref', 0, 0, 0, dict(nodeWeight=1)]], beams=[[]])
                input_path = source / 'car.jbeam'
                input_path.write_text(json.dumps({'car': part}))
                manifest = dict(main_jbeam='car.jbeam', main_part='car', model='car', config='base',
                                spawn_z=1, nodes={'ref': {'position': [0, 0, 0]}}, chassis_nodes=['ref'])
                options = SimpleNamespace(output=output, candidate='baseline', scenario='control',
                                          duration=10, axis=[1, 0, 0], force=0, speed=1)
                events = []

                def execute(*args, **kwargs):
                    events.append('execute')
                    raise interruption

                def archive(*args, **kwargs):
                    self.assertEqual(events[-1], 'close')
                    events.append('archive')
                    if archive_failure:
                        raise OSError('recording archive unavailable')

                session = SimpleNamespace(root=profile, control=profile / 'control', id='cancel-review',
                                          retire=lambda: events.append('retire'), execute=execute,
                                          close_process=lambda: events.append('close'),
                                          archive_recording=archive,
                                          archive_logs=lambda *args: events.append('logs'))
                hashes = {str(input_path): hashlib.sha256(input_path.read_bytes()).hexdigest()}
                result = dict(qualification_status='not_qualified')
                with patch.object(probe, 'reference', return_value={}), \
                        self.assertRaises(type(interruption)) as caught:
                    probe.run_case(session, options, manifest, source, hashes, [input_path], result, 'ref')
                self.assertIs(caught.exception, interruption)
                self.assertEqual(events[:4], ['retire', 'execute', 'close', 'archive'])
                self.assertEqual(result['interrupted'], type(interruption).__name__)
                if archive_failure:
                    self.assertIsInstance(caught.exception.__cause__, OSError)
                    self.assertEqual(result['cleanup_error'], 'recording archive unavailable')
                else:
                    self.assertEqual(events[-1], 'logs')
                    saved = json.loads((output / 'probe.json').read_bytes())
                    self.assertEqual(saved['interrupted'], type(interruption).__name__)
                    self.assertTrue(saved['sources_unchanged'])

    def test_candidates_preserve_source_and_keep_native_expectations(self):
        part = dict(nodes=[['id', 'posX', 'posY', 'posZ'],
                           ['a', 0, 0, 0, dict(nodeWeight=1, collision=False, staticCollision=True)],
                           ['b', 1, 0, 0, dict(nodeWeight=2, collision=True, staticCollision=True)]],
                    beams=[['id1:', 'id2:'], ['a', 'b', dict(beamSpring=12, beamDamp=2)]],
                    torsionbars=[['id1:', 'id2:', 'id3:', 'id4:'],
                                 ['a', 'b', 'c', 'd', dict(spring=80, damp=4)]],
                    flexbodies=[['mesh'], ['appearance']], props=[['mesh']])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            original = json.dumps({'car': part}).encode()
            (source / 'car.jbeam').write_bytes(original)
            (source / 'appearance.dae').write_text('private CAD mesh')
            (source / 'base.pc').write_text('{}')
            for candidate in ('baseline', 'no-angular', 'angular-quarter', 'no-internal-static'):
                destination, run = root / candidate, root / (candidate + '-run')
                run.mkdir()
                manifest = dict(model='car', torsionbars=copy.deepcopy(part['torsionbars'][1:]))
                expected, changed = probe.stage(source, destination, manifest, run, candidate)
                staged = json.loads((destination / 'car.jbeam').read_text())['car']
                self.assertEqual((source / 'car.jbeam').read_bytes(), original)
                self.assertFalse((destination / 'appearance.dae').exists())
                self.assertNotIn('flexbodies', staged)
                self.assertNotIn('props', staged)
                self.assertEqual(staged['beams'], part['beams'])
                self.assertEqual(expected, probe.beam_table(staged))
                self.assertEqual(manifest['torsionbars'], staged['torsionbars'][1:])
                self.assertIn('/vehicles/car/car.jbeam', changed)
                self.assertEqual(staged['nodes'][2], part['nodes'][2])
                if candidate == 'no-internal-static':
                    self.assertFalse(staged['nodes'][1][-1]['staticCollision'])
                else:
                    self.assertEqual(staged['nodes'], part['nodes'])
                if candidate == 'angular-quarter':
                    self.assertEqual(staged['torsionbars'][1][-1], dict(spring=20, damp=1))
                if candidate == 'no-angular':
                    self.assertEqual(len(staged['torsionbars']), 1)

    def test_instrumentation_preserves_compiled_graph_validation(self):
        source = (ROOT / 'dependencies/cad-calibration/Test Harness/frame_harness/lua/vehicle_recorder.lua').read_text()
        instrumented = probe.instrument(source)
        self.assertIn('Compiled beam/properties differ', instrumented)
        self.assertIn('Compiled angular brace differs', instrumented)
        self.assertIn('Node speed exceeded 1000 m/s', instrumented)
        self.assertEqual(instrumented.count(probe.HOOK), 1)
        with self.assertRaises(ValueError):
            probe.instrument(source.replace('M.start=protected(start)', 'M.start=start'))

    def test_tangent_matches_two_mass_oscillator_and_ignores_broken_beam(self):
        nodes = {'a': dict(cid=0, mass_kg=2, position=[0, 0, 0]),
                 'b': dict(cid=1, mass_kg=3, position=[1, 0, 0]),
                 'c': dict(cid=2, mass_kg=4, position=[2, 0, 0])}
        beam = dict(cid=0, a=0, b=1, beam_type=0, spring=1200000., damp=100.)
        compiled = dict(actual_nodes=nodes, beams=[beam], torsionbars=[])
        expected = (.0005**2 * beam['spring'] + .001 * beam['damp']) * (1/2 + 1/3)
        self.assertAlmostEqual(analysis.tangent(compiled)['step_eigenvalue'], expected)
        # A remote weak surviving beam leaves a nonzero matrix after breakage.
        compiled['beams'].append(dict(cid=1, a=1, b=2, beam_type=0, spring=120., damp=0.))
        snapshot = dict(nodes={str(n['cid']): dict(p=n['position']) for n in nodes.values()},
                        beams=[dict(cid=0, broken=True), dict(cid=1, broken=False)])
        self.assertAlmostEqual(analysis.tangent(compiled, snapshot)['step_eigenvalue'],
                               .0005**2 * 120 * (1/3 + 1/4))

    def test_native_torsion_break_is_independent_of_axial_support_breaks(self):
        positions = [[0, 1, 0], [0, 0, 0], [1, 0, 0], [1, 0, 1]]
        nodes = {name: dict(cid=i, mass_kg=1, position=p)
                 for i, (name, p) in enumerate(zip('abcd', positions))}
        bar = ['a', 'b', 'c', 'd', dict(cid=7, spring=100000., damp=0.)]
        beam = dict(cid=0, a=1, b=2, beam_type=0, spring=100., damp=0.)
        compiled = dict(actual_nodes=nodes, beams=[beam], torsionbars=[bar])
        snapshot = dict(nodes={str(i): dict(p=p) for i, p in enumerate(positions)},
                        beams=[dict(cid=0, broken=False)])
        before = analysis.tangent(compiled, snapshot)['step_eigenvalue']
        snapshot['broken_torsions'] = [7]
        after = analysis.tangent(compiled, snapshot)['step_eigenvalue']
        self.assertGreater(before, after)
        self.assertAlmostEqual(after, 2*.0005**2*beam['spring'])

    def test_structural_mitigation_preserves_physical_coilover_coefficients(self):
        structure = ['a', 'b', dict(beamSpring=100, beamDamp=10, beamStrength=200)]
        coilover = ['b', 'c', dict(beamSpring=20, beamDamp=3, beamType='|BOUNDED')]
        part = dict(beams=[['id1:', 'id2:'], structure, coilover],
                    torsionbars=[['id1:', 'id2:', 'id3:', 'id4:'],
                                 ['a', 'b', 'c', 'd', dict(spring=80, damp=4)]])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, run = root / 'source', root / 'run'
            source.mkdir(); run.mkdir()
            (source / 'car.jbeam').write_text(json.dumps({'car': part}))
            for candidate, spring, damp in [('structural-half', 50, 5), ('structural-damp-quarter', 100, 2.5)]:
                destination = root / candidate
                probe.stage(source, destination, dict(model='car'), run, candidate)
                staged = json.loads((destination / 'car.jbeam').read_text())['car']
                self.assertEqual(staged['beams'][1][-1], dict(beamSpring=spring, beamDamp=damp, beamStrength=200))
                self.assertEqual(staged['beams'][2], coilover)


if __name__ == '__main__':
    unittest.main()
