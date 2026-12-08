"""Offline ownership checks for calibration reports, without CAD or a game runtime."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'dependencies/cad-calibration/Test Harness'))
from frame_harness.generation import VerifiedCalibrationReport, load_calibration_report


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CalibrationReportBindingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='calibration-report-binding-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fixture_number = 0

    def pair(self, *, direct=True, accepted=True, study_location='parent'):
        self.fixture_number += 1
        root = self.root / str(self.fixture_number)
        folder = root / 'study' / 'steel'
        report_data = {
            'offline_accepted': accepted,
            'mass': {'target_mass_kg': 12.5},
            'responses': {
                'flex': {'reference': {'compliance_m_n': .0015}},
                'torsion': {'reference': {'compliance_m_n': .0025}},
            },
        }
        report_path = folder / 'report.json'
        write_json(report_path, report_data)
        spec = {
            'version': 1,
            'condition_case': 'steel',
            'source_hashes': {'input': 'hash'},
            'reference_config': {},
            'offline_accepted': accepted,
        }
        if direct:
            spec['report_sha256'] = digest(report_path)
        artifact_path = folder / 'calibration.json'
        write_json(artifact_path, spec)
        study_path = (folder if study_location == 'sibling' else folder.parent) / 'calibration-study.json'
        pair = SimpleNamespace(artifact_path=artifact_path, report_path=report_path,
                               study_path=study_path, spec=spec, report_data=report_data)
        if not direct:
            self.write_study(pair)
        return pair

    def state(self, pair, *, pin=True):
        candidate = copy.deepcopy(pair.report_data)
        if pin:
            candidate['artifact_sha256'] = digest(pair.artifact_path)
        return {
            'identity': {'source': copy.deepcopy(pair.spec['source_hashes'])},
            'config': copy.deepcopy(pair.spec['reference_config']),
            'candidates': {'steel': candidate},
        }

    def write_study(self, pair):
        write_json(pair.study_path, self.state(pair))

    def assert_refused_without_writes(self, pair, report=None):
        files = [pair.artifact_path, pair.report_path]
        if pair.study_path.is_file():
            files.append(pair.study_path)
        if report is not None and report not in files:
            files.append(report)
        before = {path: path.read_bytes() for path in files}
        with self.assertRaises(ValueError):
            load_calibration_report(pair.artifact_path, report)
        self.assertEqual(before, {path: path.read_bytes() for path in files})

    def test_direct_report_is_bound_to_the_selected_bytes(self):
        pair = self.pair()
        for selected_report in (None, pair.report_path):
            with self.subTest(explicit_report=selected_report is not None):
                verified = load_calibration_report(pair.artifact_path, selected_report)
                self.assertIsInstance(verified, VerifiedCalibrationReport)
                self.assertEqual(verified.spec, pair.spec)
                self.assertEqual(verified.report, pair.report_data)
                self.assertEqual(verified.artifact_bytes, pair.artifact_path.read_bytes())
                self.assertEqual(verified.report_bytes, pair.report_path.read_bytes())
                self.assertEqual(verified.artifact_sha256, digest(pair.artifact_path))
                self.assertEqual(verified.report_sha256, digest(pair.report_path))
                verified.recheck()

    def test_other_passing_report_cannot_supply_mass_and_stiffness(self):
        pair = self.pair()
        foreign = copy.deepcopy(pair.report_data)
        foreign['mass']['target_mass_kg'] = 18.0
        foreign['responses']['flex']['reference']['compliance_m_n'] = .004
        report = self.root / 'foreign-passing-report.json'
        write_json(report, foreign)
        self.assert_refused_without_writes(pair, report)

    def test_rejected_diagnostic_report_remains_readable(self):
        for direct in (True, False):
            with self.subTest(direct=direct):
                pair = self.pair(direct=direct, accepted=False)
                verified = load_calibration_report(pair.artifact_path)
                self.assertIs(verified.spec['offline_accepted'], False)
                self.assertIs(verified.report['offline_accepted'], False)
                verified.check_state(self.state(pair), 'steel')

    def test_artifact_and_report_must_agree_on_offline_acceptance(self):
        for artifact_accepted, report_accepted in ((True, False), (False, True)):
            with self.subTest(artifact=artifact_accepted, report=report_accepted):
                pair = self.pair(accepted=artifact_accepted)
                pair.report_data['offline_accepted'] = report_accepted
                write_json(pair.report_path, pair.report_data)
                pair.spec['report_sha256'] = digest(pair.report_path)
                write_json(pair.artifact_path, pair.spec)
                self.assert_refused_without_writes(pair)

    def test_nonobject_json_is_refused_at_the_reader_boundary(self):
        for target in ('artifact', 'report'):
            for value in (None, [], 'not a record'):
                with self.subTest(target=target, value=value):
                    pair = self.pair()
                    if target == 'artifact':
                        write_json(pair.artifact_path, value)
                    else:
                        write_json(pair.report_path, value)
                        pair.spec['report_sha256'] = digest(pair.report_path)
                        write_json(pair.artifact_path, pair.spec)
                    self.assert_refused_without_writes(pair)

    def test_invalid_direct_digest_cannot_fall_back_to_a_valid_legacy_study(self):
        for invalid in (None, '', '0' * 64, {}, ['hash']):
            with self.subTest(digest=invalid):
                pair = self.pair(direct=False)
                pair.spec['report_sha256'] = invalid
                write_json(pair.artifact_path, pair.spec)
                self.write_study(pair)
                self.assert_refused_without_writes(pair)

    def test_legacy_parent_and_sibling_studies_accept_equivalent_report_json(self):
        for location in ('parent', 'sibling'):
            with self.subTest(study_location=location):
                pair = self.pair(direct=False, study_location=location)
                reordered = dict(reversed(list(pair.report_data.items())))
                pair.report_path.write_text(json.dumps(reordered, separators=(',', ':')), encoding='utf-8')
                verified = load_calibration_report(pair.artifact_path)
                self.assertEqual(verified.report, pair.report_data)
                self.assertEqual(verified.report_sha256, digest(pair.report_path))
                verified.check_state(self.state(pair), 'steel')
                verified.recheck()

    def test_legacy_report_requires_the_original_case_and_artifact_pin(self):
        for missing in ('case', 'pin', 'study', 'matching_case', 'matching_pin'):
            with self.subTest(missing=missing):
                pair = self.pair(direct=False)
                if missing == 'case':
                    pair.spec.pop('condition_case')
                    write_json(pair.artifact_path, pair.spec)
                    self.write_study(pair)
                elif missing == 'study':
                    pair.study_path.unlink()
                else:
                    state = self.state(pair)
                    if missing == 'pin':
                        state['candidates']['steel'].pop('artifact_sha256')
                    elif missing == 'matching_case':
                        state['candidates']['other'] = state['candidates'].pop('steel')
                    else:
                        state['candidates']['steel']['artifact_sha256'] = '0' * 64
                    write_json(pair.study_path, state)
                self.assert_refused_without_writes(pair)

    def test_legacy_candidate_excludes_only_its_artifact_pin_from_comparison(self):
        for change in ('mass', 'extra_field'):
            with self.subTest(change=change):
                pair = self.pair(direct=False)
                state = self.state(pair)
                candidate = state['candidates']['steel']
                if change == 'mass':
                    candidate['mass']['target_mass_kg'] = 18.0
                else:
                    candidate['unreviewed_field'] = 'must not be discarded'
                write_json(pair.study_path, state)
                self.assert_refused_without_writes(pair)

    def test_verified_values_cannot_be_constructed_or_changed_by_the_caller(self):
        pair = self.pair()
        with self.assertRaises(TypeError):
            VerifiedCalibrationReport()
        with self.assertRaises(TypeError):
            VerifiedCalibrationReport(artifact_bytes=pair.artifact_path.read_bytes(),
                                      report_bytes=pair.report_path.read_bytes())
        verified = load_calibration_report(pair.artifact_path)
        for field in ('artifact_sha256', 'report_sha256', 'artifact_bytes', 'report_bytes', 'spec', 'report'):
            with self.subTest(field=field), self.assertRaises((AttributeError, TypeError)):
                setattr(verified, field, None)
        spec = verified.spec
        spec['source_hashes']['input'] = 'another source'
        spec['reference_config']['new_setting'] = 1
        report = verified.report
        report['mass']['target_mass_kg'] = 0
        report['responses']['flex']['reference']['compliance_m_n'] = 99
        self.assertEqual(verified.spec, pair.spec)
        self.assertEqual(verified.report, pair.report_data)
        verified.check_state(self.state(pair), 'steel')

    def test_recheck_refuses_changed_artifact_or_report_bytes(self):
        for target in ('artifact', 'report'):
            with self.subTest(target=target):
                pair = self.pair()
                verified = load_calibration_report(pair.artifact_path)
                path = pair.artifact_path if target == 'artifact' else pair.report_path
                path.write_bytes(path.read_bytes() + b' ')
                before = path.read_bytes()
                with self.assertRaises(ValueError):
                    verified.recheck()
                self.assertEqual(path.read_bytes(), before)

    def test_legacy_recheck_refuses_a_lost_or_changed_study_binding(self):
        for change in ('missing_study', 'different_pin', 'different_report'):
            with self.subTest(change=change):
                pair = self.pair(direct=False)
                verified = load_calibration_report(pair.artifact_path)
                if change == 'missing_study':
                    pair.study_path.unlink()
                else:
                    state = self.state(pair)
                    if change == 'different_pin':
                        state['candidates']['steel']['artifact_sha256'] = '0' * 64
                    else:
                        state['candidates']['steel']['mass']['target_mass_kg'] = 18.0
                    write_json(pair.study_path, state)
                with self.assertRaises(ValueError):
                    verified.recheck()

    def test_legacy_recheck_preserves_binding_across_unrelated_study_progress(self):
        pair = self.pair(direct=False)
        verified = load_calibration_report(pair.artifact_path)
        state = self.state(pair)
        state.update(status='testing', runs=[{'key': 'instrument', 'status': 'completed'}])
        write_json(pair.study_path, state)
        verified.recheck()

    def test_matching_state_is_accepted_with_or_without_optional_candidate_pin(self):
        pair = self.pair()
        verified = load_calibration_report(pair.artifact_path)
        for pin in (True, False):
            with self.subTest(pin=pin):
                state = self.state(pair, pin=pin)
                before = copy.deepcopy(state)
                verified.check_state(state, 'steel')
                self.assertEqual(state, before)

    def test_reference_shapes_are_checked_only_for_the_selected_consumers(self):
        pair = self.pair()
        verified = load_calibration_report(pair.artifact_path)
        verified.check_reference(['flex', 'torsion'])
        with self.assertRaisesRegex(ValueError, 'reference measurements'):
            verified.check_reference(['flex'], require_yield=True)
        for name in ('flex', 'torsion'):
            pair.report_data['responses'][name]['reference']['first_yield_force_n'] = 8
        def reissue(report):
            write_json(pair.report_path, report)
            pair.spec['report_sha256'] = digest(pair.report_path)
            write_json(pair.artifact_path, pair.spec)
            return load_calibration_report(pair.artifact_path)
        reissue(pair.report_data).check_reference(['flex', 'torsion'], require_yield=True)
        for path in (('mass', 'target_mass_kg'), ('responses', 'flex', 'reference', 'compliance_m_n'),
                     ('responses', 'torsion', 'reference', 'first_yield_force_n')):
            for invalid in (None, False, 0, -1, 'not-scored', float('nan'), float('inf')):
                with self.subTest(path=path, invalid=invalid):
                    report = copy.deepcopy(pair.report_data); target = report
                    for name in path[:-1]: target = target[name]
                    target[path[-1]] = invalid
                    verified = reissue(report)
                    before = {p: p.read_bytes() for p in (pair.artifact_path, pair.report_path)}
                    with self.assertRaisesRegex(ValueError, 'positive finite'):
                        verified.check_reference(['flex', 'torsion'], require_yield=True)
                    self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_state_must_belong_to_the_case_sources_configuration_and_report(self):
        pair = self.pair()
        verified = load_calibration_report(pair.artifact_path)
        for change in ('case', 'config', 'source', 'candidate', 'candidate_pin', 'extra_candidate_field'):
            with self.subTest(change=change):
                state = self.state(pair)
                case = 'steel'
                if change == 'case':
                    case = 'other'
                    state['candidates'][case] = state['candidates'].pop('steel')
                elif change == 'config':
                    state['config']['changed_setting'] = 1
                elif change == 'source':
                    state['identity']['source']['input'] = 'foreign source'
                elif change == 'candidate':
                    state['candidates']['steel']['responses']['flex']['reference']['compliance_m_n'] = .004
                elif change == 'candidate_pin':
                    state['candidates']['steel']['artifact_sha256'] = '0' * 64
                else:
                    state['candidates']['steel']['unreviewed_field'] = 'must not be discarded'
                before = copy.deepcopy(state)
                with self.assertRaises(ValueError):
                    verified.check_state(state, case)
                self.assertEqual(state, before)


if __name__ == '__main__':
    unittest.main()
