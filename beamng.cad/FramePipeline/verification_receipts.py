"""Attach native evidence without confusing generation, recording and qualification."""
import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import shutil
import tempfile
import time
from contextlib import contextmanager
import uuid
from build_static_frame import completed_build,digest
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
    return (observed.get('vehicleId') == completion['vehicleId'] and
            all(observed.get(key) == requested[key] for key in ('revision', 'deviceId', 'effectiveRatio')))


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


def record_vehicle_check(manifest_path,evidence_path,kind='pilot',diagnostic=None):
    if kind not in ('pilot','acceptance'):raise ValueError('Unknown verification kind')
    manifest_path=Path(manifest_path).resolve();evidence_path=Path(evidence_path).resolve()
    result=json.loads(evidence_path.read_text(encoding='utf-8'))
    if result.get('manifest_sha256')!=digest(manifest_path):raise ValueError('Verification belongs to a different manifest')
    if not result.get('verifier_unchanged'):raise ValueError('Verification implementation changed during recording')
    runs=result.get('runs',[])
    diagnostic=diagnostic or result.get('diagnostic') or next((r.get('diagnostic') for r in runs if r.get('diagnostic')),None)
    passed=result.get('status')=='passed'
    expected=json.loads(manifest_path.read_bytes()).get('api_variant')
    if expected and passed:
        for run in runs:
            observed=run.get('api_observed') or {}
            if (type(observed.get('vehicleId')) is not int or
                    any(observed.get(k)!=expected[k] for k in ('revision','deviceId','runtimeDevice','effectiveRatio'))):
                raise ValueError('Run evidence belongs to a different loaded vehicle revision or ratio')
    if passed and (not runs or any(r.get('status')!='passed' or r.get('recording_status')!='completed' for r in runs)):
        raise ValueError('Passing verification lacks passing recordings')
    if kind=='acceptance' and passed:
        from frame_harness.vehicle import SCENARIOS
        if (result.get('required_runs')!=3*len(SCENARIOS) or len(runs)!=result.get('completed_runs')
                or Counter(r.get('scenario') for r in runs)!={name:3 for name in SCENARIOS}):
            raise ValueError('Acceptance repeat set is incomplete')
        if (any(not r.get('directory') for r in runs)
                or len({Path(r['directory']).resolve() for r in runs})!=len(runs)):
            raise ValueError('Acceptance requires independent recording directories')
    receipt=manifest_path.parent/'static_frame_build.json';record,_=completed_build(receipt)
    evidence=dict(kind=kind,status=result.get('status'),path=str(evidence_path),sha256=digest(evidence_path),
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
    c.write(receipt,record)
    return record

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
