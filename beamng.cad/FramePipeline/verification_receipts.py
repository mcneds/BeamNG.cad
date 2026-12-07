"""Attach native evidence without confusing generation, recording and qualification."""
import json
from collections import Counter
from pathlib import Path
import shutil
import tempfile
import uuid
from build_static_frame import completed_build,digest
import components as c


def check_archive_spawn(manifest_path, game):
    """Mount the completed ZIP unchanged in a fresh owned game profile."""
    from frame_harness.models import HarnessProject
    from frame_harness.session import DriveSession

    manifest_path=Path(manifest_path).resolve()
    receipt=manifest_path.parent/'static_frame_build.json'
    record,archive=completed_build(receipt)
    manifest_sha=digest(manifest_path)
    if manifest_sha!=record.get('component_manifest_sha256'):
        raise ValueError('Select the completed package manifest for this archive')
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    job_id=uuid.uuid4().hex[:12]
    runs=manifest_path.parent/'tests'
    run=runs/('spawn-'+job_id)
    run.mkdir(parents=True)
    completion={}
    archive_issues=[]
    with tempfile.TemporaryDirectory(prefix='bncad-') as directory:
        project=HarnessProject(game=Path(game),userpath=Path(directory),runs=runs)
        session=DriveSession(project,'vehicle')
        session.visible_for_evidence=False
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
    passed=completion.get('status')=='completed' and not archive_issues
    status='passed' if passed else 'cancelled' if completion.get('status')=='cancelled' else 'failed'
    evidence=dict(kind='exact_archive_spawn',status=status,archive_sha256=record['zip_sha256'],
                  manifest_sha256=manifest_sha,completion=completion,archive_issues=archive_issues)
    path=run/'archive-spawn.json'
    c.write(path,evidence)
    current['latest_archive_spawn']=dict(status=status,path=str(path),sha256=digest(path),archive_sha256=record['zip_sha256'])
    c.write(receipt,current)
    return evidence,path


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
