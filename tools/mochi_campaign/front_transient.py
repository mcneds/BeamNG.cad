"""Measure steering transients and predict held-out mixed ramps from pure load records."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from run import checksum
from frame_harness.vehicle_motion import rigid_fit


TIME = np.arange(-.1, 2.401, .005)
SIGNALS = ('toe_deg','rack_axial_mm','tie_length_mm','upper_pivot_mm',
           'housing_relative_pivots_mm','slider_off_rail_mm')


def start_case(folder):
    def read(name):
        return json.loads((folder/name).read_bytes())
    job, manifest, complete, probe = map(read,('job.json','build_manifest.json','completion.json','probe.json'))
    e=job['excitation']
    if (not e['transient'] or complete['status']!='completed' or complete['job_id']!=job['id']
        or complete['session_id']!=job['session_id'] or not probe['sources_unchanged']
        or complete['broken_torsions'] or complete['fixture_minimum_clearance_m']<.25):
        raise ValueError(f'Unusable suspended recording {folder}')
    with (folder/'vehicle.csv').open() as vehicle:
        if any(float(r['broken']) for r in csv.DictReader(vehicle)):
            raise ValueError(f'A beam broke in {folder}')
    motion=read('motion_diagnostics.json')
    controls=[r for r in motion['samples'] if r['t']>=e['settle_s']]
    if not controls or any(r['gear']!='N' or abs(r['parking_input'])>.001 or abs(r['brake_input'])>.001
        or any(abs(w['braking_torque'])>.1 for w in r['wheel_torques'].values())
        or abs(r['steering_applied']-e['steering'])>.001 for r in controls):
        raise ValueError(f'Unexpected steering or driveline state in {folder}')
    return job, manifest, probe


def stream_run(folder, expected):
    job,m,probe=start_case(folder)
    e=job['excitation'];c=e['corner']
    archives=[value for key,value in probe['source_sha256'].items() if Path(key).suffix=='.zip']
    if archives!=[expected]:raise ValueError('Transient and driving archives differ')
    sites=e['supports']; nodes=m['nodes']
    pos=lambda names: np.array([nodes[n]['position'] for n in names])
    mapping=m['wheels'][c]['hardpoint_nodes']|m['wheels'][c]['nodes']
    steering=m['steering_contract']
    rack_axis=np.array(steering['axis'])
    housing=steering['housing_nodes']
    guide=steering['rail_nodes'][steering['rail_sliders'][mapping['tie_inner']]]
    pivots=[m['wheels'][wheel]['hardpoint_nodes'][site] for wheel in ('FL','FR')
            for site in ('upper_inner_front','upper_inner_rear','lower_inner_front','lower_inner_rear')]
    original_housing,original_pivots=pos(housing),pos(pivots)
    original_inner=np.array(nodes[mapping['tie_inner']]['position'])
    levels=[i for i,(f,moment) in enumerate(e['levels']) if f or moment]
    counts={i:[] for i in levels}
    dt=e['sample_seconds'];last=0.; rotation=None
    with (folder/'wheel-load.jsonl').open() as trace:
        ident=json.loads(next(trace))
        if ident!={'job_id':job['id'],'session_id':job['session_id']}:raise ValueError('Trace identity mismatch')
        for line in trace:
            row=json.loads(line);t=row['t'];world=row['points']
            if abs(t-last-dt)>1e-6:raise ValueError('Transient sampling cadence changed')
            last=t
            targets=np.array([world[n] for n in sites])
            if rotation is None:
                rotation,offset=rigid_fit(pos(sites),targets)
                if np.max(abs(pos(sites)@rotation+offset-targets))>1e-5:
                    raise ValueError('Fixture supports do not match CAD')
                fixed=targets
            if np.max(abs(fixed-targets))>1e-5:raise ValueError('Fixture support moved')
            for i in levels:
                tau=t-e['settle_s']-i*e['block_s']
                if not -.13<=tau<=2.43:continue
                point=lambda name:(np.array(world[name])-offset)@rotation.T
                a,b=[point(mapping[n]) for n in ('axis_in','axis_out')]
                inner,outer=[point(mapping[n]) for n in ('tie_inner','tie_outer')]
                axis=(b-a)*np.sign(b[0]-a[0])
                toe=np.degrees(np.arctan2(axis[1],axis[0]))
                housing_rot,housing_shift=rigid_fit(original_housing,[point(n) for n in housing])
                pivot_rot,pivot_shift=rigid_fit(original_pivots,[point(n) for n in pivots])
                mount=(original_inner@housing_rot+housing_shift)-(original_inner@pivot_rot+pivot_shift)
                mount-=rack_axis*(mount@rack_axis)
                rack=((inner-housing_shift)@housing_rot.T-original_inner)@rack_axis
                guide_start,guide_end=[point(n) for n in guide]
                u=(guide_end-guide_start)/np.linalg.norm(guide_end-guide_start)
                slider=inner-guide_start
                slider-=u*(slider@u)
                upper=np.mean([point(mapping[n]) for n in ('upper_inner_front','upper_inner_rear')],axis=0)
                fi,fo=np.array([row['force_in'],row['force_out']])@rotation.T
                hub=a+e['fractions'][c]*(b-a)
                applied_moment=(np.cross(a-hub,fi)+np.cross(b-hub,fo))[2]
                if abs(applied_moment-row['yaw_nm'])>.01 or abs((fi+fo)[0]-row['lateral_n'])>.05:
                    raise ValueError('Measured wrench differs from commanded ramp')
                counts[i].append(np.r_[tau,toe,rack*1000,np.linalg.norm(outer-inner)*1000,upper*1000,
                                             mount*1000,slider*1000,row['lateral_n'],row['yaw_nm'],
                                             max(abs(v) for v in row['height_error_m'].values())*1000])
    # The host recorder stops before the hook's final diagnostic tick. Require
    # the whole loaded interval and the final release ramp in the hook trace.
    release_end=e['settle_s']+(levels[-1]+1)*e['block_s']+e['ramp_by_block_s'][levels[-1]+1]
    if last<release_end:
        raise ValueError('Transient trace is missing part of the last load or release')
    result={}
    for i,samples in counts.items():
        data=np.array(samples)
        aligned=np.array([np.interp(TIME,data[:,0],v) for v in data[:,1:].T])
        zero=(TIME>=-.1)&(TIME<=-.03)
        delta=aligned[:12]-np.mean(aligned[:12,zero],axis=1)[:,None]
        response=np.vstack((delta[:3],*[np.linalg.norm(delta[3+j*3:6+j*3],axis=0) for j in range(3)]))
        f,moment=e['levels'][i]
        mode='combined' if f and moment else 'force' if f else 'moment'
        u=np.clip(TIME/e['ramp_by_block_s'][i],0,1)
        applied=u*u*(3-2*u)
        if max(np.max(abs(aligned[12]-f*applied)),np.max(abs(aligned[13]-moment*applied)))>.25:
            raise ValueError('Ramp force or torque deviated from its time course')
        result[e['ramp_by_block_s'][i],mode]=dict(response=response,f=f,m=moment,
                                                 height_peak_mm=float(np.max(aligned[14,TIME>=0])))
    return result


def metrics(y,start_s=.0,stop_s=.65):
    mask=(TIME>=start_s)&(TIME<=stop_s)
    active=np.flatnonzero(mask)[np.argmax(abs(y[mask]))]
    return dict(peak=float(abs(y[active])),peak_time_s=float(TIME[active]),
                rms=float(np.sqrt(np.mean(y[mask]**2))))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('recordings','driving_meta','static_fit','output'):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    archive=json.loads(a.driving_meta.read_bytes())['archive_sha256']
    static=json.loads(a.static_fit.read_bytes())
    a.output.mkdir(parents=True,exist_ok=False)
    results=[]
    for side,curve in zip(('left','right'),static):
        histories=[stream_run(a.recordings/f'{side}-{r}',archive) for r in (1,2)]
        loads,gains=np.array(sorted([(0.,1.),*[(v['lateral_n'],v['yaw_gain_ratio']) for v in curve['training'] if v['moment_nm']==0]])).T
        for ramp in (.12,.36):
            force=histories[0][ramp,'force']; torque=histories[0][ramp,'moment']
            signal=np.clip(TIME/ramp,0,1)
            leverage=np.interp(force['f']*signal**2*(3-2*signal),loads,gains)
            simple=force['response'][0]+torque['response'][0]
            adjusted=force['response'][0]+torque['response'][0]*leverage
            for rep,h in enumerate(histories,1):
                trace=h[ramp,'combined']
                y=trace['response'][0]
                steady=float(np.mean(y[(TIME>=1.7)&(TIME<=2.4)]))
                after=np.flatnonzero((TIME>=0)&(np.sign(steady)*y>=.9*abs(steady)))
                settling=np.flatnonzero((TIME>=0)&(abs(y-steady)>max(.08,.05*abs(steady))))
                result=dict(side=side,rep=rep,ramp_s=ramp,steady_toe_deg=steady,
                    toe_90_s=float(TIME[after[0]]) if len(after) else None,
                    last_outside_settling_band_s=float(TIME[settling[-1]]) if len(settling) else 0.,
                    toe_overshoot_deg=float(max(0,np.max(np.sign(steady)*(y-steady)))),
                    fixture_height_max_mm=trace['height_peak_mm'],
                    dynamic_error_sum_deg=metrics(simple-y),dynamic_error_geometry_deg=metrics(adjusted-y),
                    settled_geometry_error_deg=metrics(adjusted-y,1.7,2.4),
                    signal_peaks={name:metrics(samples) for name,samples in zip(SIGNALS,trace['response'])})
                results.append(result)
                np.savez_compressed(a.output/f'{side}-{rep}-{ramp:.2f}.npz',time=TIME,
                                    response=trace['response'],simple_toe=simple,geometry_toe=adjusted,
                                    pure_force_toe=force['response'][0],pure_torque_toe=torque['response'][0])
    (a.output/'comparison.json').write_text(json.dumps(dict(archive_sha256=archive,
        static_fit_sha256=checksum(a.static_fit),results=results),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
