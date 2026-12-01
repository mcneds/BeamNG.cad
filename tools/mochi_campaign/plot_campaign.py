"""Plot paired native traces, the independent CAD baseline, and tire sensitivity."""
import argparse
import json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from compare import series,resolved_runs


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('native','predicted','out'):p.add_argument(k,type=Path)
    a=p.parse_args();fig,axs=plt.subplots(2,2,figsize=(10,6.2))
    panels=[('step_left_6','yaw_rate_deg_s','Steer, then release at 6 m/s','Yaw rate (deg/s)'),
            ('bump_left','FL_wheel_travel_mm','Two left-wheel bumps','Front-left travel (mm)'),
            ('launch','forward_m','10 hp launch from rest','Distance (m)'),
            ('brake_turn','speed_m_s','Held-out turning and braking','Speed (m/s)')]
    selected=resolved_runs(json.loads((a.predicted/'index.json').read_bytes()))
    for ax,(case,key,title,unit) in zip(axs.flat,panels):
        def load(tire):
            r=selected[f'matched-{tire}-{case}']
            if not r.get('converged',True):return None
            return series(a.predicted/(r['id']+'.csv'))
        ideal=load('nominal');bench=load('native_tire');t=ideal['t']
        variants=np.array([np.interp(t,s['t'],s[key]) for s in (load(k) for k in ('front_soft','rear_soft','both_soft','both_stiff','nominal')) if s is not None])
        ax.fill_between(t,np.min(variants,axis=0),np.max(variants,axis=0),color='#b6cde1',alpha=.7,label='Tire sensitivity cases')
        for i in (1,2):
            b=np.load(a.native/f'{case}-{i}.npz');mask=b['t']>=0
            ax.plot(b['t'][mask],b[key][mask],color='#20232b',lw=1.,alpha=.85,label='BeamNG, two runs' if i==1 else None)
        ax.plot(t,ideal[key],color='#2066a0',lw=1.5,label='Reference, assumed tire')
        if bench is not None:ax.plot(bench['t'],bench[key],color='#bb5223',ls='--',lw=1.5,label='Reference, carriage tire')
        ax.set(title=title,xlabel='Time from maneuver entry (s)',ylabel=unit,xlim=(0,t[-1]))
        ax.grid(alpha=.2)
    handles,labels=axs[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='lower center',ncol=4,frameon=False,fontsize=8)
    fig.suptitle('Mochi driving response · matched 342.80 kg simulation mass')
    fig.tight_layout(rect=(0,.06,1,.97));fig.savefig(a.out,dpi=155);plt.close(fig)


if __name__=='__main__':
    main()
