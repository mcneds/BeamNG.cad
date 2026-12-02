"""Bracket intact whole-vehicle landing onset with fresh gravity drops, twice."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import uuid
from run import HERE,checksum,DriveSession,HarnessProject


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('archive','manifest','profile','output'):p.add_argument(k,type=Path)
    a=p.parse_args();spec=json.loads((HERE/'protocol.json').read_bytes());manifest=json.loads(a.manifest.read_bytes())
    if checksum(a.archive)!=spec['baseline_sha256']:raise ValueError('Baseline mismatch')
    if 'beamng.drive.x64.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq BeamNG.drive.x64.exe','/FO','CSV','/NH'],text=True).lower():
        raise SystemExit('Existing game session is active')
    a.output.mkdir(parents=True,exist_ok=False);summary=[]
    profile=HarnessProject(userpath=a.profile,runs=a.output,startup_timeout=180,test_timeout=90)
    names=[n.replace(manifest['model']+'__',spec['model']+'__') for n in manifest['nodes']]
    with DriveSession(profile,'vehicle') as session:
        session.visible_for_evidence=False
        session.artifacts.stage(a.archive, 'landing.zip', spec['baseline_sha256'])
        shutil.copyfile(HERE/'onset.lua',session.root/'mods/unpacked/vehicle_harness/lua/vehicle/extensions/vehicleharness/recorder.lua')
        for h in (0,.2,.4,.65,1.,1.5,2.,3.,4.,6.):
            results=[]
            for rep in (1,2):
                if summary:session.retire()
                folder=a.output/f'{h:.2f}-{rep}';folder.mkdir()
                jid=uuid.uuid4().hex;output=session.control/'results'/jid;output.mkdir(parents=True)
                job=dict(id=jid,model=spec['model'],config=spec['config'],spawn_only=True,spawn_z=spec['spawn_z']+h,
                         names=names,output='/settings/vehicle_harness/results/'+jid,duration=5)
                try:
                    result=session.execute(job,folder,output,capture=False)
                    if result['status']!='completed':raise ValueError(result['reason'])
                finally:
                    session.archive_logs(folder);session.archive_recording(output,folder)
                r=json.loads((folder/'landing.json').read_bytes())
                tail=[s for s in r['rows'] if s['t']>=4.5]
                if not r.get('impact') or not tail:raise ValueError('Missing impact or settling trace')
                item=dict(extra_drop_m=h,repeat=rep,impact_m_s=r['impact']['speed_down'],witnesses=r['witnesses'],
                          settled=max(abs(s['vz']) for s in tail)<.1,
                          permanent_set=min(s['set'] for s in tail)>=.002,
                          min_residual_fraction=min(s['set'] for s in tail),broken=bool(r.get('first_break')),
                          first_break=r.get('first_break'),peak_pair=tail[-1]['pair'])
                summary.append(item);results.append(item)
                (a.output/'index.json').write_text(json.dumps(dict(archive_sha256=checksum(a.archive),runs=summary),indent=2))
            if all(r['broken'] for r in results):break


if __name__=='__main__':
    main()
