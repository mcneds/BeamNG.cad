"""Qualification is evidence-based and separate from successful recording."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import math
import shutil
from pathlib import Path
import tempfile
import zipfile
import numpy as np
from .build import sha256, write_json


def latest_runs(state):
    return {r['key']: r for r in state.get('runs', [])}


def capture_evidence(state):
    """Hash actual rendered images; a replay of node coordinates is not a mesh review."""
    captures = {}
    for key, record in latest_runs(state).items():
        if not ('mesh-cut' in key or '-damage-' in key):
            continue
        run = Path(record['path'])
        location = run/'telemetry_location.json'
        if not location.exists():
            continue
        directory = run/json.loads(location.read_text())['directory']
        for path in sorted(directory.glob('*.png')):
            captures[f'{key}/{path.name}'] = {'path': str(path.resolve()), 'sha256': sha256(path)}
    return captures


def evaluate_acceptance(state, output):
    config = state['config']; active = latest_runs(state)
    captures = capture_evidence(state)
    write_json(output/'mesh-review-evidence.json', captures)
    review_path = output/'mesh-review.json'
    review = json.loads(review_path.read_text()) if review_path.exists() else {}
    expected_hashes = {key: value['sha256'] for key, value in captures.items()}
    review_current = bool(expected_hashes and review.get('capture_sha256') == expected_hashes and review.get('notes'))
    cuts = [active.get(f'mesh-cut-{f}', {}) for f in (.35, .65)]
    cuts_ok = all(r.get('status') == 'completed' and r.get('metrics', {}).get('capture_complete') and
                  r.get('metrics', {}).get('final_components', 0) >= 2 for r in cuts)
    results = {}
    for name, report in state['candidates'].items():
        reasons = []; checks = {}; rates = {}
        if not state.get('instrument_accepted'):
            reasons.append('Instrument validation not passed')
        if not report['offline_accepted']:
            reasons.append('CAD/reference/mass or offline elastic/yield criteria not met')
        if report.get('local_mount_reference_qualified') is False:
            reasons.append('Local mounting stiffness differs from the CAD reference; numerical connection fit does not qualify physical stiffness')
        if report.get('angular_constraints') and not report['angular_constraints'].get('damage_telemetry_qualified'):
            reasons.append('Native torsion-bar damage telemetry is not qualified')
        for base in ('idle', 'flex', 'torsion'):
            records = [active.get(f'{name}-{base}'+(f'-{i}' if i > 1 else ''), {}) for i in (1, 2, 3)]
            complete = all(r.get('status') == 'completed' for r in records)
            complete = complete and len({r.get('path') for r in records}) == 3
            checks[base+'_three_repeats'] = complete
            if not complete:
                reasons.append(base+': three valid independent repeats required')
                continue
            for r in records:
                m = r['metrics']
                if abs(m['measured_mass_kg']/report['mass']['target_mass_kg']-1) > .001:
                    reasons.append('Live mass differs by more than 0.1%')
                if m.get('broken_beams', 0) or m.get('max_rest_length_change_m', 0) > 1e-5:
                    reasons.append(base+': damage in a nondestructive test')
                if base == 'idle':
                    if m['final_shape_rms_m'] > .005 or m['tail_world_speed_rms_m_s'] > .05:
                        reasons.append('Idle shape/motion limits exceeded (5 mm, 0.05 m/s)')
                else:
                    ref = report['responses'][base]['reference']
                    if not ref or not m.get('hold_settled') or abs(m['held_deflection_m']/(100*ref['compliance_m_n'])-1) > .1:
                        reasons.append(base+': settled live compliance differs from reference by more than 10%')
        for base in ('flex', 'torsion'):
            fast = active.get(f'{name}-{base}-damage-{config["ramp_seconds"]:g}', {})
            slow = active.get(f'{name}-{base}-damage-{config["slow_ramp_seconds"]:g}', {})
            repeats = [slow, *[active.get(f'{name}-{base}-damage-{i}', {}) for i in (2, 3)]]
            if any(r.get('status') != 'completed' for r in [fast, *repeats]):
                reasons.append(base+': valid progressive tests at both rates and three slow repeats required')
            if len({r.get('path') for r in repeats}) != 3:
                reasons.append(base+': damage confirmations must be independent recordings')
            ref = report['responses'][base]['reference']
            for r in repeats:
                y = r.get('metrics', {}).get('first_yield_external_force_n')
                if not ref or y is None or abs(y/ref['first_yield_force_n']-1) > .15:
                    reasons.append(base+': measured first yield missing or differs from reference by more than 15%')
            for metric in ('first_yield_external_force_n', 'first_break_external_force_n'):
                a = fast.get('metrics', {}).get(metric); b = slow.get('metrics', {}).get(metric)
                delta = abs(a/b-1) if a is not None and b else None
                rates[base+'_'+metric] = delta
                if delta is None or delta > .05:
                    reasons.append(base+': threshold missing or loading-rate sensitivity exceeds 5%')
                values = [r.get('metrics', {}).get(metric) for r in repeats]
                variation = float(np.ptp(values)/np.mean(values)) if all(v and v > 0 for v in values) else None
                checks[base+'_'+metric+'_repeat_range_relative'] = variation
                if variation is None or variation > .05:
                    reasons.append(base+': damage threshold repeat range missing or exceeds 5%')
        relevant = [r for r in active.values() if r.get('candidate') == name]
        if any(r.get('status') != 'completed' for r in relevant):
            reasons.append('Live test failed or measurement invalid')
        if any(r.get('metrics', {}).get('mesh_load_valid') is False for r in relevant):
            reasons.append('Engine reported missing or invalid flexbody meshes')
        if any(r.get('metrics', {}).get('capture_complete') is False for r in relevant):
            reasons.append('Requested rendered captures incomplete')
        if any(r.get('metrics',{}).get('render_controller_valid') is False or
               r.get('metrics',{}).get('mesh_association_audit',{}).get('visible_groups_spanning_separated_components',0)>0
               for r in relevant):
            reasons.append('Visible render binding spans separated components or its controller evidence is invalid')
        if not cuts_ok:
            reasons.append('Both controlled cuts need valid separation telemetry and rendered captures')
        if not review_current:
            reasons.append('Rendered mesh review missing or stale')
        elif review.get('cases', {}).get(name) is not True:
            reasons.append('Rendered mesh review failed')
        results[name] = {'accepted': not reasons, 'reasons': sorted(set(reasons)), 'checks': checks,
                         'rate_relative_changes': rates, 'mesh_review_current': review_current,
                         'mesh_review_notes': review.get('notes') if review_current else None,
                         'qualification_scope': ('Stated equivalent-model tests using captured SolidWorks assignments; physical material condition and ductile rupture remain unvalidated' if config.get('material_source')=='solidworks' else 'Stated equivalent-model tests; unknown heat treatment and ductile rupture remain unvalidated')}
    return results


def instrument_accepted(records):
    """The instrument gate shared by live calibration and saved qualification."""
    if len(records) != 3 or any(r.get('status') != 'completed' for r in records):
        return False
    spring = records[0]['metrics']; breaking = records[2]['metrics'].get('first_natural_beam_break')
    yield_load = records[1]['metrics'].get('first_yield_external_force_n')
    return (spring.get('spring_relative_error', 1) < .01 and
            yield_load is not None and abs(yield_load/8-1) < .05 and breaking is not None and
            abs(breaking['external_force_n']/12-1) < .05)


def mesh_cut_scenario(config, part, fraction):
    """Use the calibrated graph for the live and archived controlled-cut request."""
    from .build import node_table, beam_table
    from .damage import cut_separating_force
    from .models import TestScenario
    nodes = node_table(part); beams = beam_table(part)
    ys = [value['position'][1] for value in nodes.values()]
    plane = min(ys) + (max(ys)-min(ys))*fraction
    cut = [[edge['a'], edge['b']] for edge in beams
           if (nodes[edge['a']]['position'][1] < plane) != (nodes[edge['b']]['position'][1] < plane)]
    fixture = config.get('cut_fixture', {'load_nodes': ['sp02l', 'sp02r'],
                         'load_vectors': {'sp02l': [0, -.5, 0], 'sp02r': [0, -.5, 0]}})
    force = cut_separating_force(nodes, beams, cut, fixture['load_vectors'], max(ys)-min(ys))
    return TestScenario('mesh-cut', 10, 0, [], fixture['load_nodes'], force, settle_s=3, ramp_s=2, hold_s=2,
                        load_vectors=fixture['load_vectors'], expected_damage=True, cut_edges=cut, cut_at_s=3, capture=True)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _read_pinned(path, pins, *, optional=False):
    raw = path.read_bytes() if path.exists() or not optional else None
    digest = hashlib.sha256(raw).hexdigest() if raw is not None else None
    if path in pins and pins[path] != digest:
        raise ValueError('Frame qualification evidence changed: ' + str(path))
    pins[path] = digest
    return raw


def _json_pinned(path, pins):
    value = json.loads(_read_pinned(path, pins))
    if not isinstance(value, dict):
        raise ValueError('Frame qualification evidence must be a JSON object: ' + str(path))
    return value


def _decision_measurements(test, metrics, manifest):
    """Check the reducer's conditional field shapes, before applying existing gates."""
    flags = {'mesh_load_valid'}
    if test.load_nodes:
        flags.update(('position_velocity_consistent', 'applied_force_consistent', 'hold_settled'))
    if test.capture:
        flags.add('capture_complete')
    if manifest.get('expected_render_regions', 0):
        flags.add('render_controller_valid')
    flags.update(name for name in ('position_velocity_consistent', 'applied_force_consistent',
                                  'capture_complete', 'render_controller_valid') if name in metrics)
    if any(type(metrics.get(name)) is not bool for name in flags):
        raise ValueError('Frame measurement lacks a boolean score required by its recorded scenario')

    def number(record, name, *, nullable=False):
        if name in record and record[name] is None and nullable:
            return
        value = record.get(name)
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Frame measurement lacks a finite numeric ' + name)

    if test.fixed_nodes:
        number(metrics, 'support_max_motion_m')
    if test.name in ('idle', 'flex', 'torsion'):
        for name in ('measured_mass_kg', 'broken_beams', 'max_rest_length_change_m'):
            number(metrics, name)
        if test.name == 'idle':
            for name in ('final_shape_rms_m', 'tail_world_speed_rms_m_s'):
                number(metrics, name)
        else:
            number(metrics, 'held_deflection_m', nullable=True)
    elif test.name == 'spring':
        number(metrics, 'spring_relative_error', nullable=True)
    elif test.name == 'spring-yield':
        number(metrics, 'first_yield_external_force_n', nullable=True)
    elif test.name == 'spring-break':
        if 'first_natural_beam_break' not in metrics:
            raise ValueError('Frame measurement lacks its natural-break observation')
        breaking = metrics['first_natural_beam_break']
        if breaking is not None:
            if not isinstance(breaking, dict):
                raise ValueError('Frame natural-break observation must be an object or null')
            number(breaking, 'external_force_n')
    elif test.name == 'mesh-cut':
        number(metrics, 'final_components')
    elif test.expected_damage:
        for name in ('first_yield_external_force_n', 'first_break_external_force_n'):
            number(metrics, name, nullable=True)
    audit = metrics.get('mesh_association_audit', {})
    visible = 'visible_groups_spanning_separated_components'
    if not isinstance(audit, dict):
        raise ValueError('Frame render association audit must be an object')
    if visible in audit or (test.expected_damage and manifest.get('expected_render_regions', 0)):
        number(audit, visible)


def _check_run_key(record, scenario, config, parts):
    from dataclasses import asdict
    from .generation import scenario as configured_scenario
    key = record['key']; name = record['scenario']
    if key in ('spring', 'spring-yield', 'spring-break'):
        expected = configured_scenario(config, key)
        if record['candidate'] != 'instrument-' + key:
            raise ValueError('Frame instrument belongs to another requested candidate')
    elif key in ('mesh-cut-0.35', 'mesh-cut-0.65'):
        expected = mesh_cut_scenario(config, parts[record['candidate']], float(key.removeprefix('mesh-cut-')))
    else:
        prefix = record['candidate'] + '-'
        if not key.startswith(prefix):
            raise ValueError('Frame run key belongs to another candidate')
        suffix = key[len(prefix):]; expected = None
        for base in ('idle', 'flex', 'torsion'):
            for repeat in (1, 2, 3):
                if suffix == base + (f'-{repeat}' if repeat > 1 else ''):
                    expected = configured_scenario(config, base)
                    expected.capture = repeat == 1
            if base != 'idle':
                for ramp in (config['ramp_seconds'], config['slow_ramp_seconds']):
                    if suffix == f'{base}-damage-{ramp:g}' and name == f'{base}-damage-{ramp:g}':
                        expected = configured_scenario(config, base)
                        expected.name = name; expected.ramp_s = ramp; expected.capture = True
                if suffix in (base + '-damage-2', base + '-damage-3') and name == base + '-damage-confirm':
                    expected = configured_scenario(config, base)
                    expected.name = name; expected.ramp_s = config['slow_ramp_seconds']
                if expected is not None and '-damage-' in suffix:
                    expected.force_n = config['force_limit_n']; expected.hold_s = 2
                    expected.duration = 2 + expected.ramp_s + 2 + 6; expected.expected_damage = True
        if expected is None:
            raise ValueError('Frame run key does not identify a requested full qualification test')
    if _canonical(asdict(expected)) != _canonical(scenario):
        raise ValueError('Frame recording scenario differs from the requested full qualification test')


def _checked_run(record, reports, config, parts, pins, scratch):
    """Admit original results through the recorder's raw/compact evidence contract."""
    from .models import TestScenario
    from .runner import saved_recording_failure, measurement_failure
    run = Path(record['path']).resolve()
    result = _json_pinned(run/'result.json', pins)
    if _canonical({k: v for k, v in record.items() if k != 'key'}) != _canonical(result):
        raise ValueError('Frame study run differs from its original scored result')
    if result.get('status') != 'completed':
        raise ValueError('Frame qualification requires completed original recordings')
    metrics = _json_pinned(run/'metrics.json', pins)
    if _canonical(metrics) != _canonical(result.get('metrics')):
        raise ValueError('Frame score differs from its original measurements')
    failure = saved_recording_failure(run)
    if failure:
        raise ValueError('Frame recording is invalid: ' + failure)
    manifest = _json_pinned(run/'build_manifest.json', pins)
    experiment = _json_pinned(run/'experiment.json', pins)
    scenario = experiment['scenario']; parameters = experiment['parameters']
    if (result.get('scenario') != scenario.get('name') or result.get('candidate') != parameters.get('name') or
            _canonical(manifest.get('scenario')) != _canonical(scenario) or
            _canonical(manifest.get('parameters')) != _canonical(parameters)):
        raise ValueError('Frame recording belongs to another scenario or candidate')
    test = TestScenario(**scenario); test.validate()
    _decision_measurements(test, metrics, manifest)
    invalid = measurement_failure(result['scenario'], metrics)
    if invalid:
        raise ValueError('Frame recording measurement is invalid: ' + invalid[1])
    _check_run_key(record, scenario, config, parts)
    location = _json_pinned(run/'telemetry_location.json', pins)['directory']
    if not isinstance(location, str) or not location.startswith('attempt-') or Path(location).name != location:
        raise ValueError('Frame recording has an invalid archived telemetry location')
    attempt = run/location
    if attempt.resolve().parent != run:
        raise ValueError('Frame recording telemetry escapes its run')
    job = _json_pinned(run/('job-' + location.removeprefix('attempt-') + '.json'), pins)
    completion = _json_pinned(attempt/'completion.json', pins)
    expected = dict(scenario, load_vectors=test.resolved_load_vectors())
    if (completion.get('status') != 'completed' or not job.get('id') or
            completion.get('job_id') != job['id'] or completion.get('session_id') != job.get('session_id') or
            _canonical(job.get('scenario')) != _canonical(expected) or
            _canonical(job.get('nodes')) != _canonical(manifest.get('nodes')) or
            _canonical(job.get('beams')) != _canonical(manifest.get('beams')) or
            job.get('expected_nodes') != len(manifest['nodes']) or
            job.get('expected_beams') != manifest['beam_count']):
        raise ValueError('Frame recording belongs to another requested runtime attempt')
    compact_raw = _read_pinned(run/'compact-evidence.json', pins, optional=True)
    compact = json.loads(compact_raw) if compact_raw is not None else None
    if compact is not None:
        if compact.get('recording_validated') is not True:
            raise ValueError('Compact frame evidence does not record successful validation')
        for name in compact['retained_sha256']:
            _read_pinned(run/name, pins)
    if not scenario['name'].startswith('spring'):
        evidence = reports.get(result['candidate'])
        if evidence is None or _read_pinned(run/'calibration.json', pins) != evidence.artifact_bytes:
            raise ValueError('Frame recording belongs to another calibration')
        if _canonical(manifest.get('source_hashes')) != _canonical(evidence.spec['source_hashes']):
            raise ValueError('Frame recording source differs from the calibrated inputs')
        calibrated = run/'build/calibrated.jbeam'
        raw = _read_pinned(calibrated, pins, optional=True)
        measured = hashlib.sha256(raw).hexdigest() if raw is not None else (
            compact.get('discarded_sha256', {}).get('build/calibrated.jbeam') if compact else None)
        if measured != evidence.spec['vehicle_sha256']:
            raise ValueError('Frame recording used another calibrated vehicle')
    elif parameters.get('spring_scale', 1) != 1 or parameters.get('damping_scale', 1) != 1:
        raise ValueError('Frame instrument used another spring or damping scale')

    # Reducers write their reports, so use only a private snapshot. Original evidence
    # (including historical compact receipts) is never rewritten by admission.
    scratch.mkdir()
    for name in ('experiment.json', 'build_manifest.json', 'telemetry_location.json', 'projection_report.json'):
        raw = _read_pinned(run/name, pins, optional=name == 'projection_report.json')
        if raw is not None:
            (scratch/name).write_bytes(raw)
    (scratch/location).mkdir()
    for path in sorted(attempt.iterdir()):
        if path.is_file():
            (scratch/location/path.name).write_bytes(_read_pinned(path, pins))
    raw_files = ('metadata.json', 'nodes.csv', 'beams.csv', 'loads.csv', 'probes.csv')
    if all((scratch/location/name).is_file() for name in raw_files):
        from .report import create_report, telemetry_cache
        from .damage import damage_report
        with telemetry_cache():
            reduced = create_report(scratch, render=False)
            if test.expected_damage:
                reduced.update(damage_report(scratch, render=False))
        if any(_canonical(value) != _canonical(metrics.get(key)) for key, value in reduced.items()):
            raise ValueError('Frame score differs from the original recording reduction')
        log = scratch/location/'beamng.log'
        errors = [line.strip() for line in log.read_text(encoding='utf-8', errors='replace').splitlines()
                  if any(marker in line for marker in ('FLEXBODY ERROR', 'Failed to get render mesh', 'unable to create flexmesh'))] if log.exists() else []
        if metrics.get('mesh_load_valid') is not (not errors):
            raise ValueError('Frame mesh score differs from its original runtime log')
        if test.capture:
            capture = json.loads((scratch/location/'capture_status.json').read_bytes())
            complete = bool(capture.get('done') and capture.get('success') and
                            all((scratch/location/('final-' + view + '.png')).is_file() for view in ('front', 'side', 'oblique')))
            if metrics.get('capture_complete') is not complete:
                raise ValueError('Frame capture score differs from its rendered evidence')
        if manifest.get('expected_render_regions', 0):
            skin = json.loads((scratch/location/'skin_state.json').read_bytes())
            valid = (skin.get('region_count') == manifest['expected_render_regions'] and
                     all(skin.get('visibility_results', {}).get(name) is True for name in skin.get('removed', [])))
            if metrics.get('render_controller_valid') is not valid:
                raise ValueError('Frame render score differs from its original controller evidence')
    elif compact is None:
        raise ValueError('Frame qualification needs original recordings or a valid compact receipt')
    else:
        required = {'result.json', 'metrics.json', 'experiment.json', 'build_manifest.json',
                    'telemetry_location.json', 'job-' + location.removeprefix('attempt-') + '.json',
                    location + '/completion.json'}
        if not required <= compact.get('retained_sha256', {}).keys():
            raise ValueError('Compact frame evidence lacks original recording provenance')
        for name in raw_files:
            relative = location + '/' + name
            if not ((scratch/relative).is_file() or relative in compact.get('discarded_sha256', {})):
                raise ValueError('Compact frame evidence does not account for its original recordings')
    return dict(result, key=record['key'], path=str(scratch)), (job.get('session_id'), job['id']), run


@dataclass(frozen=True, slots=True, init=False)
class VerifiedFrameQualification:
    """A recomputed full decision, with its original report/recording/review bytes pinned."""
    _state: str
    _decision: str
    _reports: tuple
    _pins: tuple
    _captures: str

    def __init__(self):
        raise TypeError('Use load_frame_qualification to verify a full frame decision')

    @property
    def decision(self):
        return json.loads(self._decision)

    def recheck(self, state):
        if _canonical(state) != self._state:
            raise ValueError('Frame study changed after qualification verification')
        for case, evidence in self._reports:
            evidence.check_state(state, case)
            evidence.recheck()
        for path, digest in self._pins:
            current = sha256(path) if path.exists() else None
            if current != digest:
                raise ValueError('Frame qualification evidence changed: ' + str(path))
        if _canonical(capture_evidence(state)) != self._captures:
            raise ValueError('Rendered frame evidence changed after qualification verification')


def load_frame_qualification(output, state, case):
    """Editable acceptance JSON requests admission; it cannot grant qualification."""
    from .generation import load_study_reports
    output = Path(output).resolve()
    reports = load_study_reports(output, state)
    if case not in reports:
        raise ValueError('Frame qualification case is not a calibrated candidate')
    requested = state.get('acceptance', {}).get(case, {})
    if requested.get('accepted') is not True:
        if requested.get('accepted') not in (None, False):
            raise ValueError('Frame qualification acceptance must be a boolean')
        return None
    state_pin = _canonical(state); pins = {}
    _read_pinned(output/'calibration-study.json', pins, optional=True)
    review = _read_pinned(output/'mesh-review.json', pins, optional=True)
    active = latest_runs(state)
    if not active:
        raise ValueError('Frame qualification requires original completed recordings')
    if not all(name in active for name in ('spring', 'spring-yield', 'spring-break')):
        raise ValueError('Frame qualification requires its three original instrument recordings')
    reports[case].check_reference(('flex', 'torsion'), require_yield=True)
    parts = {}
    for name, evidence in reports.items():
        path = _calibrated_path(evidence)
        raw = _read_pinned(path, pins)
        if hashlib.sha256(raw).hexdigest() != evidence.spec['vehicle_sha256']:
            raise ValueError('Calibrated frame vehicle differs from its selected artifact')
        vehicle = json.loads(raw)
        if not isinstance(vehicle, dict) or len(vehicle) != 1:
            raise ValueError('Calibrated frame must identify one generated part')
        parts[name] = next(iter(vehicle.values()))
    captures = capture_evidence(state)
    review_data = json.loads(review) if review is not None else {}
    if review_data.get('capture_sha256') != {key: value['sha256'] for key, value in captures.items()}:
        raise ValueError('Rendered mesh review missing or stale')
    for capture in captures.values():
        _read_pinned(Path(capture['path']), pins)
    with tempfile.TemporaryDirectory(prefix='frame-qualification-') as temporary:
        scratch = Path(temporary)
        checked = {}; identities = set(); paths = set()
        for key, record in active.items():
            if record.get('candidate') != case and key not in ('spring', 'spring-yield', 'spring-break') and not key.startswith('mesh-cut-'):
                continue
            row, identity, run = _checked_run(record, reports, state['config'], parts, pins, scratch/str(len(checked)))
            if identity in identities or run in paths:
                raise ValueError('Frame qualification requires independent original recording attempts')
            identities.add(identity); paths.add(run); checked[key] = row
        instruments = [checked[name] for name in ('spring', 'spring-yield', 'spring-break')]
        verified_state = dict(state, candidates={case: reports[case].report}, runs=list(checked.values()),
                              instrument_accepted=instrument_accepted(instruments))
        # A study-wide review may include other candidates. Its complete original
        # map was checked above; restrict only this temporary evaluation's map.
        review_data['capture_sha256'] = {key: value['sha256'] for key, value in capture_evidence(verified_state).items()}
        write_json(scratch/'mesh-review.json', review_data)
        decision = evaluate_acceptance(verified_state, scratch)[case]
    if decision['accepted'] is not True:
        raise ValueError('Frame qualification was not accepted: ' + '; '.join(decision['reasons']))
    result = object.__new__(VerifiedFrameQualification)
    for key, value in dict(_state=state_pin, _decision=_canonical(decision), _reports=tuple(reports.items()),
                           _pins=tuple(pins.items()), _captures=_canonical(captures)).items():
        object.__setattr__(result, key, value)
    result.recheck(state)
    return result


def _tree_hashes(folder):
    result = {}
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Frame package must be an ordinary directory')
    for path in sorted(folder.rglob('*')):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError('Frame package contains a linked or unsupported path')
        if path.is_file():
            result[path.relative_to(folder).as_posix()] = sha256(path)
    return result


def _calibrated_path(evidence):
    spec = evidence.spec; vehicle = spec.get('vehicle_file')
    if not isinstance(vehicle, str) or vehicle in ('', '.', '..') or '/' in vehicle or '\\' in vehicle:
        raise ValueError('Calibration must identify a direct-child vehicle artifact')
    return evidence.artifact.parent/vehicle


def _diagnostic_hashes(folder, evidence):
    spec = evidence.spec; calibrated = _calibrated_path(evidence); vehicle = calibrated.name
    hashes = _tree_hashes(folder)
    vehicle_key = 'vehicles/mochi/' + vehicle
    if sha256(calibrated) != spec.get('vehicle_sha256') or hashes.get(vehicle_key) != spec['vehicle_sha256']:
        raise ValueError('Diagnostic package differs from the calibrated vehicle')
    if _canonical(json.loads((folder/'qualification.json').read_bytes())) != _canonical(spec):
        raise ValueError('Diagnostic package belongs to another calibration')
    for name, digest in hashes.items():
        if name not in ('qualification.json', vehicle_key) and spec['source_hashes'].get(Path(name).name) != digest:
            raise ValueError('Diagnostic package asset differs from the calibrated source: ' + name)
    return hashes


def _publish_exports(exports, recheck):
    """Replace directories and ZIPs together, restoring prior outputs on any failure."""
    moved = []; published = []
    try:
        recheck()
        for staged, target, backup in exports:
            if target.exists():
                target.replace(backup); moved.append((backup, target))
            staged.replace(target); published.append(target)
        recheck()
    except BaseException as error:
        failures = []
        for target in reversed(published):
            try:
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink(missing_ok=True)
            except BaseException as failure:
                failures.append(failure)
        for backup, target in reversed(moved):
            try:
                backup.replace(target)
            except BaseException as failure:
                failures.append(failure)
                error.add_note('Previous frame export retained for recovery at ' + str(backup))
        if failures:
            raise error from failures[0]
        raise


def export_qualified(output, state):
    from .generation import load_study_reports
    output = Path(output).resolve()
    reports = load_study_reports(output, state)
    claims = [(name, load_frame_qualification(output, state, name))
              for name in state.get('acceptance', {})]
    claims = [(name, claim) for name, claim in claims if claim is not None]
    if not claims:
        return
    scratch = Path(tempfile.mkdtemp(prefix='.qualified-export-', dir=output))
    prepared = []; exports = []; published = False
    try:
        for name, claim in claims:
            source = output/name/'diagnostic-mod'
            hashes = _diagnostic_hashes(source, reports[name])
            folder = scratch/name; folder.mkdir()
            staged = folder/'qualified-mod'
            shutil.copytree(source, staged)
            if _tree_hashes(staged) != hashes:
                raise ValueError('Staged frame package differs from its verified diagnostic inputs')
            write_json(staged/'qualification.json', claim.decision)
            staged_hashes = _tree_hashes(staged)
            archive = Path(shutil.make_archive(str(staged), 'zip', staged))
            with zipfile.ZipFile(archive) as zipped:
                archived = {entry.filename: hashlib.sha256(zipped.read(entry)).hexdigest()
                            for entry in zipped.infolist() if not entry.is_dir()}
                if archived != staged_hashes or len(archived) != len([i for i in zipped.infolist() if not i.is_dir()]):
                    raise ValueError('Qualified archive differs from the verified staged package')
            prepared.append((name, claim, hashes, staged, staged_hashes, archive, sha256(archive)))
            for path in (staged, archive):
                exports.append((path, output/name/path.name, folder/('previous-' + path.name)))
        def recheck():
            for name, claim, hashes, staged, staged_hashes, archive, archive_hash in prepared:
                claim.recheck(state)
                if _diagnostic_hashes(output/name/'diagnostic-mod', reports[name]) != hashes:
                    raise ValueError('Diagnostic frame package changed before publication')
                package = staged if staged.exists() else output/name/staged.name
                zipped = archive if archive.exists() else output/name/archive.name
                if _tree_hashes(package) != staged_hashes or sha256(zipped) != archive_hash:
                    raise ValueError('Prepared frame export changed before publication')
        _publish_exports(exports, recheck)
        published = True
    finally:
        # A failed restore must not discard the only remaining previous package.
        if published or not any(backup.exists() for _, _, backup in exports):
            shutil.rmtree(scratch)


def review_calibration(output, decisions, notes):
    """Record an actual image inspection, then recompute qualification without rerunning Drive."""
    from .calibration import render_calibration
    output = output.resolve(); state = json.loads((output/'calibration-study.json').read_text())
    from .generation import load_study_reports
    load_study_reports(output, state)
    if set(decisions) != set(state['candidates']) or any(type(v) is not bool for v in decisions.values()) or not notes.strip():
        raise ValueError('A boolean visual decision for each case and review notes are required')
    captures = capture_evidence(state)
    if not captures:
        raise ValueError('No rendered mesh evidence exists')
    write_json(output/'mesh-review.json', {'capture_sha256': {k:v['sha256'] for k,v in captures.items()},
                                         'cases': decisions, 'notes': notes})
    state['acceptance'] = evaluate_acceptance(state, output)
    state['status'] = 'completed' if all(r['accepted'] for r in state['acceptance'].values()) else 'completed_with_limitations'
    export_qualified(output,state)
    write_json(output/'calibration-study.json', state); render_calibration(output, state)
    return state
