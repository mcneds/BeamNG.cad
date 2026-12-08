"""Find first distortions in one probe-panel-pull --trace-window recording.

The angular indicator is the mass-normalized isolated rest-law tangent evaluated
on the recorded geometry. It is diagnostic, and omits coupled/geometric terms.
"""
import argparse
import json
from pathlib import Path

import numpy as np


def hinge_geometry(xyz):
    a,b,c,d = (xyz[...,i,:] for i in range(4))
    axis = c-b
    length = np.linalg.norm(axis,axis=-1)
    if np.any(length<=1e-12):
        raise ValueError('Coincident hinge axis endpoints in recording')
    e = axis/length[...,None]
    u,v = a-b,d-b
    along_a = (u*e).sum(axis=-1)
    along_d = (v*e).sum(axis=-1)
    u = u-along_a[...,None]*e
    v = v-along_d[...,None]*e
    left,right = np.linalg.norm(u,axis=-1),np.linalg.norm(v,axis=-1)
    # The gradient norm tends to infinity as either torque arm collapses.
    ga = -np.cross(e,u)/np.maximum(left**2,1e-30)[...,None]
    gd = np.cross(e,v)/np.maximum(right**2,1e-30)[...,None]
    ta,td = (along_a/length)[...,None],(along_d/length)[...,None]
    gb = (ta-1)*ga+(td-1)*gd
    gc = -ta*ga-td*gd
    angle = np.arctan2(np.sum(e*np.cross(u,v),axis=-1),np.sum(u*v,axis=-1))
    return np.stack((ga,gb,gc,gd),axis=-2),np.stack((left,right),axis=-1),angle


def panel_motion(positions, velocities, masses, reference, times):
    """Separate a panel's translation and rotation from actual shape and velocity changes."""
    if not np.isfinite(masses).all() or np.any(masses <= 0):
        raise ValueError('Panel motion requires positive finite node masses')
    weights = masses / masses.sum()

    def centered(frames):
        center = np.einsum('n,...ni->...i', weights, frames)
        return frames - center[...,None,:]

    def residual(before, after):
        covariance = (np.swapaxes(before, -1, -2) * weights) @ after
        u, _, vh = np.linalg.svd(covariance)
        u[:, :, -1] *= np.sign(np.linalg.det(u @ vh))[:, None]
        return np.linalg.norm(after - before @ (u @ vh), axis=2)

    rest = centered(reference)
    offset = centered(positions)
    distortion = residual(rest, offset)
    # Positions include the entire native step. A fast rigid rotation over one
    # step traces a chord, whereas instantaneous angular velocity is tangent.
    step_speed = residual(offset[:-1], offset[1:]) / np.diff(times)[:,None]

    relative = centered(velocities)
    second_moment = np.einsum('n,tni,tnj->tij', weights, offset, offset)
    inertia = np.trace(second_moment, axis1=1, axis2=2)[:,None,None] * np.eye(3) - second_moment
    angular_momentum = np.einsum('n,tni->ti', weights, np.cross(offset, relative))
    # A collinear trace can measure rotation only about its transverse axes.
    omega = (np.linalg.pinv(inertia, hermitian=True) @ angular_momentum[:, :, None])[:, :, 0]
    deformation_speed = np.linalg.norm(relative - np.cross(omega[:, None, :], offset), axis=2)
    frame, node = np.unravel_index(deformation_speed.argmax(), deformation_speed.shape)
    return dict(max_shape_change_m=float(distortion.max()),
                max_step_shape_change_speed_m_s=float(step_speed.max()),
                max_nonrigid_speed_m_s=float(deformation_speed[frame, node]),
                peak_nonrigid_speed_time_s=float(times[frame]))


def analyze(directory):
    topo = json.loads((directory/'panel-trace-topology.json').read_bytes())
    nodes = topo['nodes']
    count = len(nodes)
    idx = {n['name']:i for i,n in enumerate(nodes)}
    mass = np.array([n['mass_kg'] for n in nodes])
    initial = np.array([n['rest_xyz_m'] for n in nodes])
    raw = np.loadtxt(directory/'panel-trace.csv',delimiter=',',skiprows=1,ndmin=2)
    if len(raw)%count or len(raw)<2*count or not np.all(np.isfinite(raw)):
        raise ValueError('Missing, incomplete or nonfinite trace frame')
    raw=raw.reshape(-1,count,8)
    times=raw[:,0,0]
    if np.any(raw[:,:,1]!=np.arange(count)) or np.any(raw[:,:,0]!=times[:,None]) or np.any(np.diff(times)<=0):
        raise ValueError('Invalid trace clock or node indices')
    dt=float(np.median(np.diff(times)))
    if not np.allclose(np.diff(times),dt,rtol=.01,atol=1e-8):
        raise ValueError('Trace has missing physics steps')
    pos,vel=raw[:,:,2:5],raw[:,:,5:8]
    beams=topo['beams']
    edges=np.array([[idx[n] for n in b['nodes']] for b in beams])
    rest=np.linalg.norm(initial[edges[:,0]]-initial[edges[:,1]],axis=1)
    strain=np.linalg.norm(pos[:,edges[:,0]]-pos[:,edges[:,1]],axis=2)/rest-1
    dspeed=np.linalg.norm(vel-vel[:,[n['parent'] for n in nodes]].mean(axis=1)[:,None],axis=2)
    inside=np.flatnonzero([not b['fastener'] for b in beams])
    outside=np.flatnonzero([b['fastener'] for b in beams])
    pairs=[(idx[c['nodes'][0]],idx[c['nodes'][1]]) for c in topo.get('couplers',[])]
    point_separation=None
    if pairs:
        parents,children=np.asarray(pairs).T
        point_separation=np.linalg.norm(pos[:,parents]-pos[:,children],axis=2).max(axis=1)
    internal_peak=np.max(abs(strain[:,inside]),axis=1)
    report={'start_s':float(times[0]),'last_s':float(times[-1]),'samples':len(times),'step_s':dt,
            'indicator':'Isolated angular linearized step at recorded geometry; coupled/preload tangent omitted',
            'hinge_events':[],'beam_events':[]}
    members=np.array([not n['parent'] for n in nodes])
    report['panel_motion']=panel_motion(pos[:,members],vel[:,members],mass[members],initial[members],times)
    def first(mask):
        hit=np.flatnonzero(mask)
        return int(hit[0]) if len(hit) else None
    if topo['hinges']:
        bars=np.array([[idx[n] for n in h['nodes']] for h in topo['hinges']])
        weights=np.array([dt*dt*h['spring']+2*dt*h['damping'] for h in topo['hinges']])
        grad,arms,angle=hinge_geometry(pos[:,bars])
        g0,arms0,a0=hinge_geometry(initial[bars])
        step=weights*np.sum(grad*grad/mass[bars,None],axis=(-2,-1))
        rest_step=weights*np.sum(g0*g0/mass[bars,None],axis=(-2,-1))
        ratios=np.min(arms/arms0,axis=2)
        def hinge_at(t,h):
            delta=float(np.degrees(np.arctan2(np.sin(angle[t,h]-a0[h]),np.cos(angle[t,h]-a0[h]))))
            return dict(time_s=float(times[t]),index=int(h),nodes=topo['hinges'][h]['nodes'],
                        rest_arms_mm=(1000*arms0[h]).tolist(),arms_mm=(1000*arms[t,h]).tolist(),
                        rest_indicator=float(rest_step[h]),indicator=float(step[t,h]),angle_change_deg=delta,
                        max_internal_strain=float(internal_peak[t]))
        for level in (2.5,4.,8.,16.,64.,256.):
            t=first(step.max(axis=1)>level)
            if t is not None:report['hinge_events'].append(dict(threshold=level,**hinge_at(t,np.argmax(step[t]))))
        for ratio in (.5,.1,.01):
            t=first(ratios.min(axis=1)<ratio)
            if t is not None:report['hinge_events'].append(dict(arm_fraction_below=ratio,**hinge_at(t,np.argmin(ratios[t]))))
        t,h=np.unravel_index(np.argmax(step),step.shape)
        report['worst_hinge']=hinge_at(t,h)
    for level in (.25,.5,1.,2.,5.,10.):
        t=first(internal_peak>level)
        if t is None:continue
        b=inside[np.argmax(abs(strain[t,inside]))]
        event=dict(threshold=level,time_s=float(times[t]),index=int(b),nodes=beams[b]['nodes'],
                   rest_length_mm=float(1000*rest[b]),strain=float(strain[t,b]),
                   max_mount_strain=float(np.max(abs(strain[t,outside]))) if outside.size else None,
                   max_relative_speed_m_s=float(dspeed[t].max()))
        if point_separation is not None:
            event['max_coupler_separation_m']=float(point_separation[t])
        report['beam_events'].append(event)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',type=Path,help='Directory containing panel-trace.csv and panel-trace-topology.json')
    parser.add_argument('--output',type=Path,help='Write JSON to this file; defaults to stdout')
    args=parser.parse_args()
    report=json.dumps(analyze(args.case),indent=2,allow_nan=False)
    if args.output:args.output.write_text(report+'\n',encoding='utf-8')
    else:print(report)
