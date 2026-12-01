"""Run open-loop reference hypotheses without reading whole-vehicle recordings."""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
import numpy as np
from dynamics import simulate, CHANNELS
from compare import channels,compare,events


TIRE_PARAMETERS = (
    'peak_friction', 'normalized_longitudinal_slope', 'normalized_lateral_slope_per_rad',
    'radial_stiffness_N_m', 'radial_damping_Ns_m', 'relaxation_length_m',
    'rolling_resistance', 'effective_rolling_radius_m', 'unloaded_radius_m',
)


def read_tire_model(path):
    """Load user-supplied cases in front, rear order using the existing tire law."""
    model = json.loads(path.read_bytes())
    if model.get('schema') != 'mochi-idealized-tire-v1' or model.get('parameter_order') != list(TIRE_PARAMETERS):
        raise ValueError('Unrecognized idealized tire model schema or parameter order')
    cases = model['cases']
    if not isinstance(cases, dict) or not cases:
        raise ValueError('The tire model must specify at least one case')
    for name, values in cases.items():
        if not re.fullmatch(r'[a-z][a-z0-9_-]*', name):
            raise ValueError(f'Invalid tire case name {name!r}')
        params = np.asarray(values, dtype=float)
        if params.shape != (2, len(TIRE_PARAMETERS)) or not np.isfinite(params).all():
            raise ValueError(f'{name} must have two finite axle parameter rows')
        if (params < 0).any() or (params[:, [0, 1, 2, 3, 5, 7, 8]] <= 0).any():
            raise ValueError(f'{name} has invalid tire coefficients or radii')
        cases[name] = params.tolist()
    return cases


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('plant',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--protocol',type=Path,default=Path(__file__).with_name('protocol.json'))
    p.add_argument('--bench-fit',type=Path);p.add_argument('--flex',type=Path)
    p.add_argument('--tire-model',type=Path,help='Add front/rear idealized cases from a versioned JSON model')
    p.add_argument('--cases',nargs='+')
    p.add_argument('--mass-cases',nargs='+',choices=['cad','matched','cad_fixed_preload'])
    p.add_argument('--tire-cases',nargs='+')
    p.add_argument('--modes',type=int,default=18)
    args=p.parse_args()
    a=np.load(args.plant);spec=json.loads(args.protocol.read_bytes())
    if a['source'][1]!=spec['baseline_sha256']:raise ValueError('Baseline mismatch')
    # Illustrative firm-ground sensitivity cases. These are neither a measured
    # ATV tire dataset nor probabilistic bounds. Axle contrast matters for yaw.
    nominal=[.85,10.,7.,90000.,150.,.18,.025,.275,.28]
    low=[.6,6.,4.,60000.,100.,.30,.045,.27,.28]
    high=[1.,16.,11.,140000.,230.,.10,.015,.279,.28]
    tire_cases={'nominal':[nominal,nominal],'front_soft':[low,high],'rear_soft':[high,low],
                'both_soft':[low,low],'both_stiff':[high,high]}
    empty=np.zeros((1,1,1,1,1));surface=empty
    if args.bench_fit:
        fit=json.loads(args.bench_fit.read_bytes());tire_cases['native_tire']=fit['parameters']
        surface=np.array(fit['table'])
    if args.tire_model:
        authored = read_tire_model(args.tire_model)
        reserved = tire_cases.keys() | {'native_tire'}
        if reserved & authored.keys():
            raise ValueError(f'Reserved tire case names: {sorted(reserved & authored.keys())}')
        tire_cases.update(authored)
    flex=np.zeros(6)
    if args.flex:
        data=json.loads(args.flex.read_bytes());b=np.array(data['cases'][-1]['load_weights'])
        last=data['cases'][-1]
        if not 1<=args.modes<=len(last['modal_compliances']):raise ValueError('Invalid mode count')
        comp=last['modal_compliances'][:args.modes];freq=last['modal_rad_s'][:args.modes]
        residual=last['static_m_per_N']-sum(comp)
        if residual<0:raise ValueError('Negative residual flexibility')
        flex=np.r_[data['warp'],b/(b@b),np.column_stack([comp+[residual],freq+[last['modal_rad_s'][-1]]]).ravel()]
    args.output.mkdir(parents=True,exist_ok=False)
    info={'tire_inputs':tire_cases,'tire_units':['peak friction','normalized axial slope','normalized lateral slope/rad',
            'radial N/m','radial Ns/m','relaxation m','rolling resistance','rolling radius m','unloaded radius m'],'runs':[],'warp':flex.tolist()}
    files=[args.plant,args.protocol,Path(__file__),Path(__file__).with_name('dynamics.py')]
    info['input_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files+[x for x in (args.flex,args.bench_fit,args.tire_model) if x]}
    if args.bench_fit:info.update(tire_coverage=fit['coverage'],tire_law_sha256=fit['law_sha256'])
    for prop in ['cad','matched','cad_fixed_preload']:
        if args.mass_cases and prop not in args.mass_cases:continue
        properties=a['matched'] if prop=='matched' else a['cad']
        corners=a['corners'].copy()
        if prop=='cad':
            # The authored preload rule balances the design mass at level ride.
            # Re-evaluate that rule for physical CAD mass. Keep fixed preload
            # as a separate one-factor mass diagnostic.
            support=np.vstack([np.ones(4),corners[:,:2].T])
            loads=np.linalg.lstsq(support,properties[0]*np.r_[1.,properties[1:3]],rcond=None)[0]
            corners[:,6]=(loads-corners[:,11])*9.81/corners[:,3]
        for tc,parameters in tire_cases.items():
            if args.tire_cases and tc not in args.tire_cases:continue
            if prop=='cad_fixed_preload' and tc not in ('native_tire','nominal'):continue
            for case in spec['cases']:
                if args.cases and case['id'] not in args.cases:continue
                previous=None
                for dt in (.001,.0005,.00025,.000125,.0000625,.00003125):
                    run=f"{prop}-{tc}-{case['id']}-{int(dt*1e6)}"
                    out,h,crossings=simulate(properties,corners,a['grid'],a['engine'],np.array(parameters),
                                   np.array(case['inputs'],float),case['speed'],case.get('maintain',False),
                                   {None:0,'left':1,'right':2,'both':3}[case.get('road')],case['duration'],dt,prop=='matched',flex,
                                   surface if tc=='native_tire' else empty,a['matched'][1:4],
                                   entry_band=case.get('entry_band_m_s',.25),entry_hold=case.get('entry_hold_s',.35))
                    correct_course=True
                    if case.get('road'):
                        for i,(inside,hits,exited) in enumerate(crossings):
                            intended=case['road']=='both' or case['road']==('left' if i%2==0 else 'right')
                            correct_course=correct_course and inside>0 and bool(exited) and hits==(inside if intended else 0)
                    passed=bool(correct_course and len(out) and np.isfinite(out).all() and h<=.120001 and out[-1,0]>=case['duration']-.041)
                    trace=dict(zip(CHANNELS,out.T));change=None
                    if passed and previous is not None:
                        tol=spec['tolerances']
                        errors=compare(trace,previous,channels(case['family']),tol)
                        change=max(v['rms']/v['tolerance'] for v in errors.values())
                        fine_ev=events(trace,case['id']);coarse_ev=events(previous,case['id'])
                        for k in ('launch_time_s','stopping_distance_m'):
                            if (k in fine_ev)!=(k in coarse_ev):change=max(change,1.)
                            if k in fine_ev and k in coarse_ev:change=max(change,abs(fine_ev[k]-coarse_ev[k])/tol[k])
                    converged=change is not None and change<=.10
                    with (args.output/(run+'.csv')).open('w',newline='') as f:
                        w=csv.writer(f);w.writerow(CHANNELS);w.writerows(out)
                    info['runs'].append(dict(id=run,case=case['id'],mass=prop,tire=tc,dt=dt,usable=passed,
                                             samples=len(out),peak_abs_travel_m=float(h),crossings=crossings.tolist(),
                                             max_refinement_change=change,converged=converged))
                    previous=trace if passed else None
                    if converged:break
    (args.output/'index.json').write_text(json.dumps(info,indent=2,allow_nan=False))
    print(sum(r['usable'] for r in info['runs']),'of',len(info['runs']),'reference traces in domain')


if __name__=='__main__':
    main()
