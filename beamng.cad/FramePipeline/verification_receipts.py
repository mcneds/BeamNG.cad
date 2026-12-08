"""Attach native evidence without confusing generation, recording and qualification."""
import argparse
import hashlib
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import shutil
import tempfile
import time
from contextlib import contextmanager
import uuid
from build_static_frame import completed_build,digest
from runtime_record import matches_variant
import components as c


@contextmanager
def spawn_profile(root, issues):
    # Drive's diagnostics helper may finish writing dxDiag after the game exits.
    profile = Path(tempfile.mkdtemp(prefix='bncad-', dir=root))
    try:
        yield profile
    finally:
        deadline = time.monotonic() + 10
        while profile.exists():
            if profile.resolve() != profile or profile.parent != root:
                issues.append('Temporary profile path changed during disposal: ' + str(profile))
                break
            try:
                shutil.rmtree(profile)
            except OSError as error:
                if getattr(error, 'winerror', None) not in (5, 32, 145) or time.monotonic() >= deadline:
                    issues.append('Could not dispose owned profile ' + str(profile) + ': ' + str(error))
                    break
                time.sleep(.25)


def spawn_identity_matches(completion, job, session_id):
    if (completion.get('job_id') != job['id'] or completion.get('session_id') != session_id
            or type(completion.get('vehicleId')) is not int):
        return False
    requested = job.get('expected_api_variant')
    if requested is None:
        return True
    observed = completion.get('api_observed') or {}
    return matches_variant(observed, requested, completion['vehicleId'])


def pinned_package(manifest_path, archive_sha256, manifest_sha256):
    manifest_path=Path(manifest_path).resolve()
    receipt=manifest_path.parent/'static_frame_build.json'
    record,archive=completed_build(receipt)
    manifest_bytes=manifest_path.read_bytes()
    manifest_sha=hashlib.sha256(manifest_bytes).hexdigest()
    if archive_sha256 is not None and record['zip_sha256'] != archive_sha256:
        raise ValueError('wrong_archive: select the build matching the requested ZIP SHA-256')
    if manifest_sha256 is not None and manifest_sha != manifest_sha256:
        raise ValueError('wrong_manifest: select the pinned manifest for this package')
    if manifest_sha!=record.get('component_manifest_sha256'):
        raise ValueError('Select the completed package manifest for this archive')
    manifest=json.loads(manifest_bytes)
    variant=manifest.get('api_variant')
    if variant:
        from runtime_record import inspect_revision
        inspect_revision(manifest_path.parent, variant['revision'])
    return record,archive,manifest_bytes,manifest_sha


def check_archive_spawn(manifest_path, game, *, archive_sha256=None, manifest_sha256=None, store=None):
    """Mount the completed ZIP unchanged in a fresh owned game profile."""
    from calibration_worker import HARNESS  # register the shipped harness
    from frame_harness.models import HarnessProject
    from frame_harness.session import DriveSession

    manifest_path=Path(manifest_path).resolve()
    receipt=manifest_path.parent/'static_frame_build.json'
    record,archive,manifest_bytes,manifest_sha=pinned_package(manifest_path,archive_sha256,manifest_sha256)
    manifest=json.loads(manifest_bytes)
    variant=manifest.get('api_variant')
    job_id=uuid.uuid4().hex[:12]
    root=Path(store).resolve() if store else manifest_path.parent/'tests'
    runs=root
    run=runs/('spawn-'+job_id)
    run.mkdir(parents=True)
    completion={}
    archive_issues=[]
    with spawn_profile(root, archive_issues) as directory:
        project=HarnessProject(game=Path(game),userpath=Path(directory),runs=runs,startup_timeout=300.0)
        session=DriveSession(project,'vehicle',no_ui=True)
        with session:
            staged=session.root/'mods'/archive.name
            shutil.copy2(archive,staged)
            if digest(staged)!=record['zip_sha256']:
                raise ValueError('The staged archive differs from the completed package')
            output=session.control/'results'/job_id
            output.mkdir(parents=True)
            job=dict(id=job_id,model=manifest['model'],config=manifest['config'],duration=1.,
                     spawn_z=manifest['spawn_z'],spawn_only=True,output='/settings/vehicle_harness/results/'+job_id,
                     required_nodes=sorted(manifest.get('nodes',{})),
                     required_devices=(manifest.get('device_contract') or {}).get('devices',{}))
            if variant:
                job['expected_api_variant']=variant
            try:
                completion=session.execute(job,run,output,capture=False)
            except KeyboardInterrupt:
                completion=dict(status='cancelled',reason='Archive spawn cancelled')
            except Exception as error:
                completion=dict(status='failed',reason=str(error))
            finally:
                try:session.archive_recording(output,run)
                except (OSError,ValueError) as error:archive_issues.append(str(error))
                try:session.archive_logs(run)
                except OSError as error:archive_issues.append(str(error))
            if digest(staged)!=record['zip_sha256']:
                raise ValueError('The archive changed during the spawn check')
    current,_=completed_build(receipt)
    if (current['zip_sha256'],digest(manifest_path))!=(record['zip_sha256'],manifest_sha):
        raise ValueError('The package changed during the spawn check')
    identity_ok=spawn_identity_matches(completion,job,session.id)
    if completion.get('status')=='completed' and not identity_ok:
        archive_issues.append('wrong_instance: spawned vehicle identity differs from the requested package')
    passed=completion.get('status')=='completed' and not archive_issues
    status='passed' if passed else 'cancelled' if completion.get('status')=='cancelled' else 'failed'
    evidence=dict(version=1,operation='package.checkSpawn',kind='exact_archive_spawn',status=status,
                  jobId=job_id,sessionId=session.id,runtime='BeamNG.drive',requestedRevision=variant['revision'] if variant else None,
                  identityMatched=identity_ok,qualificationStatus='not_qualified',recordingStatus='not_requested',
                  numericalAcceptance='not_requested',archive_sha256=record['zip_sha256'],
                  manifest_sha256=manifest_sha,completion=completion,archive_issues=archive_issues)
    path=run/'archive-spawn.json'
    pending=run/'archive-spawn.json.tmp'
    try:
        c.write(pending,evidence)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    publish_check_index(root, path, record['zip_sha256'], manifest_sha, status)
    return evidence,path


def publish_check_index(store, receipt_path, archive_sha, manifest_sha, status, *, prefix="latest-"):
    index = hashlib.sha256((archive_sha + manifest_sha).encode("ascii")).hexdigest()
    pending = store / ("latest." + uuid.uuid4().hex + ".tmp")
    try:
        c.write(pending, dict(status=status, path=receipt_path.relative_to(store).as_posix(),
                              sha256=digest(receipt_path), archive_sha256=archive_sha))
        pending.replace(store / (prefix + index + ".json"))
    finally:
        pending.unlink(missing_ok=True)


def _read_evidence(path, pins):
    path = Path(path).resolve()
    raw = path.read_bytes()
    pins[str(path)] = hashlib.sha256(raw).hexdigest()
    return raw


def _same_record(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def check_acceptance_recordings(runs, manifest, directory, pins):
    from frame_harness.vehicle_protocols import SCENARIO_LIMITS
    instances = set()
    for row in runs:
        folder = Path(row['directory']).resolve()
        if folder.parent != directory:
            raise ValueError('Acceptance recording is outside the suite directory')
        result = folder / 'result.json'
        if (not result.is_file() or not _same_record(json.loads(_read_evidence(result, pins)), row)
                or not isinstance(row.get('checks'), dict) or not row['checks']
                or any(value is not True for value in row['checks'].values())
                or row.get('qualification_status') not in (None, 'scenario_verified')):
            raise ValueError('Acceptance requires the original passing scored result for each recording')
        if any(key not in row['checks'] for key in SCENARIO_LIMITS.get(row['scenario'], {})):
            raise ValueError('Passing acceptance recording omitted named protocol checks')
        completion = json.loads(_read_evidence(folder / 'completion.json', pins))
        instance = (completion.get('session_id'), completion.get('job_id'))
        if (completion.get('status') != 'completed' or not all(isinstance(value, str) and value for value in instance)
                or instance in instances):
            raise ValueError('Acceptance requires independent completed runtime attempts')
        instances.add(instance)
        expected = manifest.get('api_variant')
        if expected:
            spawn = json.loads(_read_evidence(folder / 'spawn.json', pins))
            observed = row.get('api_observed')
            if (not matches_variant(observed, expected, spawn.get('vehicleId'))
                    or not _same_record(row.get('api_spawn'), spawn)
                    or not _same_record(completion.get('api_observed'), observed)
                    or (completion.get('vehicleId') is not None and
                        (type(completion['vehicleId']) is not int or completion['vehicleId'] != spawn.get('vehicleId')))
                    or (spawn.get('session_id'), spawn.get('job_id')) != instance
                    or spawn.get('model') != manifest.get('model')):
                raise ValueError('Acceptance recording belongs to a different loaded vehicle instance')
        compact = folder / 'compact-evidence.json'
        archived = json.loads(_read_evidence(compact, pins)).get('discarded_sha256', {}) if compact.is_file() else {}
        selected = folder / 'build_manifest.json'
        if selected.is_file():
            matches = _same_record(json.loads(_read_evidence(selected, pins)), manifest)
        else:
            # Historical compact archives retain hashes of write_json's Windows or Unix bytes.
            raw = json.dumps(manifest, indent=2, allow_nan=False).encode()
            matches = archived.get('build_manifest.json') in {
                hashlib.sha256(raw).hexdigest(), hashlib.sha256(raw.replace(b'\n', b'\r\n')).hexdigest()}
        if not matches:
            raise ValueError('Acceptance recording belongs to a different build manifest')
        trace = folder / 'vehicle.csv'
        trace_hash = hashlib.sha256(_read_evidence(trace, pins)).hexdigest() if trace.is_file() else archived.get('vehicle.csv')
        if not trace_hash or row.get('telemetry_sha256') != trace_hash:
            raise ValueError('Replay the original recording to verify the scored telemetry before promotion')


def _prepare_vehicle_check(manifest_path, evidence_path, kind, diagnostic):
    if kind not in ('pilot','acceptance'):raise ValueError('Unknown verification kind')
    manifest_path=Path(manifest_path).resolve();evidence_path=Path(evidence_path).resolve()
    pins = {}
    evidence_bytes = _read_evidence(evidence_path, pins)
    manifest_bytes = _read_evidence(manifest_path, pins)
    result=json.loads(evidence_bytes)
    if result.get('manifest_sha256')!=pins[str(manifest_path)]:raise ValueError('Verification belongs to a different manifest')
    if result.get('verifier_unchanged') is not True:raise ValueError('Verification implementation changed during recording')
    runs=result.get('runs',[])
    diagnostic=diagnostic or result.get('diagnostic') or next((r.get('diagnostic') for r in runs if r.get('diagnostic')),None)
    passed=result.get('status')=='passed'
    manifest=json.loads(manifest_bytes)
    expected=manifest.get('api_variant')
    if expected and passed:
        for run in runs:
            observed=run.get('api_observed') or {}
            if not matches_variant(observed, expected, (run.get('api_spawn') or {}).get('vehicleId')):
                raise ValueError('Run evidence belongs to a different loaded vehicle revision or ratio')
    if passed and (not runs or any(r.get('status')!='passed' or r.get('recording_status')!='completed' for r in runs)):
        raise ValueError('Passing verification lacks passing recordings')
    if kind=='acceptance' and passed:
        from frame_harness.vehicle import SCENARIOS
        if (result.get('recording_status') != 'completed' or result.get('required_runs')!=3*len(SCENARIOS)
                or len(runs)!=result.get('completed_runs')
                or Counter(r.get('scenario') for r in runs)!={name:3 for name in SCENARIOS}):
            raise ValueError('Acceptance repeat set is incomplete')
        if (any(not r.get('directory') for r in runs)
                or len({Path(r['directory']).resolve() for r in runs})!=len(runs)):
            raise ValueError('Acceptance requires independent recording directories')
        check_acceptance_recordings(runs, manifest, evidence_path.parent, pins)
    receipt=manifest_path.parent/'static_frame_build.json'
    pins[str(receipt)] = digest(receipt) if receipt.is_file() else None
    record, archive = completed_build(receipt)
    if record.get('zip_sha256'):
        pins[str(archive)] = record['zip_sha256']
    record = json.loads(json.dumps(record, allow_nan=False))
    evidence=dict(kind=kind,status=result.get('status'),path=str(evidence_path),sha256=hashlib.sha256(evidence_bytes).hexdigest(),
                  manifest_sha256=result['manifest_sha256'],recordings=len(runs),diagnostic=diagnostic)
    if diagnostic:
        record['latest_diagnostic']=evidence
    else:
        record['latest_native_verification']=evidence
        record['recording_status']=result.get('recording_status','completed' if runs and all(r.get('recording_status')=='completed' for r in runs) else 'incomplete')
        if not passed:record['qualification_status']='failed'
        elif kind=='acceptance':
            record['qualification_status']='template_acceptance_passed'
            record['vehicle_verification_sha256']=evidence['sha256']
        # Passing pilots cannot promote an unqualified or previously failed build.
    return receipt, record, tuple(pins.items())


@dataclass(frozen=True, slots=True, init=False)
class VerifiedVehicleCheck:
    """The receipt owner issues a frozen update only after checking its source evidence."""
    path: Path
    _json: str
    _pins: tuple

    def __init__(self, manifest_path, evidence_path, kind='pilot', diagnostic=None):
        path, record, pins = _prepare_vehicle_check(manifest_path, evidence_path, kind, diagnostic)
        object.__setattr__(self, 'path', path)
        object.__setattr__(self, '_json', json.dumps(record, allow_nan=False))
        object.__setattr__(self, '_pins', pins)


def _commit_vehicle_check(verified):
    if type(verified) is not VerifiedVehicleCheck:
        raise TypeError('Publish a VerifiedVehicleCheck issued by the verification receipt owner')
    def recheck():
        for name, pin in verified._pins:
            path = Path(name)
            if (digest(path) if path.is_file() else None) != pin:
                raise ValueError('Verification input changed before receipt publication: ' + name)
    recheck()
    receipt = verified.path
    record = json.loads(verified._json)
    pending = receipt.with_name(receipt.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        c.write(pending, record)
        recheck()
        pending.replace(receipt)
    finally:
        pending.unlink(missing_ok=True)
    return record


def record_vehicle_check(manifest_path,evidence_path,kind='pilot',diagnostic=None):
    return _commit_vehicle_check(VerifiedVehicleCheck(manifest_path, evidence_path, kind, diagnostic))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Check the spawn of an exact completed archive in BeamNG.drive.')
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--archive-sha256', required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--cancel-file', type=Path)
    parser.add_argument('--game', required=True, type=Path)
    parser.add_argument('--store', required=True, type=Path)
    args = parser.parse_args()
    if args.cancel_file:
        os.environ['BEAMNG_CAD_CANCEL'] = str(args.cancel_file.resolve())
    try:
        result, path = check_archive_spawn(args.manifest, args.game, archive_sha256=args.archive_sha256,
                                          manifest_sha256=args.manifest_sha256, store=args.store)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(dict(receipt=str(path), **result)))
    raise SystemExit(0 if result['status'] == 'passed' else 1)
