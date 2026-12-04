"""Time-aligned, equal-family virtual agreement and numerical/coverage screens."""
import argparse
import json
from pathlib import Path
import numpy as np

if __package__:
    from .score_channels import CORNERS, channels
else:
    from score_channels import CORNERS, channels


def series(path):
    a=np.genfromtxt(path,names=True,delimiter=',')
    return {k:np.atleast_1d(a[k]) for k in a.dtype.names}

def resolved_runs(idx):
    latest={}
    for r in sorted(idx['runs'],key=lambda v:-v['dt']):
        latest[r['id'].rsplit('-',1)[0]]=r
    return latest


def compare(a,b,keys,tol):
    t=a['t'];mask=(t>=max(0,b['t'][0]))&(t<=b['t'][-1]);ts=t[mask]
    if len(ts)<2:raise ValueError('No common clock')
    result={}
    for k in keys:
        delta=a[k][mask]-np.interp(ts,b['t'],b[k]);i=np.argmax(abs(delta))
        limit=tol[k[3:] if k[:2] in CORNERS else k]
        result[k]=dict(bias=float(delta.mean()),rms=float(np.sqrt(np.mean(delta**2))),
                       peak=float(abs(delta[i])),peak_t=float(ts[i]),tolerance=limit)
    return result


def events(a,case):
    time=a['t'];m=time>=0;t=time[m];v=a['speed_m_s'][m];x=a['forward_m'][m];y=a['lateral_m'][m]
    result={'entry_speed_m_s':float(v[0]),'end_speed_m_s':float(v[-1])}
    if case=='launch':
        cross=np.flatnonzero(x>=30)
        if len(cross):
            i=cross[0];result['launch_time_s']=float(np.interp(30,x[i-1:i+1],t[i-1:i+1]))
    if case=='brake':
        for i in range(len(t)-7):
            if max(abs(v[i:i+8]))<=.3:
                result['stopping_distance_m']=float(x[i]);result['stop_t']=float(t[i]);break
    if case.startswith('circle'):
        use=t>4
        A=np.column_stack([2*x[use],2*y[use],np.ones(sum(use))])
        cx,cy,b=np.linalg.lstsq(A,x[use]**2+y[use]**2,rcond=None)[0]
        result['radius_m']=float(np.sqrt(max(0,b+cx*cx+cy*cy)))
        result['circle_fit_rms_m']=float(np.sqrt(np.mean((np.hypot(x[use]-cx,y[use]-cy)-result['radius_m'])**2)))
    if case.startswith('step'):
        yr=a['yaw_rate_deg_s'][m];flat=(t>3)&(t<4);level=np.mean(yr[flat])
        result['yaw_before_release_deg_s']=float(level)
        idx=np.where((t>=1)&(t<4)&(np.sign(level)*yr>=.9*abs(level)))[0]
        if len(idx):result['step_to_90_percent_s']=float(t[idx[0]]-1)
        result['yaw_release_1s_deg_s']=float(np.interp(5,t,yr))
    if case in ('flat','bump_left','bump_right','heave'):
        result['peak_roll_deg']=float(max(abs(a['roll_deg'][m])))
        result['peak_heave_m']=float(max(abs(a['heave_m'][m]-a['heave_m'][m][0])))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('protocol','native','predicted','out'):p.add_argument(key,type=Path)
    args=p.parse_args();spec=json.loads(args.protocol.read_bytes());tol=spec['tolerances']
    cases={c['id']:c for c in spec['cases']};idx=json.loads((args.predicted/'index.json').read_bytes())
    if args.native.is_file() or (args.native/'batch-plan.json').exists():
        if __package__:
            from .recording_batch import scorer_inputs
        else:
            from recording_batch import scorer_inputs
        quality,native=scorer_inputs(args.native if args.native.is_file() else args.native/'batch-index.json',args.protocol)
    else:
        quality=json.loads((args.native/'quality.json').read_bytes())
        native={k:dict(np.load(args.native/(k+'.npz'))) for k,q in quality.items() if not q['flags']}
    event_native={k:events(a,k.rsplit('-',1)[0]) for k,a in native.items()}
    repeat={};bycase={};pred_events={};not_reached=[];numerical={};domain={};demands={}
    for case,c in cases.items():
        pair=[a for k,a in native.items() if k.rsplit('-',1)[0]==case]
        if len(pair)==2:repeat[case]=compare(pair[0],pair[1],channels(c['family']),tol)
    selected=resolved_runs(idx)
    for name,run in selected.items():
        case=run['case'];group=run['mass']+'-'+run['tire'];family=cases[case]['family']
        if not run['usable'] or not run.get('converged',True):
            not_reached.append(name);continue
        a=series(args.predicted/(run['id']+'.csv'))
        coarser=[r for r in idx['runs'] if r['id'].rsplit('-',1)[0]==name and r['dt']>run['dt'] and r['usable']]
        if coarser:
            coarse=min(coarser,key=lambda r:r['dt'])
            numerical[name]=compare(a,series(args.predicted/(coarse['id']+'.csv')),channels(family),tol)
        ev=events(a,case);pred_events[name]=ev
        if run['tire']=='native_tire':
            contact=np.concatenate([a[c+'_normal_load_N'] for c in CORNERS]);alpha=np.concatenate([a[c+'_slip_angle_rad'] for c in CORNERS])
            slip=np.concatenate([a[c+'_slip_ratio'] for c in CORNERS]);vx=np.tile(abs(a['speed_m_s']),4)
            inside=np.ones(len(vx),dtype=bool)
            axles=np.repeat(['FL','FL','RL','RL'],len(a['t']))
            for b in idx['tire_coverage']:
                applies=(axles==b['axle']) & ((vx<6) if b['speed']==3 else (vx>3)) & ((contact<1000) if b['load']==650 else (contact>650))
                measured=abs(slip if b['axis']=='kappa' else alpha)
                inside&=~applies | (measured<=b['observed_max_abs'])
            domain[name]=dict(outside_load_fraction=float(np.mean((contact<650)|(contact>1000))),
                              outside_speed_fraction=float(np.mean((vx<3)|(vx>6))),
                              outside_pure_slip_range_fraction=float(np.mean(~inside)))
        for k,b in native.items():
            if k.rsplit('-',1)[0]!=case:continue
            if cases[case].get('maintain'):
                demands.setdefault(group,{})[k]=compare(b,a,['throttle','brake'],{'throttle':1.,'brake':1.})
            errors=compare(b,a,channels(family),tol)
            missing=[]
            for key in (['launch_time_s'] if case=='launch' else ['stopping_distance_m'] if case=='brake' else []):
                if key in event_native[k] and key in ev:
                    delta=event_native[k][key]-ev[key]
                    errors[key]=dict(rms=abs(delta),peak=abs(delta),bias=delta,peak_t=event_native[k].get('stop_t',event_native[k].get('launch_time_s')),tolerance=tol[key])
                else:missing.append(key)
            bycase.setdefault(group,{})[k]=dict(errors=errors,missing=missing)
    summary={}
    for group,records in bycase.items():
        families={};covered=0;worst=(0,None);missing=[]
        for case,c in cases.items():
            rows=[(k,r) for k,r in records.items() if k.rsplit('-',1)[0]==case]
            if len(rows)!=2:missing.append(case);continue
            mse=[]
            for k,row in rows:
                if row['missing']:missing.extend(k+': '+v for v in row['missing'])
                for channel,v in row['errors'].items():
                    mse.append((v['rms']/v['tolerance'])**2)
                    ratio=v['peak']/v['tolerance']
                    if ratio>worst[0]:worst=(ratio,dict(case=k,channel=channel,time=v['peak_t'],peak=v['peak'],tolerance=v['tolerance']))
            families.setdefault(c['family'],[]).append(float(np.mean(mse)))
            if not any(row['missing'] for _,row in rows):covered+=1
        fam={k:float(np.sqrt(np.mean(v))) for k,v in families.items()}
        suite_complete=covered==len(cases)
        summary[group]=dict(screen_rms=float(np.sqrt(np.mean(np.array(list(fam.values()))**2))),family_rms=fam,coverage=covered,
                            required=len(cases),missing=missing,worst=worst,suite_complete=suite_complete,
                            peak_screen_pass=bool(suite_complete and worst[0]<=1))
    out=dict(summary=summary,native_events=event_native,reference_events=pred_events,repeat_spread=repeat,controller_demands=demands,
             comparison=bycase,convergence=numerical,unusable=not_reached,tire_domain=domain,
             selected_traces={name:r['id'] for name,r in selected.items()})
    args.out.write_text(json.dumps(out,indent=2,allow_nan=False))
    print({k:(v['coverage'],round(v['screen_rms'],2),v['missing']) for k,v in summary.items() if 'nominal' in k or 'native_tire' in k})


if __name__=='__main__':
    main()
