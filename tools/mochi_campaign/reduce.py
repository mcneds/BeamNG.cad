"""Recover the same chassis datum, wheel travel and steering from native traces and check which wheels crossed the obstacle."""
import argparse
import json
from pathlib import Path
import numpy as np
from run import HERE
from frame_harness.vehicle_motion import rigid_fit

CORNERS=('FL','FR','RL','RR')


def reduce(folder,meta,case,datum):
    rec=json.loads((folder/'drive.json').read_bytes());end=json.loads((folder/'completion.json').read_bytes())
    course=json.loads((folder/'course.json').read_bytes())
    parameters=json.loads((folder/'parameters.json').read_bytes())
    flags=[]
    if end['status']!='completed' or end['job_id']!=rec['id'] or end['session_id']!=rec['session']:flags.append('unmatched or incomplete recording')
    if any(end['damage'].values()):flags.append('damage')
    samples=rec['rows'];names=meta['stations']
    rest=np.array([meta['rest'][n] for n in names]);t=np.array([s['t'] for s in samples])-rec['epoch']
    if np.any(np.diff(t)<=0) or max(np.diff(t))>.061:flags.append('clock')
    centers=[];rotations=[];wheelpath=[];travel=[];angles=[];forces=[];omega=[]
    rack_nodes=[meta['corners'][c]['tie_inner'] for c in ('FL','FR')]
    rack_rest=np.array([meta['rest'][n] for n in rack_nodes])
    rack_axis=rack_rest[0]-rack_rest[1]
    rack_axis/=np.linalg.norm(rack_axis)
    rack=[]
    for row in samples:
        rot,offset=rigid_fit(rest,[row['p'][n] for n in names])
        center=datum@rot+offset+row['origin']
        centers.append(center);rotations.append(rot)
        tie_ends=(np.array([row['p'][n] for n in rack_nodes])-offset)@rot.T
        rack.append((tie_ends-rack_rest)@rack_axis)
        p=[];z=[];a=[];fz=[];w=[]
        for c in CORNERS:
            ids=[meta['corners'][c][k] for k in ('axis_in','axis_out')]
            ax=np.array([row['p'][n] for n in ids])
            orig=np.array([meta['rest'][n] for n in ids])
            local=(ax-offset)@rot.T
            direction=local[1]-local[0];direction*=np.sign(orig[1,0]-orig[0,0])
            p.append(ax.mean(axis=0)+row['origin']);z.append(1000*(local[:,2]-orig[:,2]).mean())
            a.append(np.arctan2(direction[1],direction[0]));fz.append(row['wheels'][c]['normal']);w.append(row['wheels'][c]['omega'])
        wheelpath.append(p);travel.append(z);angles.append(a);forces.append(fz);omega.append(w)
    pos=np.array(centers);rot=np.array(rotations);left=rot[:,0];fwd=-rot[:,1]
    yaw=np.unwrap(np.arctan2(-fwd[:,0],fwd[:,1]));heading=np.interp(0,t,yaw)
    dx=pos[:,1]-np.interp(0,t,pos[:,1]);dy=-pos[:,0]+np.interp(0,t,pos[:,0])
    speed=np.einsum('ij,ij->i',np.gradient(pos,t,axis=0),fwd)
    channels=dict(t=t,forward_m=dx*np.cos(heading)+dy*np.sin(heading),lateral_m=-dx*np.sin(heading)+dy*np.cos(heading),
                  yaw_rad=yaw-heading,yaw_rate_deg_s=np.degrees(np.gradient(yaw,t)),speed_m_s=speed,
                  roll_deg=np.degrees(np.arcsin(left[:,2])),pitch_deg=np.degrees(np.arcsin(fwd[:,2])),
                  heave_m=pos[:,2]-np.interp(0,t,pos[:,2]))
    for field,arr in [('wheel_travel_mm',travel),('normal_load_N',forces),('omega_rad_s',omega),('steer_rad',angles)]:
        for i,c in enumerate(CORNERS):channels[c+'_'+field]=np.array(arr)[:,i]
    commands=np.array([r['input'] for r in samples])
    applied=np.array([r['applied'] for r in samples])
    for i,k in enumerate(('steer','throttle','brake')):
        channels[k]=commands[:,i];channels['applied_'+k]=applied[:,i]
    rack=np.array(rack)
    channels.update(rack_m=rack.mean(axis=1),rack_left_m=rack[:,0],rack_right_m=rack[:,1])
    expected=np.array(case['inputs'])
    for j,point in enumerate(expected):
        mask=(t>point[0]+.08)&(t<(expected[j+1,0] if j+1<len(expected) else case['duration']))
        indices=[0] if case.get('maintain') else [0,1,2]
        if not mask.any() or np.max(abs(commands[mask][:,indices]-point[1:][indices]))>.001:flags.append('control mismatch');break
    entry=float(np.interp(0,t,speed))
    if abs(entry-case['speed'])>.36:flags.append('entry speed')
    crossings={}
    if case.get('road'):
        if np.max(abs(np.array(course['ray_heights'])-[0,.06,.12,.06,0]))>.002:flags.append('course collision profile')
        for i,c in enumerate(CORNERS):
            xyz=np.array(wheelpath)[:,i]
            on=(xyz[:,1]>=4)&(xyz[:,1]<=10)
            hits=abs(xyz[on,0]-parameters['cx'])<=parameters['width']
            intended=case['road']=='both' or case['road']==('left' if c[1]=='L' else 'right')
            crossings[c]=dict(samples=int(sum(on)),on_strip=int(sum(hits)),expected=intended)
            if not len(hits) or np.any(hits!=intended) or xyz[-1,1]<10:flags.append(c+' road crossing')
    if t[-1]<case['duration']-.06:flags.append('short recording')
    return channels,dict(flags=flags,entry_speed=entry,crossings=crossings,damage=end['damage'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('native','plant','out'):p.add_argument(k,type=Path)
    args=p.parse_args();spec=json.loads((args.native/'protocol.json').read_bytes())
    meta=json.loads((args.native/'reference.json').read_bytes());a=np.load(args.plant)
    if meta['archive_sha256']!=spec['baseline_sha256'] or meta['manifest_sha256']!=a['source'][0]:raise ValueError('Mismatched plant')
    args.out.mkdir(parents=True,exist_ok=False)
    datum=a['matched'][1:4];info={}
    for c in spec['cases']:
        for run in sorted(args.native.glob(c['id']+'-*')):
            chan,info[run.name]=reduce(run,meta,c,datum)
            np.savez_compressed(args.out/(run.name+'.npz'),**chan)
    (args.out/'quality.json').write_text(json.dumps(info,indent=2))
    print('Valid recordings',sum(not v['flags'] for v in info.values()),'/',len(info))
    print({k:v['flags'] for k,v in info.items() if v['flags']})


if __name__=='__main__':
    main()
