"""Synthetic saved-frame admission/publication checks; no native execution or CAD data."""
import copy
import csv
from dataclasses import asdict
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'beamng.cad/FramePipeline'))
sys.path.insert(0, str(ROOT/'dependencies/cad-calibration/Test Harness'))
import test_cad_calibration as cad_tests
from frame_harness import acceptance
from frame_harness.build import sha256, write_json
from frame_harness.models import ParameterSet, TestScenario
from frame_harness.retention import apply_retention


def admitted_study(job, case='4130-annealed', *, mass=10, historical=False):
    """Use actual retention admission to build a historical compact-score fixture.

    Its measurements and rendered bytes are synthetic boundary-test inputs. They
    are not engineering evidence or a claim that the fixture ran in BeamNG.
    """
    output = job/'study'; folder = output/case
    spec = json.loads((folder/'calibration.json').read_bytes())
    config = dict(ramp_seconds=4, slow_ramp_seconds=8, force_limit_n=16)
    report = dict(offline_accepted=True, mass=dict(target_mass_kg=10), responses={
        name: dict(reference=dict(compliance_m_n=.001, first_yield_force_n=8)) for name in ('flex', 'torsion')})
    write_json(folder/'report.json', report)
    spec.update(condition_case=case, reference_config=config, report_sha256=sha256(folder/'report.json'))
    if historical:
        spec.pop('report_sha256')
    write_json(folder/'calibration.json', spec)
    state = dict(status='completed', identity=dict(source=spec['source_hashes']), config=config,
                 candidates={case: dict(report, artifact_sha256=sha256(folder/'calibration.json'))},
                 instrument_accepted=True, runs=[])
    plan = [(name, TestScenario.named(name), 'instrument-' + name)
            for name in ('spring', 'spring-yield', 'spring-break')]
    for base in ('idle', 'flex', 'torsion'):
        for repeat in (1, 2, 3):
            scenario = TestScenario.named(base); scenario.capture = repeat == 1
            plan.append((case + '-' + base + (f'-{repeat}' if repeat > 1 else ''), scenario, case))
    for base in ('flex', 'torsion'):
        for tag, ramp, capture in (('4', 4, True), ('8', 8, True), ('2', 8, False), ('3', 8, False)):
            scenario = TestScenario.named(base)
            scenario.name = base + '-damage-' + (tag if capture else 'confirm')
            scenario.ramp_s = ramp; scenario.force_n = 16; scenario.hold_s = 2
            scenario.duration = 2 + ramp + 2 + 6; scenario.capture = capture; scenario.expected_damage = True
            plan.append((case + '-' + base + '-damage-' + tag, scenario, case))
    for cut in (.35, .65):
        part = next(iter(json.loads((folder/spec['vehicle_file']).read_bytes()).values()))
        plan.append((f'mesh-cut-{cut}', acceptance.mesh_cut_scenario(config, part, cut), case))
    for index, (key, scenario, candidate) in enumerate(plan):
        run = job/'tests'/(case + '-recording-' + str(index)); attempt = run/'attempt-0'; attempt.mkdir(parents=True)
        params = ParameterSet(name=candidate, calibration=str(folder/'calibration.json') if candidate == case else None)
        names = sorted(set(scenario.fixed_nodes + scenario.load_nodes + ['a', 'b']))
        nodes = {name: dict(position=[0, 0, 0], mass=1, options={}) for name in names}
        beams = [dict(a='a', b='b')]
        manifest = dict(scenario=asdict(scenario), parameters=asdict(params), nodes=nodes, beams=beams,
                        beam_count=1, source_hashes=spec['source_hashes'] if candidate == case else {})
        write_json(run/'experiment.json', dict(scenario=asdict(scenario), parameters=asdict(params)))
        write_json(run/'build_manifest.json', manifest)
        write_json(run/'telemetry_location.json', dict(directory='attempt-0'))
        write_json(run/'job-0.json', dict(id=run.name + '-0', session_id='synthetic-session',
                   scenario=dict(asdict(scenario), load_vectors=scenario.resolved_load_vectors()), nodes=nodes, beams=beams,
                   expected_nodes=len(nodes), expected_beams=1))
        write_json(attempt/'completion.json', dict(status='completed', job_id=run.name + '-0',
                   session_id='synthetic-session', trajectory_samples=2, physics_steps=2, simulated_seconds=scenario.duration))
        write_json(attempt/'metadata.json', dict(fixture='synthetic archived evidence'))
        for filename, rows in (('nodes.csv', 2*len(nodes)), ('beams.csv', 2), ('loads.csv', 2), ('probes.csv', 2*len(scenario.load_nodes))):
            (attempt/filename).write_text('header\n' + 'synthetic\n'*rows, encoding='utf-8')
        metrics = dict(measured_mass_kg=mass, broken_beams=0, max_rest_length_change_m=0,
                       final_shape_rms_m=0, tail_world_speed_rms_m_s=0, held_deflection_m=.1,
                       first_yield_external_force_n=8, first_break_external_force_n=12, final_components=2,
                       spring_relative_error=0, first_natural_beam_break=dict(external_force_n=12),
                       mesh_load_valid=True, render_controller_valid=True)
        if scenario.load_nodes:
            metrics.update(position_velocity_consistent=True, applied_force_consistent=True, hold_settled=True)
        if scenario.fixed_nodes:
            metrics['support_max_motion_m'] = 0.0
        if scenario.capture:
            metrics['capture_complete'] = True
            for view in ('front', 'side', 'oblique'):
                (attempt/('final-' + view + '.png')).write_bytes(('synthetic image ' + key + view).encode())
        record = dict(run_id=run.name, path=str(run), status='completed', scenario=scenario.name,
                      candidate=candidate, failure_reason=None, metrics=metrics)
        write_json(run/'result.json', record); write_json(run/'metrics.json', metrics)
        if candidate == case:
            (run/'calibration.json').write_bytes((folder/'calibration.json').read_bytes())
            (run/'build').mkdir()
            (run/'build/calibrated.jbeam').write_bytes((folder/spec['vehicle_file']).read_bytes())
        state['runs'].append(dict(record, key=key))
    # This historical retention mode discarded CSVs, retaining their digests and
    # the original scored results. Current full qualification retains raw data.
    apply_retention(job, state)
    state['acceptance'] = {case: dict(accepted=True)}
    captures = acceptance.capture_evidence(state)
    write_json(output/'mesh-review.json', dict(cases={case: True}, notes='Synthetic review for contract tests',
               capture_sha256={key: item['sha256'] for key, item in captures.items()}))
    write_json(output/'calibration-study.json', state)
    diagnostic = folder/'diagnostic-mod'; vehicle = diagnostic/'vehicles/mochi'; vehicle.mkdir(parents=True)
    from build_static_frame import PACKAGE_FILES
    for name in PACKAGE_FILES:
        source = folder/spec['vehicle_file'] if name == 'mochi.jbeam' else job/'source'/name
        (vehicle/name).write_bytes(source.read_bytes())
    write_json(diagnostic/'qualification.json', spec)
    return state


def tree_bytes(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob('*') if path.is_file()}


def reseal_compact_fixture(run):
    marker = json.loads((run/'compact-evidence.json').read_bytes())
    marker['retained_sha256'] = {name: sha256(run/name) for name in marker['retained_sha256']}
    write_json(run/'compact-evidence.json', marker)


def retained_raw_spring(job, state):
    """Produce analytical spring samples and score them with the production reducer."""
    import numpy as np
    from frame_harness.build import spring_fixture, node_table, beam_table
    from frame_harness.report import create_report
    record = state['runs'][0]; run = Path(record['path']); attempt = run/'attempt-0'
    (run/'compact-evidence.json').unlink()
    scenario = TestScenario.named('spring'); params = ParameterSet(name='instrument-spring')
    part = spring_fixture(params)['mochi']; nodes = node_table(part); beams = beam_table(part)
    manifest = json.loads((run/'build_manifest.json').read_bytes())
    manifest.update(nodes=nodes, beams=beams, beam_count=len(beams))
    write_json(run/'build_manifest.json', manifest)
    names = list(nodes); positions = np.array([nodes[name]['position'] for name in names], dtype=float)
    node_meta = [dict(cid=i, name=name, initial=positions[i].tolist(), mass=nodes[name]['mass'],
                      fixed=name in scenario.fixed_nodes) for i, name in enumerate(names)]
    beam_meta = [dict(cid=i, id1=names.index(row['a']), id2=names.index(row['b']),
                      initial_length=float(np.linalg.norm(positions[names.index(row['a'])]-positions[names.index(row['b'])])))
                 for i, row in enumerate(beams)]
    write_json(attempt/'metadata.json', dict(nodes=node_meta, beams=beam_meta, physics_dt=.1))
    times = np.arange(81)/10; displacement = .01*np.clip(times-1, 0, 1); displacement[times >= 4] = 0
    speed = np.diff(displacement, prepend=0)/.1
    force = 10*np.clip(times-1, 0, 1); force[times >= 4] = 0
    node_rows = []; beam_rows = []; probes = []
    p = names.index('p')
    for i, t in enumerate(times):
        current = positions.copy(); current[p, 2] -= displacement[i]
        for cid, pos in enumerate(current):
            node_rows.append([t, cid, *pos, 0, 0, -speed[i] if cid == p else 0])
        for beam in beam_meta:
            beam_rows.append([t, beam['cid'], np.linalg.norm(current[beam['id1']]-current[beam['id2']]), beam['initial_length'], 0, 0])
        probes.append([t, p, *current[p], 0, 0, -speed[i], force[i], 0, 0, -force[i]])
    for name, header, rows in (
            ('nodes.csv', ['t', 'cid', 'x', 'y', 'z', 'vx', 'vy', 'vz'], node_rows),
            ('beams.csv', ['t', 'cid', 'length', 'rest_length', 'native_force', 'broken'], beam_rows),
            ('probes.csv', ['t', 'cid', 'x', 'y', 'z', 'vx', 'vy', 'vz', 'force_n', 'fx', 'fy', 'fz'], probes),
            ('loads.csv', ['t', 'force_n'], zip(times, force))):
        with (attempt/name).open('w', newline='') as stream:
            writer = csv.writer(stream); writer.writerow(header); writer.writerows(rows)
    job_record = json.loads((run/'job-0.json').read_bytes())
    job_record.update(nodes=nodes, beams=beams, expected_nodes=len(nodes), expected_beams=len(beams))
    write_json(run/'job-0.json', job_record)
    completion = json.loads((attempt/'completion.json').read_bytes())
    completion.update(trajectory_samples=len(times), physics_steps=len(times), simulated_seconds=8)
    write_json(attempt/'completion.json', completion)
    record['metrics'] = create_report(run, render=False)
    record['metrics'].update(mesh_load_errors=[], mesh_load_valid=True)
    write_json(run/'metrics.json', record['metrics'])
    write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
    write_json(job/'study/calibration-study.json', state)
    return run


class FrameQualificationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = cad_tests.GenerationTests(); self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.job = self.fixture.make_generation(); self.artifact = self.fixture.make_artifact(self.job)
        self.output = self.job/'study'; self.case = '4130-annealed'; self.folder = self.artifact.parent

    def full(self, **options):
        return admitted_study(self.job, self.case, **options)

    def prior(self):
        target = self.folder/'qualified-mod'; target.mkdir()
        (target/'old.txt').write_bytes(b'previous qualified package')
        write_json(target/'qualification.json', dict(accepted=True, previous=True))
        (self.folder/'qualified-mod.zip').write_bytes(b'previous qualified archive')
        return tree_bytes(target), (self.folder/'qualified-mod.zip').read_bytes()

    def assert_prior(self, previous):
        self.assertEqual(tree_bytes(self.folder/'qualified-mod'), previous[0])
        self.assertEqual((self.folder/'qualified-mod.zip').read_bytes(), previous[1])
        self.assertFalse(list(self.output.glob('.qualified-export-*')))

    def test_editable_acceptance_without_runs_cannot_qualify_either_publisher(self):
        state = cad_tests.worker.read(self.output/'calibration-study.json')
        state['acceptance'] = {self.case: dict(accepted=True)}
        write_json(self.output/'calibration-study.json', state)
        previous = self.prior(); original = tree_bytes(self.job)
        with self.assertRaisesRegex(ValueError, 'original completed recordings'):
            acceptance.export_qualified(self.output, state)
        target = self.fixture.root/'forged-package'
        with self.assertRaisesRegex(ValueError, 'original completed recordings'):
            cad_tests.worker.package(self.job, self.case, target)
        self.assertFalse(target.exists()); self.assert_prior(previous)
        self.assertEqual(tree_bytes(self.job), original)

    def test_original_failed_measurement_cannot_escalate_from_an_edited_pass_flag(self):
        state = self.full(mass=11); previous = self.prior(); original = tree_bytes(self.job)
        for publish in (lambda: acceptance.export_qualified(self.output, state),
                        lambda: cad_tests.worker.package(self.job, self.case, self.fixture.root/'failed-package')):
            with self.assertRaisesRegex(ValueError, 'not accepted.*mass'):
                publish()
        self.assert_prior(previous); self.assertEqual(tree_bytes(self.job), original)

    def test_original_compact_evidence_can_qualify_and_exports_only_verified_bytes(self):
        state = self.full(); previous = self.prior()
        evidence = tree_bytes(self.job/'tests')
        claim = acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertIsInstance(claim, acceptance.VerifiedFrameQualification)
        self.assertIs(claim.decision['accepted'], True)
        changed = claim.decision; changed['accepted'] = False
        self.assertIs(claim.decision['accepted'], True)
        with self.assertRaises(TypeError): acceptance.VerifiedFrameQualification()
        acceptance.export_qualified(self.output, state)
        target = self.folder/'qualified-mod'
        self.assertFalse((target/'old.txt').exists())
        with zipfile.ZipFile(self.folder/'qualified-mod.zip') as archive:
            self.assertEqual({name: archive.read(name) for name in archive.namelist() if not name.endswith('/')}, tree_bytes(target))
        package = self.fixture.root/'qualified-package'; cad_tests.worker.package(self.job, self.case, package)
        receipt = cad_tests.worker.read(package/'static_frame_build.json')
        self.assertEqual(receipt['qualification_status'], 'qualified')
        self.assertIn(claim.decision['qualification_scope'], receipt['limitations'])
        self.assertEqual(tree_bytes(self.job/'tests'), evidence)
        self.assertFalse(list(self.output.glob('.qualified-export-*')))

    def test_legacy_report_pairing_still_qualifies_through_the_original_study(self):
        state = self.full(historical=True)
        original = tree_bytes(self.job)
        claim = acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertIs(claim.decision['accepted'], True)
        self.assertEqual(tree_bytes(self.job), original)

    def test_retained_raw_instrument_is_reduced_without_rewriting_original_evidence(self):
        state = self.full(); retained_raw_spring(self.job, state)
        original = tree_bytes(self.job)
        claim = acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertIs(claim.decision['accepted'], True)
        self.assertEqual(tree_bytes(self.job), original)

    def test_replacing_both_score_copies_cannot_override_original_raw_measurements(self):
        state = self.full(); run = retained_raw_spring(self.job, state)
        record = state['runs'][0]; record['metrics']['held_deflection_m'] = .02
        write_json(run/'metrics.json', record['metrics'])
        write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
        original = tree_bytes(self.job)
        with self.assertRaisesRegex(ValueError, 'original recording reduction'):
            acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertEqual(tree_bytes(self.job), original)

    def test_completed_raw_score_with_failed_velocity_cross_check_is_refused(self):
        from frame_harness.report import create_report
        state = self.full(); run = retained_raw_spring(self.job, state)
        for name in ('nodes.csv', 'probes.csv'):
            path = run/'attempt-0'/name
            with path.open(newline='') as stream: rows = list(csv.reader(stream))
            columns = [rows[0].index(name) for name in ('vx', 'vy', 'vz')]
            for row in rows[1:]:
                for column in columns: row[column] = '0'
            with path.open('w', newline='') as stream: csv.writer(stream).writerows(rows)
        record = state['runs'][0]; record['metrics'] = create_report(run, render=False)
        record['metrics'].update(mesh_load_errors=[], mesh_load_valid=True)
        self.assertIs(record['metrics']['position_velocity_consistent'], False)
        self.assertLess(record['metrics']['spring_relative_error'], .01)
        write_json(run/'metrics.json', record['metrics'])
        write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
        before = tree_bytes(self.job)
        with self.assertRaisesRegex(ValueError, 'Position/velocity cross-check failed'):
            acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertEqual(tree_bytes(self.job), before)

    def test_compact_originals_retain_existing_measurement_validity_requirements(self):
        state = self.full(); record = next(row for row in state['runs'] if row['key'] == self.case + '-flex')
        run = Path(record['path']); original_metrics = dict(record['metrics'])
        for field, value in (('position_velocity_consistent', False), ('applied_force_consistent', False),
                             ('support_max_motion_m', 6e-6), ('render_controller_valid', False), ('hold_settled', False)):
            with self.subTest(field=field):
                record['metrics'] = dict(original_metrics, **{field: value})
                write_json(run/'metrics.json', record['metrics'])
                write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
                reseal_compact_fixture(run)
                before = tree_bytes(self.job)
                with self.assertRaisesRegex(ValueError, 'measurement is invalid'):
                    acceptance.load_frame_qualification(self.output, state, self.case)
                self.assertEqual(tree_bytes(self.job), before)

    def test_compact_scores_require_the_fields_and_types_emitted_for_their_scenario(self):
        state = self.full(); record = next(row for row in state['runs'] if row['key'] == self.case + '-flex')
        run = Path(record['path']); original_metrics = dict(record['metrics']); missing = object()
        for field, value in (('position_velocity_consistent', missing), ('applied_force_consistent', missing),
                             ('support_max_motion_m', missing), ('support_max_motion_m', False),
                             ('hold_settled', 'not-scored'), ('position_velocity_consistent', 'not-scored'),
                             ('capture_complete', 'not-scored'), ('mesh_load_valid', 'not-scored')):
            with self.subTest(field=field, value='missing' if value is missing else value):
                record['metrics'] = dict(original_metrics)
                if value is missing: record['metrics'].pop(field, None)
                else: record['metrics'][field] = value
                write_json(run/'metrics.json', record['metrics'])
                write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
                reseal_compact_fixture(run); before = tree_bytes(self.job)
                with self.assertRaisesRegex(ValueError, 'measurement lacks'):
                    acceptance.load_frame_qualification(self.output, state, self.case)
                self.assertEqual(tree_bytes(self.job), before)

    def test_every_consumed_numeric_measurement_refuses_missing_boolean_and_nonfinite_values(self):
        state = self.full(); active = acceptance.latest_runs(state); missing = object()
        fields = [('spring', 'spring_relative_error'), ('spring-yield', 'first_yield_external_force_n'),
                  ('spring-break', 'first_natural_beam_break.external_force_n')]
        fields += [(self.case + '-idle', name) for name in ('measured_mass_kg', 'broken_beams',
                    'max_rest_length_change_m', 'final_shape_rms_m', 'tail_world_speed_rms_m_s')]
        fields += [(self.case + '-flex', name) for name in ('held_deflection_m', 'support_max_motion_m')]
        fields += [(self.case + '-flex-damage-4', name) for name in ('first_yield_external_force_n', 'first_break_external_force_n')]
        fields.append(('mesh-cut-0.35', 'final_components'))
        for key, field in fields:
            record = active[key]; run = Path(record['path']); original = copy.deepcopy(record['metrics'])
            for value in (missing, False, 'not-scored', float('nan'), float('inf')):
                with self.subTest(key=key, field=field, value='missing' if value is missing else value):
                    record['metrics'] = copy.deepcopy(original); container = record['metrics']
                    pieces = field.split('.')
                    for part in pieces[:-1]: container = container[part]
                    if value is missing: container.pop(pieces[-1])
                    else: container[pieces[-1]] = value
                    (run/'metrics.json').write_text(json.dumps(record['metrics']))
                    (run/'result.json').write_text(json.dumps({key: value for key, value in record.items() if key != 'key'}))
                    reseal_compact_fixture(run); before = tree_bytes(run)
                    with self.assertRaises(ValueError):
                        acceptance.load_frame_qualification(self.output, state, self.case)
                    self.assertEqual(tree_bytes(run), before)
            record['metrics'] = original
            write_json(run/'metrics.json', original)
            write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
            reseal_compact_fixture(run)

    def test_missing_damage_observations_remain_failed_scores_instead_of_becoming_passes(self):
        state = self.full(); active = acceptance.latest_runs(state)
        for key, field in (('spring-yield', 'first_yield_external_force_n'),
                           ('spring-break', 'first_natural_beam_break'),
                           (self.case + '-flex-damage-8', 'first_yield_external_force_n'),
                           (self.case + '-flex-damage-8', 'first_break_external_force_n')):
            with self.subTest(key=key, field=field):
                record = active[key]; run = Path(record['path']); original = copy.deepcopy(record['metrics'])
                record['metrics'][field] = None
                write_json(run/'metrics.json', record['metrics'])
                write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
                reseal_compact_fixture(run); before = tree_bytes(run)
                with self.assertRaisesRegex(ValueError, 'not accepted'):
                    acceptance.load_frame_qualification(self.output, state, self.case)
                self.assertEqual(tree_bytes(run), before)
                record['metrics'] = original
                write_json(run/'metrics.json', original)
                write_json(run/'result.json', {key: value for key, value in record.items() if key != 'key'})
                reseal_compact_fixture(run)

    def test_idle_and_cut_keep_their_original_conditional_metric_layout(self):
        state = self.full()
        idle = next(row for row in state['runs'] if row['key'] == self.case + '-idle')
        for name in ('position_velocity_consistent', 'applied_force_consistent', 'hold_settled', 'support_max_motion_m'):
            self.assertNotIn(name, idle['metrics'])
        cut = next(row for row in state['runs'] if row['key'] == 'mesh-cut-0.35')
        self.assertNotIn('support_max_motion_m', cut['metrics'])
        self.assertIs(acceptance.load_frame_qualification(self.output, state, self.case).decision['accepted'], True)

    def test_global_mesh_review_supports_multiple_cases_and_an_unrelated_failed_score(self):
        state = self.full(); other = self.output/'other-steel'; other.mkdir()
        for name in ('calibration.json', 'mochi.jbeam'):
            (other/name).write_bytes((self.folder/name).read_bytes())
        second = admitted_study(self.job, 'other-steel')
        state['candidates'].update(second['candidates']); state['runs'].extend(second['runs'])
        state['acceptance'].update(second['acceptance'])
        captures = acceptance.capture_evidence(state)
        write_json(self.output/'mesh-review.json', dict(cases={self.case: True, 'other-steel': True},
                   notes='Synthetic review of both cases', capture_sha256={key: value['sha256'] for key, value in captures.items()}))
        write_json(self.output/'calibration-study.json', state)
        original_review = (self.output/'mesh-review.json').read_bytes()
        self.assertTrue(all(row['accepted'] for row in acceptance.evaluate_acceptance(state, self.output).values()))
        for case in (self.case, 'other-steel'):
            self.assertIs(acceptance.load_frame_qualification(self.output, state, case).decision['accepted'], True)
        for row in state['runs']:
            if row['candidate'] == 'other-steel':
                row['metrics']['measured_mass_kg'] = 11
                run = Path(row['path']); write_json(run/'metrics.json', row['metrics'])
                write_json(run/'result.json', {key: value for key, value in row.items() if key != 'key'})
                reseal_compact_fixture(run)
        self.assertIs(acceptance.evaluate_acceptance(state, self.output)['other-steel']['accepted'], False)
        self.assertIs(acceptance.load_frame_qualification(self.output, state, self.case).decision['accepted'], True)
        self.assertEqual((self.output/'mesh-review.json').read_bytes(), original_review)

    def test_two_attempts_of_one_cut_design_do_not_satisfy_both_requested_cuts(self):
        state = self.full(); first, second = [row for row in state['runs'] if row['key'].startswith('mesh-cut-')]
        first_scenario = cad_tests.worker.read(Path(first['path'])/'experiment.json')['scenario']
        run = Path(second['path'])
        self.assertNotEqual(first_scenario['cut_edges'], cad_tests.worker.read(run/'experiment.json')['scenario']['cut_edges'])
        for filename in ('experiment.json', 'build_manifest.json', 'job-0.json'):
            value = cad_tests.worker.read(run/filename); value['scenario'] = first_scenario
            write_json(run/filename, value)
        reseal_compact_fixture(run)
        before = tree_bytes(self.job)
        with self.assertRaisesRegex(ValueError, 'scenario differs'):
            acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertEqual(tree_bytes(self.job), before)

    def test_study_score_cannot_replace_the_original_result(self):
        state = self.full(); previous = self.prior()
        state['runs'][3]['metrics']['measured_mass_kg'] = 999
        with self.assertRaisesRegex(ValueError, 'original scored result'):
            acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)

    def test_instrument_flag_is_recomputed_from_the_original_instrument_runs(self):
        state = self.full(); previous = self.prior()
        spring = state['runs'][0]; spring['metrics']['spring_relative_error'] = .02
        run = Path(spring['path'])
        write_json(run/'metrics.json', spring['metrics'])
        write_json(run/'result.json', {key: value for key, value in spring.items() if key != 'key'})
        marker = cad_tests.worker.read(run/'compact-evidence.json')
        for name in ('result.json', 'metrics.json'): marker['retained_sha256'][name] = sha256(run/name)
        write_json(run/'compact-evidence.json', marker)
        with self.assertRaisesRegex(ValueError, 'Instrument validation not passed'):
            acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)

    def test_relabeling_a_good_run_does_not_make_another_requested_scenario(self):
        state = self.full(); previous = self.prior()
        state['runs'][3]['key'] = self.case + '-torsion-3'
        state['runs'] = [row for i, row in enumerate(state['runs']) if i != 11]
        with self.assertRaisesRegex(ValueError, 'scenario differs'):
            acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)

    def test_mid_copy_mutations_refuse_without_replacing_existing_exports(self):
        state = self.full(); previous = self.prior(); original = acceptance.shutil.copytree
        files = [self.artifact, self.artifact.with_name('report.json'), self.folder/'mochi.jbeam',
                 self.folder/'diagnostic-mod/vehicles/mochi/mochi.dae', self.output/'mesh-review.json',
                 Path(next(iter(acceptance.capture_evidence(state).values()))['path'])]
        for path in files:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                def mutate(*args, **kwargs):
                    result = original(*args, **kwargs)
                    if Path(args[1]).name == 'qualified-mod': path.write_bytes(raw + b' ')
                    return result
                try:
                    with patch.object(acceptance.shutil, 'copytree', side_effect=mutate), self.assertRaises(ValueError):
                        acceptance.export_qualified(self.output, state)
                    self.assert_prior(previous)
                    self.assertEqual(path.read_bytes(), raw + b' ')
                finally:
                    path.write_bytes(raw)

    def test_wrong_staged_bytes_cannot_be_archived_as_qualified(self):
        state = self.full(); previous = self.prior(); original = acceptance.shutil.copytree
        def mutate(source, target, *args, **kwargs):
            result = original(source, target, *args, **kwargs)
            if Path(target).name == 'qualified-mod':
                (Path(target)/'vehicles/mochi/mochi.jbeam').write_bytes(b'foreign vehicle')
            return result
        with patch.object(acceptance.shutil, 'copytree', side_effect=mutate), self.assertRaisesRegex(ValueError, 'Staged frame package'):
            acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)

    def test_archive_failure_preserves_previous_directory_and_archive(self):
        state = self.full(); previous = self.prior()
        with patch.object(acceptance.shutil, 'make_archive', side_effect=OSError('archive failed')):
            with self.assertRaisesRegex(OSError, 'archive failed'): acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)

    def test_failed_second_publication_rolls_back_both_previous_outputs(self):
        state = self.full(); previous = self.prior(); replace = Path.replace
        def fail_archive(path, target):
            if Path(target) == self.folder/'qualified-mod.zip' and path.name == 'qualified-mod.zip':
                raise OSError('archive publication failed')
            return replace(path, target)
        with patch.object(Path, 'replace', fail_archive), self.assertRaisesRegex(OSError, 'archive publication failed'):
            acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)

    def test_report_changed_during_final_publication_rolls_back_both_outputs(self):
        state = self.full(); previous = self.prior(); replace = Path.replace
        report = self.artifact.with_name('report.json'); original = report.read_bytes()
        def mutate(path, target):
            result = replace(path, target)
            if Path(target) == self.folder/'qualified-mod.zip' and path.name == 'qualified-mod.zip':
                report.write_bytes(original + b' ')
            return result
        with patch.object(Path, 'replace', mutate), self.assertRaises(ValueError):
            acceptance.export_qualified(self.output, state)
        self.assert_prior(previous)
        self.assertEqual(report.read_bytes(), original + b' ')

    def test_failed_restore_keeps_the_previous_package_backup_for_recovery(self):
        state = self.full(); previous = self.prior(); replace = Path.replace
        def fail(path, target):
            if Path(target) == self.folder/'qualified-mod.zip' and path.name == 'qualified-mod.zip':
                raise OSError('archive publication failed')
            if path.name == 'previous-qualified-mod':
                raise OSError('directory restore denied')
            return replace(path, target)
        with patch.object(Path, 'replace', fail), self.assertRaisesRegex(OSError, 'archive publication failed') as failure:
            acceptance.export_qualified(self.output, state)
        backups = list(self.output.glob('.qualified-export-*/' + self.case + '/previous-qualified-mod'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(tree_bytes(backups[0]), previous[0])
        self.assertEqual((self.folder/'qualified-mod.zip').read_bytes(), previous[1])
        self.assertTrue(any(str(backups[0]) in note for note in failure.exception.__notes__))

    def test_current_raw_recording_cannot_override_a_failed_original_status(self):
        state = self.full(); run = retained_raw_spring(self.job, state)
        state['runs'][0]['status'] = 'failed'
        write_json(run/'result.json', {key: value for key, value in state['runs'][0].items() if key != 'key'})
        before = tree_bytes(self.job)
        with self.assertRaisesRegex(ValueError, 'completed original recordings'):
            acceptance.load_frame_qualification(self.output, state, self.case)
        self.assertEqual(tree_bytes(self.job), before)

    def test_existing_package_output_is_preserved(self):
        self.full(); target = self.fixture.root/'existing-package'; target.mkdir()
        (target/'static_frame_build.json').write_bytes(b'previous receipt')
        before = tree_bytes(target)
        with self.assertRaises(FileExistsError): cad_tests.worker.package(self.job, self.case, target)
        self.assertEqual(tree_bytes(target), before)


if __name__ == '__main__':
    unittest.main()
