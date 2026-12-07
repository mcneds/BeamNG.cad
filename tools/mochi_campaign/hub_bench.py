"""Compare native and CAD hub load versus travel with no road or gravity."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import numpy as np
from run import HERE,checksum,DriveSession,HarnessProject
from frame_harness.vehicle_motion import rigid_fit


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('archive','manifest','plant','native_meta','profile','out'):p.add_argument(key,type=Path)
    p.add_argument('--archive-sha256',help='Expected checksum for an isolated candidate using the same CAD geometry')
    p.add_argument('--repeat',type=int,choices=(1,2),default=2)
    a=p.parse_args();spec=json.loads((HERE/'protocol.json').read_bytes())
    archive_hash=checksum(a.archive)
    if archive_hash!=(a.archive_sha256 or spec['baseline_sha256']):raise ValueError('Archive mismatch')
    if 'beamng.drive.x64.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq BeamNG.drive.x64.exe','/FO','CSV','/NH'],text=True).lower():
        raise SystemExit('Existing game session is active')
    m=json.loads(a.manifest.read_bytes());meta=json.loads(a.native_meta.read_bytes());plant=np.load(a.plant)
    if checksum(a.manifest)!=meta['manifest_sha256'] or spec['baseline_sha256']!=meta['archive_sha256']:raise ValueError('Input mismatch')
    cs=('FL','FR','RL','RR');ref=meta['rest'];stations=meta['stations']
    axes=[[meta['corners'][c][s] for s in ('axis_in','axis_out')] for c in cs]
    x=np.array([ref[n] for n in stations]);B=np.vstack([np.ones(len(stations)),x[:,0],x[:,1]])
    weight=np.array([np.linalg.lstsq(B,np.r_[1,np.mean([ref[n] for n in pair],axis=0)[:2]],rcond=None)[0] for pair in axes])
    if np.max(abs(weight@B.T-np.array([np.r_[1,np.mean([ref[n] for n in pair],axis=0)[:2]] for pair in axes])))>1e-7:raise ValueError('Unbalanced carriage')
    baseline=np.array([m['wheels'][c]['motion_ratio']*m['wheels'][c]['spring_preload_n'] for c in cs])
    increments=[[0]*4,[125,0,0,0],[-125,0,0,0],[0]*4,[0,0,125,0],[0,0,-125,0],
                [0]*4,[0,0,0,125],[0,0,0,-125],[180]*4,[0]*4]
    loads=[baseline+d for d in increments]
    pickup_names={name for corner in cs for name in meta['corners'][corner].values()}
    a.out.mkdir(parents=True,exist_ok=False);summary=[]
    with DriveSession(HarnessProject(userpath=a.profile,runs=a.out,startup_timeout=420,test_timeout=120),'vehicle',no_ui=True) as session:
        session.visible_for_evidence=False
        session.artifacts.stage(a.archive, 'hubcar.zip', archive_hash)
        mod=session.root/'mods/unpacked/vehicle_harness/lua'
        shutil.copyfile(HERE/'hub_bench.lua',mod/'vehicle/extensions/vehicleharness/recorder.lua')
        bridge=mod/'ge/extensions/session_bridge.lua';src=bridge.read_text()
        anchor='be:setEnabled(true);be:setSimulationTimeScale(1)';assert src.count(anchor)==1
        bridge.write_text(src.replace(anchor,'core_environment.setGravity(0);'+anchor))
        for rep in range(1,a.repeat+1):
            if rep>1:session.retire()
            folder=a.out/str(rep);folder.mkdir();jid=uuid.uuid4().hex;output=session.control/'results'/jid;output.mkdir(parents=True)
            job=dict(id=jid,model=spec['model'],config=spec['config'],spawn_only=True,spawn_z=20,duration=len(loads)*4+1,
                     stations=stations,axes=axes,weights=weight.tolist(),loads=[v.tolist() for v in loads],
                     names=sorted(set(stations)|pickup_names),archive_sha256=archive_hash,
                     output='/settings/vehicle_harness/results/'+jid)
            (folder/'setup.json').write_text(json.dumps(job))
            try:
                state=session.execute(job,folder,output,capture=False)
                if state['status']!='completed':raise ValueError(state['reason'])
            finally:
                session.archive_logs(folder);session.archive_recording(output,folder)
            trace=json.loads((folder/'hubs.json').read_bytes())
            if len(trace['plateaus'])!=len(loads):
                raise ValueError('Incomplete hub plateaus')
            for level,plateau in enumerate(trace['plateaus'],start=1):
                brakes={corner:float(plateau['drive'][corner][1]) for corner in cs}
                if plateau['gearbox']!='neutral' or any(abs(torque)>.1 for torque in brakes.values()):
                    raise ValueError(f"Hub fixture plateau {level} requires neutral and released brakes. "
                                     f"Gearbox {plateau['gearbox']}, brake torques {brakes}")
            rows=trace['rows']
            for j,l in enumerate(loads):
                records=[]
                for row in rows:
                    if row['level']!=j+1 or row['t']%4<3.:continue
                    rot,offset=rigid_fit(x,[row['p'][n] for n in stations])
                    records.append([np.mean([((np.array(row['p'][n])-offset)@rot.T)[2]-ref[n][2] for n in pair]) for pair in axes])
                    if row['contact']>1 or row['broken'] or row['altitude']<5:raise ValueError('Invalid airborne equilibrium rig')
                values=np.array(records);nominal=[]
                for i in range(4):
                    h=np.linspace(-.1199,.1199,1601);s=plant['corners'][i]
                    lengths=plant['grid'][i,:,4,4];shock=np.interp(h,plant['hs'],lengths)
                    ratio=-np.interp(h,plant['hs'],np.gradient(lengths,plant['hs']))
                    compression=s[7]-shock;spring=s[6]+s[4]*compression+150000*(np.maximum(compression-s[8],0)+np.minimum(compression+s[9],0))
                    force=ratio*spring
                    cross=np.where(np.diff(np.sign(force-l[i]))!=0)[0]
                    if not len(cross):raise ValueError('Static target outside geometry table')
                    k=min(cross,key=lambda q:abs(h[q]));nominal.append(float(np.interp(l[i],force[k:k+2],h[k:k+2])))
                drivetrain=trace['plateaus'][j]
                summary.append(dict(repeat=rep,level=j+1,loads_N=l.tolist(),measured_mm=(1000*values.mean(axis=0)).tolist(),
                                    variation_mm=(1000*np.ptp(values,axis=0)).tolist(),reference_mm=(1000*np.array(nominal)).tolist(),
                                    gearbox=drivetrain['gearbox'],
                                    max_brake_torque_Nm=max(abs(drive[1]) for drive in drivetrain['drive'].values())))
            (a.out/'comparison.json').write_text(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
