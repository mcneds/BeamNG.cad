"""Explicit generation inputs and compatibility with recorded calibration sources."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from .models import TestScenario


def inputs(project):
    from .build import SOURCES, ASSETS
    path = project.source / 'generation.json'
    if not path.exists():
        return dict(sources=list(SOURCES), assets=list(ASSETS), part='mochi',
                    raw='mochi_raw.jbeam', mesh='mochi.dae', vehicle='mochi.jbeam')
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if data.get('version') != 1:
        raise ValueError('Unsupported generation input manifest')
    binding=[data['render_binding']] if data.get('render_binding') else []
    if data.get('material_snapshot'): binding.append(data['material_snapshot'])
    runtime=data.get('runtime_assets',{})
    for source,target in runtime.items():
        if Path(source).name!=source or source not in data['sources'] or target!='lua/controller/'+source or not source.endswith('.lua'):
            raise ValueError('Invalid generation controller asset')
    for name in [*data['sources'], *data['assets'], data['raw'], data['mesh'], data['vehicle'], *binding]:
        if Path(name).name != name or name in ('', '.', '..'):
            raise ValueError('Generation files must be direct children of the snapshot')
    if not {data['raw'], data['mesh'], *data['assets'], *binding} <= set(data['sources']):
        raise ValueError('Generation source list omits required inputs')
    data['sources'] = sorted(set(data['sources']) | {'generation.json'})
    return data


def copy_runtime_assets(project, vehicle):
    import shutil
    for source,target in inputs(project).get('runtime_assets',{}).items():
        path=vehicle/target
        path.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(project.source/source,path)


def scenario(config, name):
    if name not in config.get('fixtures',{}):
        return TestScenario.named(name)
    fixture = config['fixtures'][name]
    result = TestScenario(name, 16., 0., list(fixture['fixed_nodes']),
                          list(fixture['load_nodes']), 100., load_vectors=fixture['load_vectors'])
    result.validate()
    if not result.fixed_nodes or not result.load_nodes:
        raise ValueError('Reviewed supports and loads are required')
    return result


def verify_sources(project, hashes):
    from .build import sha256
    expected = {n: sha256(project.source/n) for n in inputs(project)['sources']}
    if hashes != expected:
        raise ValueError('Calibration source differs from this generation; recalibrate')


def load_artifact(project, artifact):
    from .build import sha256, node_table
    artifact = Path(artifact).resolve()
    spec = json.loads(artifact.read_text(encoding='utf-8-sig'))
    if spec.get('version') != 1:
        raise ValueError('Unsupported calibration artifact')
    verify_sources(project, spec['source_hashes'])
    generated = (artifact.parent/spec['vehicle_file']).resolve()
    if generated.parent != artifact.parent or sha256(generated) != spec['vehicle_sha256']:
        raise ValueError('Calibrated vehicle artifact was modified or escapes its folder')
    data = json.loads(generated.read_text())
    part = data[inputs(project)['part']]
    if any(n['options'].get('fixed') for n in node_table(part).values()):
        raise ValueError('Production calibration contains fixture pins')
    from .calibration import graph_identity, load_part
    if graph_identity(part) != graph_identity(load_part(project.source/inputs(project)['raw'], inputs(project)['part'])):
        raise ValueError('Calibration changed the generation graph')
    return spec, generated


def _object(raw, label):
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError(label + ' must be a JSON object')
    return value


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _candidate_report(candidate):
    if not isinstance(candidate, dict):
        raise ValueError('Calibration study candidate must be a JSON object')
    return {key: value for key, value in candidate.items() if key != 'artifact_sha256'}


def _check_report_binding(artifact, spec, artifact_hash, report, report_hash):
    if (type(spec.get('offline_accepted')) is not bool or
            type(report.get('offline_accepted')) is not bool or
            spec['offline_accepted'] != report['offline_accepted']):
        raise ValueError('Calibration and offline report acceptance differ')
    if 'report_sha256' in spec:
        if spec['report_sha256'] != report_hash:
            raise ValueError('Offline report differs from the selected calibration')
        return

    # Early v1 artifacts were pinned by their original study after calibration.
    case = spec.get('condition_case')
    if isinstance(case, str) and case:
        for folder in (artifact.parent, artifact.parent.parent):
            study = folder / 'calibration-study.json'
            if not study.is_file():
                continue
            candidates = _object(study.read_bytes(), 'Calibration study').get('candidates', {})
            candidate = candidates.get(case) if isinstance(candidates, dict) else None
            if isinstance(candidate, dict) and candidate.get('artifact_sha256') == artifact_hash:
                if _canonical(_candidate_report(candidate)) != _canonical(report):
                    raise ValueError('Offline report differs from the selected calibration study')
                return
    raise ValueError('Provide the original pinned calibration study for this historical report, or recalibrate')


@dataclass(frozen=True, init=False)
class VerifiedCalibrationReport:
    """An artifact/report pairing issued by load_calibration_report, not a pass verdict."""
    artifact: Path
    report_path: Path
    artifact_sha256: str
    report_sha256: str
    artifact_bytes: bytes
    report_bytes: bytes

    def __init__(self):
        raise TypeError('Use load_calibration_report to verify calibration evidence')

    @property
    def spec(self):
        return json.loads(self.artifact_bytes)

    @property
    def report(self):
        return json.loads(self.report_bytes)

    def check_reference(self, names, *, require_yield=False):
        """Check only the denominator inputs consumed by the selected decision."""
        reference = self.report
        def positive(value):
            return type(value) in (int, float) and math.isfinite(value) and value > 0
        try:
            if not positive(reference['mass']['target_mass_kg']):
                raise ValueError('Offline report requires a positive finite target mass')
            for name in set(names) - {'spring'}:
                response = reference['responses'][name]['reference']
                if not positive(response['compliance_m_n']):
                    raise ValueError('Offline report requires positive finite ' + name + ' compliance')
                if require_yield and not positive(response['first_yield_force_n']):
                    raise ValueError('Offline report requires positive finite ' + name + ' yield force')
        except (KeyError, TypeError) as error:
            raise ValueError("Offline report lacks the selected screen's reference measurements") from error

    def check_state(self, state, case):
        spec = self.spec
        if case != spec.get('condition_case'):
            raise ValueError('Calibration case differs from the selected artifact')
        if _canonical(state.get('config')) != _canonical(spec.get('reference_config')):
            raise ValueError('Calibration study configuration differs from the selected artifact')
        identity = state.get('identity')
        if (not isinstance(identity, dict) or
                _canonical(identity.get('source')) != _canonical(spec.get('source_hashes'))):
            raise ValueError('Calibration study source differs from the selected artifact')
        candidates = state.get('candidates')
        candidate = candidates.get(case) if isinstance(candidates, dict) else None
        recorded = _candidate_report(candidate)
        if ('artifact_sha256' in candidate and candidate['artifact_sha256'] != self.artifact_sha256):
            raise ValueError('Calibration artifact differs from the selected study candidate')
        if _canonical(recorded) != _canonical(self.report):
            raise ValueError('Calibration study candidate differs from the verified offline report')

    def recheck(self):
        if self.artifact.read_bytes() != self.artifact_bytes:
            raise ValueError('Calibration artifact changed after report verification')
        if self.report_path.read_bytes() != self.report_bytes:
            raise ValueError('Offline report changed after verification')
        _check_report_binding(self.artifact, self.spec, self.artifact_sha256, self.report, self.report_sha256)


def load_calibration_report(artifact, report=None, *, project=None):
    """Bind report bytes to their calibration; optionally check current generation inputs.

    Historical v1 reports require the original study's artifact pin. Rejected
    diagnostic calibrations remain readable; callers decide whether a pass is required.
    """
    artifact = Path(artifact).resolve()
    report_path = Path(report).resolve() if report is not None else artifact.with_name('report.json')
    artifact_bytes = artifact.read_bytes()
    report_bytes = report_path.read_bytes()
    spec = _object(artifact_bytes, 'Calibration artifact')
    reference = _object(report_bytes, 'Offline report')
    if spec.get('version') != 1:
        raise ValueError('Unsupported calibration artifact')
    artifact_hash = hashlib.sha256(artifact_bytes).hexdigest()
    report_hash = hashlib.sha256(report_bytes).hexdigest()
    _check_report_binding(artifact, spec, artifact_hash, reference, report_hash)
    if project is not None:
        current, _ = load_artifact(project, artifact)
        if _canonical(current) != _canonical(spec):
            raise ValueError('Calibration artifact changed during report verification')
    result = object.__new__(VerifiedCalibrationReport)
    for key, value in dict(artifact=artifact, report_path=report_path,
                           artifact_sha256=artifact_hash, report_sha256=report_hash,
                           artifact_bytes=artifact_bytes, report_bytes=report_bytes).items():
        object.__setattr__(result, key, value)
    result.recheck()
    return result


def load_study_reports(output, state, *, project=None):
    """Validate every study candidate before execution, scoring or export."""
    candidates = state.get('candidates')
    if not isinstance(candidates, dict) or not candidates:
        raise ValueError('Calibration study has no candidates to verify')
    reports = {}
    for case in candidates:
        if not isinstance(case, str) or case in ('', '.', '..') or '/' in case or '\\' in case:
            raise ValueError('Invalid calibration case name')
        evidence = load_calibration_report(Path(output)/case/'calibration.json', project=project)
        evidence.check_state(state, case)
        reports[case] = evidence
    return reports
