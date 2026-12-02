"""Batch Mochi maneuvers in one warm BeamNG.drive or headless no-GPU BeamNG.tech process."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/'dependencies/cad-calibration/Test Harness'))
from frame_harness.models import HarnessProject
from frame_harness.session import DriveSession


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


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('archive','manifest','profile','output'):
        cli.add_argument(name,type=Path)
    cli.add_argument('--cases',nargs='+'); cli.add_argument('--repeat',type=int,default=2)
    cli.add_argument('--protocol',type=Path,default=HERE/'protocol.json')
    modes=cli.add_mutually_exclusive_group()
    modes.add_argument('--no-ui',action='store_true',help='Use BeamNG’s no-UI mode in the isolated profile')
    modes.add_argument('--tech-no-gpu',type=Path,metavar='TECH_HOME',
                       help='Use the installed BeamNG.tech native executable without rendering, at its default physics rate')
    a=cli.parse_args()
    project_args=dict(userpath=a.profile,runs=a.output,startup_timeout=180,test_timeout=150)
    if a.tech_no_gpu:
        project=TechProject(game=a.tech_no_gpu.resolve(),**project_args)
        if not project.executable.is_file():
            cli.error(f'BeamNG.tech executable missing at {project.executable}')
        session_type=NoGpuTechSession
    else:
        project=HarnessProject(**project_args)
        session_type=DriveSession
    spec=json.loads(a.protocol.read_bytes())
    cad=json.loads(a.manifest.read_bytes())
    archive_hash=checksum(a.archive)
    if archive_hash!=spec['baseline_sha256']:raise ValueError('Unexpected baseline archive')
    processes=subprocess.check_output(['tasklist','/FI','IMAGENAME eq BeamNG*','/FO','CSV','/NH'],text=True).lower()
    if any(name in processes for name in ('beamng.drive.x64.exe','beamng.tech.x64.exe')):
        raise SystemExit('BeamNG already running')
    a.output.mkdir(parents=True,exist_ok=False)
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
    meta=dict(archive_sha256=archive_hash,manifest_sha256=checksum(a.manifest),protocol_sha256=checksum(a.protocol),
              recorder_sha256=checksum(HERE/'recorder.lua'),stations=stations,corners=mapping,rest={n:positions[n] for n in sorted(selected)})
    (a.output/'reference.json').write_text(json.dumps(meta))
    shutil.copyfile(a.protocol,a.output/'protocol.json')
    with session_type(project,'vehicle',no_ui=a.no_ui) as session:
        session.visible_for_evidence=False
        staged=session.root/'mods'/'campaign.zip';shutil.copyfile(a.archive,staged)
        if checksum(staged)!=archive_hash:raise IOError('Staging changed archive')
        lua=session.root/'mods/unpacked/vehicle_harness/lua'
        shutil.copyfile(HERE/'recorder.lua',lua/'vehicle/extensions/vehicleharness/recorder.lua')
        ge=lua/'ge/extensions/session_bridge.lua'
        course=(HERE.parent/'whoops_course.lua').read_text()
        course=course.replace('local start = job.whoops_start_y',"""local old=scenetree.findObject('cadDiagnosticWhoops')
  if old then old:delete();be:reloadCollision() end
  local start = job.whoops_start_y""")
        course=course.replace('3, 8, job.flat_control and 0 or 0.12, 30','3, 2, job.flat_control and 0 or 0.12, job.width')
        course=course.replace('road:setPosition(vec3(0, 0, ground))','road:setPosition(vec3(centerX, 0, ground))')
        course=course.replace('halfWidth, ground)','halfWidth, ground, centerX)',1).replace('halfWidth, ground) end','halfWidth, ground, job.cx) end').replace('vec3(0, y, 3)','vec3(job.cx, y, 3)')
        t=ge.read_text();ge.write_text(t.replace('  local function retire()',course+'\n  local function retire()').replace('be:setEnabled(true);be:setSimulationTimeScale(1)','prepareWhoops(job);be:setEnabled(true);be:setSimulationTimeScale(1)'))
        cases=[c for c in spec['cases'] if not a.cases or c['id'] in a.cases]
        if not cases or (a.cases and set(a.cases)!={c['id'] for c in cases}):raise ValueError('Unknown maneuver')
        first=True
        for repeat in range(1,a.repeat+1):
            for case in cases:
                if not first:session.retire()
                first=False
                folder=a.output/(case['id']+'-'+str(repeat));folder.mkdir()
                jid=uuid.uuid4().hex;out=session.control/'results'/jid;out.mkdir(parents=True)
                road=case.get('road')
                job=dict(id=jid,model=model,config=spec['config'],spawn_only=True,spawn_z=spec['spawn_z'],
                         output='/settings/vehicle_harness/results/'+jid,case=case,whoops_start_y=4.,
                         cx={'left':-.95,'right':.95}.get(road,0),width=3 if road=='both' else .7,
                         flat_control=not road,duration=case['duration']+30,names=sorted(selected))
                (folder/'parameters.json').write_text(json.dumps(job))
                try:
                    result=session.execute(job,folder,out,capture=False)
                    print(folder.name,result['status'],result.get('reason'),flush=True)
                finally:
                    session.archive_logs(folder)
                    if out.is_dir():session.archive_recording(out,folder)


if __name__=='__main__':
    main()
