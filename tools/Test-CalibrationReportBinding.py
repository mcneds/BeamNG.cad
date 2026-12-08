"""Compare source and bundled calibration-worker evidence ownership on synthetic inputs.

This checks packaging and refusal parity; it does not run CAD, load the DLL, or qualify physics.
"""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
CASE = '4130-annealed'
HARNESS = Path('calibration/Test Harness/frame_harness')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): sha(p) for p in folder.rglob('*') if p.is_file()}


def execute(worker, job, output, label, results):
    destination = output / label
    log = output / (label + '.log')
    environment = dict(os.environ)
    for key in ('PYTHONPATH', 'PYTHONHOME'):
        environment.pop(key, None)
    command = [sys.executable, '-B', '-E', str(worker), 'package', '--job', str(job),
               '--case', CASE, '--output', str(destination)]
    entry = dict(output=label, log=log.name, worker=str(worker))
    results.append(entry)
    with log.open('w', encoding='utf-8') as stream:
        try:
            run = subprocess.run(command, cwd=output, env=environment, stdout=stream,
                                 stderr=subprocess.STDOUT, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            entry['status'] = 'timed_out'
            raise
    entry['exit_code'] = run.returncode
    if run.returncode:
        lines = log.read_text(encoding='utf-8', errors='replace').splitlines()
        entry['failure'] = lines[-1] if lines else 'Worker exited without a diagnostic'
    return destination, entry


def package_summary(destination, artifact, report, *, qualification='diagnostic', recording='not_run'):
    receipt = read(destination / 'static_frame_build.json')
    calibration = receipt['calibration']
    require(receipt['status'] == 'succeeded' and receipt['generation_status'] == 'succeeded',
            'Worker did not publish a successful package')
    require(receipt['qualification_status'] == qualification and receipt['recording_status'] == recording,
            'Worker returned an unexpected qualification or recording status')
    for name, source in (('calibration.json', artifact), ('report.json', report)):
        copied = destination / 'calibration' / name
        require(copied.read_bytes() == source.read_bytes(), 'Packaged provenance differs: ' + name)
        require(receipt['calibration_files_sha256']['calibration/' + name] == sha(source),
                'Provenance inventory hash differs: ' + name)
    require(calibration['artifact_sha256'] == sha(artifact), 'Artifact receipt pin differs')
    require(calibration['report_sha256'] == sha(report), 'Report receipt pin differs')
    expected = artifact.with_name(read(artifact)['vehicle_file']).read_bytes()
    archive_path = destination / receipt['zip_file']
    require(receipt['zip_sha256'] == sha(archive_path), 'Package archive hash differs')
    with zipfile.ZipFile(archive_path) as archive:
        require(archive.read('vehicles/mochi/mochi.jbeam') == expected, 'Packaging changed calibrated JBeam')
    vehicle_hash = hashlib.sha256(expected).hexdigest()
    require(calibration['vehicle_sha256'] == vehicle_hash, 'Calibrated vehicle receipt hash differs')
    return dict(artifact_sha256=sha(artifact), report_sha256=sha(report), vehicle_sha256=vehicle_hash,
                qualification_status=receipt['qualification_status'], recording_status=receipt['recording_status'])


def check(bundle, output, result):
    workers = {'source': ROOT / 'beamng.cad/FramePipeline/calibration_worker.py',
               'bundle': bundle / 'FramePipeline/calibration_worker.py'}
    require((bundle / 'beamng.cad.dll').is_file(), 'Bundle must contain beamng.cad.dll')
    result['assembly_sha256'] = sha(bundle / 'beamng.cad.dll')
    pairs = [('calibration_worker.py', workers['source'], workers['bundle'])]
    pairs.append(('fixture_jobs.py', ROOT / 'beamng.cad/FramePipeline/fixture_jobs.py',
                  bundle / 'FramePipeline/fixture_jobs.py'))
    for name in ('generation.py', 'calibration.py', 'verification.py', 'acceptance.py', 'runner.py'):
        pairs.append((str(HARNESS / name), ROOT / 'dependencies/cad-calibration/Test Harness/frame_harness' / name,
                      bundle / 'FramePipeline' / HARNESS / name))
    result['copied_files'] = {name: dict(source_sha256=sha(source), bundle_sha256=sha(copied))
                              for name, source, copied in pairs}
    require(all(v['source_sha256'] == v['bundle_sha256'] for v in result['copied_files'].values()),
            'Bundled calibration files do not match this source revision')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / 'tests'))
    with (output / 'fixture.log').open('w', encoding='utf-8') as log, redirect_stdout(log), redirect_stderr(log):
        from test_cad_calibration import GenerationTests
        fixture = GenerationTests()
        fixture.root = output / 'fixture'
        fixture.root.mkdir()
        job = fixture.make_generation()
        artifact = fixture.make_artifact(job)
    report, study = artifact.with_name('report.json'), job / 'study/calibration-study.json'
    original_report = report.read_bytes()
    foreign = dict(read(report), fixture='different synthetic offline-passing report',
                   mass=dict(target_mass_kg=999), responses=dict(flex=dict(reference=dict(compliance_m_n=.004))))
    write(output / 'foreign-report.json', foreign)
    for mode in ('direct', 'legacy'):
        if mode == 'legacy':
            spec = read(artifact)
            spec.pop('report_sha256')
            write(artifact, spec)
            state = read(study)
            state['candidates'][CASE]['artifact_sha256'] = sha(artifact)
            write(study, state)
        before = snapshot(job)
        runs = [execute(worker, job, output, mode + '-' + caller, result['processes'])
                for caller, worker in workers.items()]
        summaries = []
        for destination, entry in runs:
            require(entry['exit_code'] == 0, 'Valid pair failed; see ' + entry['log'])
            summaries.append(package_summary(destination, artifact, report))
        require(summaries[0] == summaries[1], 'Source and bundled package evidence differ')
        require(snapshot(job) == before, 'Packaging changed the input fixture')
        result['cases'][mode] = summaries[0]
        try:
            report.write_bytes((output / 'foreign-report.json').read_bytes())
            foreign_inputs = snapshot(job)
            refusals = [execute(worker, job, output, mode + '-foreign-' + caller, result['processes'])
                        for caller, worker in workers.items()]
            for destination, entry in refusals:
                require(entry['exit_code'] != 0 and 'Offline report differs' in entry.get('failure', ''),
                        'Foreign report was not refused at its ownership boundary; see ' + entry['log'])
                require(not destination.exists(), 'Refused foreign report created an output directory')
            require(snapshot(job) == foreign_inputs, 'Foreign-report refusal changed its input fixture')
            result['cases'][mode]['foreign_report_refused'] = True
        finally:
            report.write_bytes(original_report)
        original_study = study.read_bytes()
        try:
            state = read(study)
            state['acceptance'] = {CASE: {'accepted': True}}
            write(study, state)
            unsupported_inputs = snapshot(job)
            refusals = [execute(worker, job, output, mode + '-unbacked-qualification-' + caller,
                                result['processes']) for caller, worker in workers.items()]
            for destination, entry in refusals:
                require(entry['exit_code'] != 0 and
                        'Frame qualification requires original completed recordings' in entry.get('failure', ''),
                        'Unsupported qualification was not refused at admission; see ' + entry['log'])
                require(not destination.exists(), 'Refused qualification created an output directory')
            require(snapshot(job) == unsupported_inputs, 'Qualification refusal changed its input fixture')
            result['cases'][mode]['unbacked_qualification_refused'] = True
        finally:
            study.write_bytes(original_study)
    # Reuse the independently specified compact-evidence control. Its recorded
    # values and rendered bytes are synthetic; this checks admission compatibility,
    # not a new native recording or physical qualification.
    from test_frame_qualification import admitted_study
    for mode in ('direct', 'legacy'):
        with (output / 'fixture.log').open('a', encoding='utf-8') as log, redirect_stdout(log), redirect_stderr(log):
            fixture = GenerationTests()
            fixture.root = output / ('qualified-fixture-' + mode)
            fixture.root.mkdir()
            job = fixture.make_generation()
            artifact = fixture.make_artifact(job)
            admitted_study(job, historical=mode == 'legacy')
        report = artifact.with_name('report.json')
        before = snapshot(job)
        runs = [execute(worker, job, output, 'qualified-' + mode + '-' + caller,
                        result['processes']) for caller, worker in workers.items()]
        summaries = []
        for destination, entry in runs:
            require(entry['exit_code'] == 0, 'Valid compact evidence failed; see ' + entry['log'])
            summaries.append(package_summary(destination, artifact, report,
                                             qualification='qualified', recording='completed'))
        require(summaries[0] == summaries[1], 'Source and bundled qualification evidence differ')
        require(snapshot(job) == before, 'Qualification changed the original fixture evidence')
        result['cases']['qualified-' + mode] = dict(summaries[0], synthetic_evidence=True)
    result['inputs_unchanged_by_workers'] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not args.bundle.is_absolute() or not args.output.is_absolute():
        parser.error('--bundle and --output must be absolute paths')
    if not args.bundle.is_dir() or args.output.exists():
        parser.error('--bundle must exist and --output must be a fresh directory')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = dict(version=1, status='failed', bundle=str(args.bundle.resolve()), cases={}, processes=[],
                  scope='Synthetic package integrity and report ownership only; DLL not loaded, no native or physical qualification')
    try:
        check(args.bundle.resolve(), output, result)
        result['status'] = 'passed'
    except Exception as error:
        result['error'] = str(error)
    write(output / 'result.json', result)
    print(result['status'].upper() + ': ' + str(output / 'result.json'))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
