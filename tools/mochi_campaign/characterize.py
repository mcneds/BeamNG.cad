"""Identify native tire curves from pure slip. Reserve every mixed-slip record."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from dynamics import table_forces


def read(path):
    return json.loads((path/'tire.json').read_bytes())['windows']

def calibration_rows(paths,corner,speed):
    rows=[]
    for path in paths:
        run=json.loads((path/f'{corner}-{speed}'/'tire.json').read_bytes())
        for ix,r in enumerate(run['windows'],1):
            spin=[s[4] for s in run['samples'] if s[1]==ix and 2<s[0]%4<3.96]
            r['spin_slip_std']=np.std(spin)*r['rolling_radius']/speed
            rows.append(r)
    return rows


def curve(rows,axis,component,minimum):
    # Fold signs to obtain a symmetric tire law. Preserve signed raw observations.
    bins={}
    for r in rows:
        d=r['condition'];key=('torque',abs(d['traction'])) if 'traction' in d else ('slip',abs(d[axis]))
        bins.setdefault(key,[]).append([abs(r[axis]),abs(r[component])/r['fz']])
    if len(bins)<minimum:raise ValueError('Insufficient distinct steady pure-slip levels')
    x,y=np.array(sorted([np.mean(v,axis=0).tolist() for v in bins.values()])).T
    if axis=='alpha':x=np.radians(x)
    return np.r_[0.,x],np.r_[0.,y]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('sweep','independent','out'):p.add_argument(key,type=Path)
    p.add_argument('--calibration-only',action='store_true',help='Freeze the pure-axis law before validation recordings arrive')
    p.add_argument('--axial',type=Path,help='Additional prescribed torque experiments')
    args=p.parse_args();args.out.mkdir(parents=True,exist_ok=False)
    limits=json.loads(Path(__file__).with_name('tire_protocol.json').read_bytes())
    table=np.zeros((2,2,2,5,61));params=[];test=[];tracking=[];radial=[];eligibility=[];coverage=[]
    folders=[args.sweep]+([args.axial] if args.axial else [])
    for i,c in enumerate(('FL','RL')):
        vertical=[];roll=[];resistance=[]
        for s,v in enumerate((3,6)):
            rows=calibration_rows(folders,c,v)
            for l,load in enumerate((650,1000)):
                group=[r for r in rows if r['condition']['load']==load]
                free=next(r for r in group if r['condition']['kind']=='free')
                table[i,s,l,4,:]=free['rolling_radius']
                vertical.append([free['hub_height'],free['fz']]);roll.append(free['rolling_radius'])
                resistance.append(-free['fx']/free['fz'])
                pure=[]
                for r in rows:
                    d=r['condition']
                    if d['kind']!='pure' or d['load']!=load:continue
                    if 'traction' not in d:
                        tracking.append([abs(r['alpha']-d['alpha']),abs(r['kappa']-d['kappa']),abs(r['fz']-load),abs(r['speed']-v)])
                    jitter=r['spin_slip_std']
                    axial=d['alpha']==0
                    direction=(r['kappa']*r['fx']>0 if axial else r['alpha']*r['fy']<0)
                    cross=abs(r['fy'] if axial else r['fx'])/load
                    cross_limit=limits['max_cross_force_fraction_longitudinal' if axial else 'max_cross_force_fraction_lateral']
                    ok=bool(abs(r['fz']-load)<limits['max_load_fraction_error']*load and jitter<limits['max_steady_spin_slip_std']
                            and direction and cross<cross_limit and abs(r['heading_error_deg'])<limits['max_abs_heading_error_deg']
                            and abs(r['camber_deg'])<limits['max_abs_camber_deg'])
                    eligibility.append(dict(axle=c,speed=v,condition=d,eligible=ok,spin_slip_std=jitter,
                                            cross_force_fraction=cross,direction_consistent=direction))
                    if ok:pure.append(r)
                for axis,force,n,other,limit in [('kappa','fx',0,'alpha',.12),('alpha','fy',2,'kappa',np.radians(12))]:
                    points=[r for r in pure if r['condition'][other]==0 and (n==0 or 'traction' not in r['condition'])]
                    xx,yy=curve(points,axis,force,limits['minimum_accepted_levels_per_pure_axis'])
                    coverage.append(dict(axle=c,speed=v,load=load,axis=axis,observed_max_abs=float(xx[-1]),levels=len(xx)-1))
                    t=table[i,s,l]
                    t[n]=np.linspace(0,limit,61);t[n+1]=np.interp(t[n],xx,yy)
                test.extend((i,v,r,'combined') for r in group if r['condition']['kind']=='holdout')
        h,f=np.array(vertical).T
        slope,zero=np.polyfit(f,h,1);stiff=-1/slope
        if not 0<stiff<1e6:raise ValueError('Invalid radial stiffness')
        params.append([.85,10.,7.,stiff,150.,.18,np.mean(resistance),np.mean(roll),zero])
        radial.append(dict(corner=c,stiffness_N_m=stiff,unloaded_intercept_m=zero,rolling_radius_m=np.mean(roll)))
        if not args.calibration_only:
            validation=args.independent/f'{c}-4'
            test.extend((i,4.,r,'unseen_speed') for r in read(validation) if r['condition']['kind'] in ('pure','holdout'))
    transient_checks=[]
    if not args.calibration_only:
        for i,c in enumerate(('FL','RL')):
            rec=json.loads((args.independent/f'{c}-4'/'tire.json').read_bytes())
            k=angle=last=0.;residual=[]
            for t,level,vx,vy,omega,z,fx,fy,n in rec['transients']:
                window=rec['windows'][int(level)-1];dt=t-last;last=t
                # Integrate the provisional 0.18 m relaxation law using the
                # achieved rig motion. The independent drive never uses these traces.
                speed=max(abs(vx),.05);mix=1-np.exp(-speed*dt/.18)
                k+=mix*((omega*window['rolling_radius']-vx)/speed-k)
                angle+=mix*(vy/speed-angle)
                if .10<t%4<1. and window['condition']['kind']!='free' and n>100:
                    ex,ey=table_forces(table,i,speed,n,k,np.arctan(angle))
                    residual.append([(ex-fx)/n,(ey-fy)/n])
            if not residual:raise ValueError('Missing transient validation windows')
            transient_checks.append(dict(axle=c,samples=len(residual),rms_over_load=np.sqrt(np.mean(np.square(residual),axis=0)).tolist()))
    checks=[]
    for i,v,r,label in test:
        fx,fy=table_forces(table,i,v,r['fz'],r['kappa'],np.radians(r['alpha']))
        checks.append(dict(axle=('front','rear')[i],speed=v,kind=label,condition=r['condition'],fz=r['fz'],
                           error_fx_N=fx-r['fx'],error_fy_N=fy-r['fy'],fx=fx,fy=fy,measured_fx=r['fx'],measured_fy=r['fy']))
    law_sha256=hashlib.sha256(np.asarray(params,dtype='<f8').tobytes()+table.astype('<f8').tobytes()).hexdigest()
    screens=[]
    for axle,kind in sorted(set((r['axle'],r['kind']) for r in checks)):
        group=[r for r in checks if (r['axle'],r['kind'])==(axle,kind)]
        err=np.array([[r[k]/r['fz'] for k in ('error_fx_N','error_fy_N')] for r in group])
        mean=np.sqrt(np.mean(err**2,axis=0))
        screens.append(dict(axle=axle,kind=kind,rms_over_load=mean.tolist(),passed=bool(max(mean)<=limits['heldout_force_rms_over_vertical_load_limit'])))
    result=dict(parameters=params,table=table.tolist(),law_sha256=law_sha256,radial=radial,checks=checks,eligibility=eligibility,coverage=coverage,
                validation_screens=screens,transient_checks=transient_checks,limits=limits,
                tracking_max=np.max(tracking,axis=0).tolist(),tracking_95=np.percentile(tracking,95,axis=0).tolist(),
                fixed_assumptions={'radial_damping_Ns_m':150,'relaxation_m':.18,'camber_deg':0,'pressure_psi':12,
                                   'combined_longitudinal_attenuation_per_rad':13,'combined_lateral_attenuation_per_slip':22})
    (args.out/'fit.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(9.2,4.3))
    for s,v in enumerate((3,6)):
        rows=calibration_rows(folders,'FL',v)
        for l,load in enumerate((650,1000)):
            t=table[0,s,l];color=('tab:blue','tab:orange')[l];style=('-','--')[s]
            for ax,axis,scale,k in [(axes[0],'alpha',180/np.pi,2),(axes[1],'kappa',100,0)]:
                extent=next(row['observed_max_abs'] for row in coverage if row['axle']=='FL' and row['speed']==v
                            and row['load']==load and row['axis']==axis)
                accepted=t[k]<=extent
                ax.plot(t[k][accepted]*scale,t[k+1][accepted],style,color=color,label=f'{load} N, {v} m/s')
            valid=[item['condition'] for item in eligibility if item['axle']=='FL' and item['speed']==v and item['eligible']]
            pure=[r for r in rows if r['condition'] in valid and r['condition']['load']==load]
            for ax,key,component,other,scale in [(axes[0],'alpha','fy','kappa',1),(axes[1],'kappa','fx','alpha',100)]:
                pts=[r for r in pure if r['condition'][other]==0 and (key=='kappa' or 'traction' not in r['condition'])]
                ax.scatter([abs(r[key])*scale for r in pts],[abs(r[component])/r['fz'] for r in pts],color=color,s=9,alpha=.65)
    axes[0].set(xlabel='Absolute slip angle (degrees)',ylabel='Lateral force / vertical load')
    axes[1].set(xlabel='Absolute longitudinal slip (%)',ylabel='Longitudinal force / vertical load')
    for ax in axes:ax.grid(alpha=.2);ax.set_ylim(bottom=0)
    axes[0].legend(frameon=False,fontsize=8);fig.suptitle('Mochi front pressure wheel on Small Grid · 12 psi, nominal zero camber')
    fig.tight_layout();fig.savefig(args.out/'native-tire-forces.png',dpi=165);plt.close(fig)
    print(radial,'tracking 95th',result['tracking_95'])


if __name__=='__main__':
    main()
