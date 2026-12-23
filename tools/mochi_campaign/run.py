"""Batch Mochi maneuvers in one warm BeamNG.drive or headless no-GPU BeamNG.tech process."""
import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
import zipfile

import warm_worker

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/'dependencies/cad-calibration/Test Harness'))
from frame_harness.models import HarnessProject
from frame_harness.session import DriveSession
from frame_harness.storage import check_development_paths


class TechProject(HarnessProject):
    @property
    def executable(self):
        return self.game / 'Bin64' / 'BeamNG.tech.x64.exe'


class NoGpuTechSession(DriveSession):
    def launch_options(self):
        return ['-headless', '-gfx', 'null']


def checksum(path):
    digest=hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()


def require_idle_game():
    processes=subprocess.check_output(['tasklist','/FI','IMAGENAME eq BeamNG*','/FO','CSV','/NH'],text=True).lower()
    if any(name in processes for name in ('beamng.drive.x64.exe','beamng.tech.x64.exe')):
        raise RuntimeError('BeamNG already running')


def select_cases(spec, cases, repeat):
    if type(repeat) is not int or repeat < 1:
        raise ValueError('Repeat must be a positive integer')
    if cases is not None and (not isinstance(cases, list) or not cases or any(not isinstance(case, str) for case in cases)):
        raise ValueError('Select cases by maneuver name')
    selected = [case for case in spec['cases'] if cases is None or case['id'] in cases]
    if not selected or (cases is not None and set(cases) != {case['id'] for case in selected}):
        raise ValueError('Unknown maneuver')
    return selected


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ('submit', 'stop'):
        return warm_worker.client(argv[0], argv[1:])
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('archive','manifest','profile','output'):
        cli.add_argument(name,type=Path)
    cli.add_argument('--cases', nargs='+')
    cli.add_argument('--repeat', type=int, help='Record each selected maneuver this many times (default: 2)')
    cli.add_argument('--protocol',type=Path,default=HERE/'protocol.json')
    cli.add_argument('--game', type=Path, help='BeamNG.drive installation directory containing Bin64')
    cli.add_argument('--keep-open', action='store_true',
                     help='Serve successive local batches. Use run.py submit and run.py stop from another terminal.')
    cli.add_argument('--idle-seconds', type=int, default=300,
                     help='Shut down a warm worker after this many seconds without a request (default: 300)')
    modes=cli.add_mutually_exclusive_group()
    modes.add_argument('--no-ui',action='store_true',help='Use BeamNG’s no-UI mode in the isolated profile')
    modes.add_argument('--tech-no-gpu',type=Path,metavar='TECH_HOME',
                       help='Use the installed BeamNG.tech native executable without rendering, at its default physics rate')
    a=cli.parse_args(argv)
    if a.idle_seconds < 1:
        cli.error('--idle-seconds must be positive')
    if a.keep_open and (a.cases is not None or a.repeat is not None):
        cli.error('Set --cases and --repeat on each submit command')
    if a.game and a.tech_no_gpu:
        cli.error('--game selects a Drive installation. Pass a Tech installation with --tech-no-gpu.')
    a.output = a.output.resolve()
    project_args=dict(userpath=a.profile,runs=a.output,startup_timeout=180,test_timeout=150)
    if a.tech_no_gpu:
        project=TechProject(game=a.tech_no_gpu.resolve(),**project_args)
        if not project.executable.is_file():
            cli.error(f'BeamNG.tech executable missing at {project.executable}')
        session_type=NoGpuTechSession
    else:
        if a.game:
            project_args['game'] = a.game.resolve()
        project=HarnessProject(**project_args)
        if a.game and not project.executable.is_file():
            cli.error(f'BeamNG.drive executable missing at {project.executable}')
        session_type=DriveSession
    protocol = a.protocol.read_bytes()
    manifest = a.manifest.read_bytes()
    recorder = (HERE/'recorder.lua').read_bytes()
    spec=json.loads(protocol)
    cad=json.loads(manifest)
    archive_hash=checksum(a.archive)
    if archive_hash!=spec['baseline_sha256']:raise ValueError('Unexpected baseline archive')
    model=spec['model']
    mapping={}
    for corner,w in cad['wheels'].items():
        mapping[corner]={k:n.replace(cad['model']+'__',model+'__') for k,n in (w['hardpoint_nodes']|w['nodes']).items()}
    stations=[model+'__'+s for s in spec['stations']]
    with zipfile.ZipFile(a.archive) as z:
        root=json.loads(z.read(f'vehicles/{model}/{model}.jbeam'))[model]
    positions={r[0]:r[1:4] for r in root['nodes'][1:] if isinstance(r,list)}
    selected=set(stations).union(*[set(v.values()) for v in mapping.values()])
    for n in selected:
        old=n.replace(model+'__',cad['model']+'__')
        if max(abs(x-y) for x,y in zip(positions[n],cad['nodes'][old]['position']))>1e-7:raise ValueError(n)
    names = sorted(selected)
    meta=dict(archive_sha256=archive_hash,manifest_sha256=hashlib.sha256(manifest).hexdigest(),
              protocol_sha256=hashlib.sha256(protocol).hexdigest(),recorder_sha256=hashlib.sha256(recorder).hexdigest(),
              stations=stations,corners=mapping,rest={n:positions[n] for n in names})
    course = campaign_course()

    def prepare_output(output):
        check_development_paths(output)
        output.mkdir(parents=True, exist_ok=False)
        (output/'reference.json').write_text(json.dumps(meta), encoding='utf-8')
        (output/'protocol.json').write_bytes(protocol)

    @contextmanager
    def open_session():
        with session_type(project, 'vehicle', no_ui=a.no_ui) as session:
            install_campaign(session, a.archive, archive_hash, recorder, course)
            yield session

    if a.keep_open:
        check_development_paths(a.profile, a.output)
        a.output.mkdir(parents=True, exist_ok=False)
        with ExitStack() as owner:
            session = None

            def submit(name, cases, repeat):
                nonlocal session
                if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', name):
                    raise ValueError('Batch name must use 1–80 letters, digits, underscores or hyphens')
                selected_cases = select_cases(spec, cases, repeat)
                output = a.output / f'batch-{name}'
                if output.exists():
                    raise ValueError(f'Batch output already exists: {output}')
                if session is not None and not has_live_heartbeat(session):
                    session = None
                    owner.close()
                if session is None:
                    require_idle_game()
                    session = owner.enter_context(open_session())
                prepare_output(output)
                try:
                    record_batch(session, spec, names, selected_cases, repeat, output, strict=True)
                    session.retire()
                except Exception as error:
                    session = None
                    owner.close()
                    return {'status': 'failed', 'output': str(output), 'reason': str(error)}
                return {'status': 'completed', 'output': str(output), 'recordings': len(selected_cases) * repeat}

            warm_worker.serve(a.output, a.idle_seconds, submit, owner.close)
        return 0

    repeat = 2 if a.repeat is None else a.repeat
    selected_cases = select_cases(spec, a.cases, repeat)
    require_idle_game()
    prepare_output(a.output)
    with open_session() as session:
        record_batch(session, spec, names, selected_cases, repeat, a.output)
    return 0


def has_live_heartbeat(session):
    if session.process is None or session.process.poll() is not None:
        return False
    try:
        return time.time() - (session.control/'heartbeat.json').stat().st_mtime <= 10
    except FileNotFoundError:
        return False


def campaign_course():
    course=(HERE.parent/'whoops_course.lua').read_text()
    course=course.replace('local start = job.whoops_start_y',"""local old=scenetree.findObject('cadDiagnosticWhoops')
  if old then old:delete();be:reloadCollision() end
  local start = job.whoops_start_y""")
    course=course.replace('3, 8, job.flat_control and 0 or 0.12, 30','3, 2, job.flat_control and 0 or 0.12, job.width')
    course=course.replace('road:setPosition(vec3(0, 0, ground))','road:setPosition(vec3(centerX, 0, ground))')
    return course.replace('halfWidth, ground)','halfWidth, ground, centerX)',1).replace('halfWidth, ground) end','halfWidth, ground, job.cx) end').replace('vec3(0, y, 3)','vec3(job.cx, y, 3)')


def install_campaign(session, archive, archive_hash, recorder, course):
    session.visible_for_evidence = False
    session.artifacts.stage(archive, 'campaign.zip', archive_hash)
    lua = session.root/'mods/unpacked/vehicle_harness/lua'
    (lua/'vehicle/extensions/vehicleharness/recorder.lua').write_bytes(recorder)
    bridge = lua/'ge/extensions/session_bridge.lua'
    text = bridge.read_text().replace('  local function retire()',course+'\n  local function retire()')
    bridge.write_text(text.replace('be:setEnabled(true);be:setSimulationTimeScale(1)',
                                   'prepareWhoops(job);be:setEnabled(true);be:setSimulationTimeScale(1)'))


def record_batch(session, spec, names, cases, repeats, output, *, strict=False):
    first = True
    for repeat in range(1, repeats + 1):
        for case in cases:
            if not first:
                session.retire()
                if strict and session.process is None:
                    raise RuntimeError('Owned BeamNG process exited between recordings')
            first = False
            folder = output / f"{case['id']}-{repeat}"
            folder.mkdir()
            jid = uuid.uuid4().hex
            out = session.control/'results'/jid
            out.mkdir(parents=True)
            road = case.get('road')
            job=dict(id=jid,model=spec['model'],config=spec['config'],spawn_only=True,spawn_z=spec['spawn_z'],
                     output='/settings/vehicle_harness/results/'+jid,case=case,whoops_start_y=4.,
                     cx={'left':-.95,'right':.95}.get(road,0),width=3 if road=='both' else .7,
                     flat_control=not road,duration=case['duration']+30,names=names)
            (folder/'parameters.json').write_text(json.dumps(job), encoding='utf-8')
            try:
                result = session.execute(job,folder,out,capture=False)
                print(folder.name,result['status'],result.get('reason'),flush=True)
                if strict and result['status'] != 'completed':
                    raise RuntimeError(f"{folder.name}: {result.get('reason') or result['status']}")
            finally:
                session.archive_logs(folder)
                if out.is_dir():
                    session.archive_recording(out,folder,archive_root=output)


if __name__=='__main__':
    raise SystemExit(main())
