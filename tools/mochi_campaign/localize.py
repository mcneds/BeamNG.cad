"""Decompose front toe error at the same wheel travel in the paired road tests."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from run import checksum
from frame_harness.vehicle_motion import rigid_fit, hub_datum


def geometry(points,inner,tie_length,height,initial):
    h=points['hub']
    pivots=[(arm+'_ball',arm+'_inner_'+end) for arm in ('upper','lower') for end in ('front','rear')]
    lens=[np.linalg.norm(points[a]-points[b]) for a,b in pivots]
    def solve(x):
        R=Rotation.from_rotvec(x[:3])
        def posed(name):return R.apply(points[name]-h)+h+x[3:]
        return np.r_[[np.linalg.norm(posed(a)-inner[b])-d for (a,b),d in zip(pivots,lens)],
                     np.linalg.norm(posed('tie_outer')-inner['tie_inner'])-tie_length, x[5]-height]
    fit=least_squares(solve,initial,xtol=1e-10,ftol=1e-10,gtol=1e-10)
    if not fit.success or max(abs(fit.fun))>1e-5:raise ValueError('Inconsistent constraint pose')
    axis=Rotation.from_rotvec(fit.x[:3]).apply(points['hub_axis']-h);axis*=np.sign(axis[0])
    return fit.x,np.degrees(np.arctan2(axis[1],axis[0]))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('manifest','native','output'):p.add_argument(key,type=Path)
    p.add_argument('--steering',action='store_true',help='Use the final second of each sustained step steer')
    a=p.parse_args();m=json.loads(a.manifest.read_bytes());meta=json.loads((a.native/'reference.json').read_bytes())
    if checksum(a.manifest)!=meta['manifest_sha256']:raise ValueError('CAD manifest mismatch')
    stations=meta['stations'];rest=np.array([meta['rest'][n] for n in stations]);summary={}
    cases=('step_left_3','step_right_3','step_left_6','step_right_6') if a.steering else ('flat','bump_left','bump_right','heave')
    for case in cases:
        for folder in sorted(a.native.glob(case+'-*')):
            r=json.loads((folder/'drive.json').read_bytes());history={c:[] for c in ('FL','FR')}
            for row in r['rows']:
                t=row['t']-r['epoch']
                if a.steering and not 3<=t<4:continue
                rotation,offset=rigid_fit(rest,[row['p'][n] for n in stations])
                front=meta['corners']['FL'];rear=meta['corners']['RL']
                fy=(np.array(row['p'][front['axis_in']])+row['origin'])[1]
                ry=(np.array(row['p'][rear['axis_in']])+row['origin'])[1]
                if not a.steering and (fy<4 or ry>10):continue
                for c in history:
                    keys=meta['corners'][c]
                    p0={k:np.array(v) for k,v in m['template_definition']['hardpoints'][c].items()}
                    def local(n):return (np.array(row['p'][n])-offset)@rotation.T
                    delta={k:local(n)-meta['rest'][n] for k,n in keys.items()}
                    axis=[keys[k] for k in ('axis_in','axis_out')]
                    hub=hub_datum(p0['hub'],[meta['rest'][n] for n in axis],[local(n) for n in axis])
                    height=hub[2]-p0['hub'][2]
                    orient=local(axis[1])-local(axis[0]);orient*=np.sign(meta['rest'][axis[1]][0]-meta['rest'][axis[0]][0])
                    measured=np.degrees(np.arctan2(orient[1],orient[0]))
                    tie=np.linalg.norm(p0['tie_outer']-p0['tie_inner'])
                    requested=p0.copy()
                    if a.steering:
                        requested['tie_inner']=p0['tie_inner']+np.array([-.022*row['applied'][0],0.,0.])
                    nominal,aa=geometry(p0,requested,tie,height,np.zeros(6))
                    act=p0.copy();act['tie_inner']=p0['tie_inner']+np.array([delta['tie_inner'][0],0.,0.])
                    control,bb=geometry(p0,act,tie,height,nominal)
                    actual={k:p0[k]+delta[k] if k in delta else v for k,v in p0.items()}
                    moved,cc=geometry(p0,actual,tie,height,control)
                    real_tie=np.linalg.norm(actual['tie_inner']-actual['tie_outer'])
                    _,dd=geometry(p0,actual,real_tie,height,moved)
                    sample=dict(t=t,toe_deg=measured,error_command_deg=measured-aa,
                        error_rack_deg=measured-bb,error_pickups_deg=measured-cc,error_tie_length_deg=measured-dd,
                        rack_mm=delta['tie_inner'][0]*1000,tie_length_delta_mm=1000*(real_tie-tie))
                    if a.steering:
                        groups={
                            'lower_pivots': ('lower_inner_front','lower_inner_rear'),
                            'upper_pivots': ('upper_inner_front','upper_inner_rear'),
                            'transverse_rack': ('tie_inner',),
                        }
                        for label, names in groups.items():
                            one_group=act|{n:actual[n] for n in names}
                            _, corrected=geometry(p0,one_group,tie,height,control)
                            sample[label+'_toe_shift_deg']=corrected-bb
                    history[c].append(sample)
            summary[folder.name]={}
            for c,rows in history.items():
                peak=max(rows,key=lambda v:abs(v['error_command_deg']))
                rms={k:np.sqrt(np.mean([v[k]**2 for v in rows])) for k in peak if k.startswith('error_')}
                summary[folder.name][c]=dict(samples=len(rows),original_peak=peak,rms=rms,
                                            mean={k:np.mean([v[k] for v in rows]) for k in peak if k!='t'})
    a.output.write_text(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
