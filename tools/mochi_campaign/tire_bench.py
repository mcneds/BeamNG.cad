"""Measure the installed pressure wheel on a single-wheel translated carriage."""
import argparse
import itertools
import json
from pathlib import Path
import shutil
import uuid
import zipfile

from run import HERE, DriveSession, HarnessProject, checksum
import subprocess


def fixture(root, wheel):
    # Preserve tire and hub construction. Substitute a noncontact carriage for the upright.
    cfg = wheel[-1].copy()
    for k in ('torqueArm:', 'torqueArm2:', 'torqueCoupling:'):
        cfg.pop(k, None)
    nodes = {n[0]: n[1:4] for n in root['nodes'][1:] if isinstance(n, list)}
    import math
    width = math.dist(nodes[wheel[3]], nodes[wheel[4]])
    side = 1 if nodes[wheel[3]][0] > nodes[wheel[4]][0] else -1
    points = {'out': [side*width/2, 0, 0], 'in': [-side*width/2, 0, 0],
              'back': [0, .3, .1], 'up': [0, 0, .34],
              'guideL': [.55,0,.15], 'guideR': [-.55,0,.15]}
    left,right = ('out','in') if side == 1 else ('in','out')
    return dict(slotType='main', information={'name':'Pressure wheel force carriage'},
                refNodes=[root['refNodes'][0], [right,'back',left,'up',left,right]],
                nodes=[['id','posX','posY','posZ'],dict(collision=False,selfCollision=False,nodeWeight=10),
                       *[[n,*p] for n,p in points.items()]],
                beams=[['id1:','id2:'],dict(beamSpring=2500000,beamDamp=250,beamStrength='FLT_MAX',beamDeform='FLT_MAX'),
                       *[list(p) for p in itertools.combinations(points,2)]],
                pressureWheels=[root['pressureWheels'][0],[*wheel[:3],'out','in',9999,'up',wheel[7],cfg]])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ('archive','profile','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--corners',nargs='+',default=['FL','RL'])
    cli.add_argument('--speeds',nargs='+',type=float,default=[3.,6.])
    cli.add_argument('--validation',action='store_true')
    cli.add_argument('--axial',action='store_true',help='Use prescribed hub torque to measure steady small-slip traction')
    args=cli.parse_args()
    protocol=json.loads((HERE/'protocol.json').read_text(encoding='utf-8-sig'))
    if checksum(args.archive)!=protocol['baseline_sha256']:raise ValueError('Archive mismatch')
    if 'beamng.drive.x64.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq BeamNG.drive.x64.exe','/FO','CSV','/NH'],text=True).lower():
        raise SystemExit('Existing game session is active')
    args.output.mkdir(parents=True,exist_ok=False)
    model=protocol['model']
    with zipfile.ZipFile(args.archive) as z:
        root=json.loads(z.read(f'vehicles/{model}/{model}.jbeam'))[model]
    project=HarnessProject(userpath=args.profile,runs=args.output,startup_timeout=420,test_timeout=180)
    with DriveSession(project,'vehicle',no_ui=True) as session:
        session.visible_for_evidence=False
        mod=session.root/'mods/unpacked/vehicle_harness'
        shutil.copyfile(HERE/'tire_bench.lua',mod/'lua/vehicle/extensions/vehicleharness/recorder.lua')
        conditions=[dict(load=load,alpha=a,kappa=k,kind=kind)
                    for load in (650,1000) for a,k,kind in
                    [(0,0,'free'),(0,0,'zero'),*[(0,k,'pure') for k in (-.12,-.04,-.012,.012,.04,.12)],
                     *[(a,0,'pure') for a in (-12,-8,-5,-3,-1,1,3,5,8,12)],
                     (5,-.08,'holdout'),(-5,.08,'holdout')]]
        if args.validation:
            conditions=[dict(load=load,alpha=a,kappa=k,kind=kind)
                        for load in (650,825,1000) for a,k,kind in
                        [(0,0,'free'),(-2,0,'pure'),(2,0,'pure'),(0,-.025,'pure'),(0,.025,'pure'),
                         (-4.5,.075,'holdout'),(4.5,-.075,'holdout')]]
        if args.axial:
            if args.validation:raise ValueError('Separate calibration and validation runs')
            conditions=[dict(load=load,alpha=0,kappa=0,traction=f,kind='pure' if f else 'free')
                        for load in (650,1000) for f in (0,-.25,-.55,-.85,0,.25,.55,.85)]
        for wheel in root['pressureWheels'][1:]:
            if wheel[0] not in args.corners:continue
            part='cad_tire_bench_'+wheel[0].lower()
            veh=mod/'vehicles'/part
            veh.mkdir(parents=True,exist_ok=True)
            (veh/(part+'.jbeam')).write_text(json.dumps({part:fixture(root,wheel)}))
            (veh/'base.pc').write_text(json.dumps(dict(format=2,model=part,parts={})))
        first=True
        for corner,speed in itertools.product(args.corners,args.speeds):
            if not first:session.retire()
            first=False
            folder=args.output/f'{corner}-{speed:g}';folder.mkdir()
            part='cad_tire_bench_'+corner.lower()
            jid=uuid.uuid4().hex
            output=session.control/'results'/jid;output.mkdir(parents=True)
            job=dict(id=jid,model=part,config='base.pc',spawn_only=True,spawn_z=.36,speed=speed,
                     transients=args.validation,conditions=conditions,output='/settings/vehicle_harness/results/'+jid,duration=4*len(conditions)+5)
            (folder/'setup.json').write_text(json.dumps(dict(job=job,archive_sha256=checksum(args.archive))))
            try:
                result=session.execute(job,folder,output,capture=False)
                if result['status']!='completed':raise RuntimeError(str(result))
            finally:
                session.archive_logs(folder);session.archive_recording(output,folder)


if __name__=='__main__':
    main()
