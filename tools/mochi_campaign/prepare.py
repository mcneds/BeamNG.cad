"""Assemble physical moments and tabulate constrained CAD suspension poses."""
import argparse
import json
from pathlib import Path
import sys
import zipfile
import numpy as np
from run import HERE, checksum
from frame_harness.vehicle_motion import Predictor

sys.path.insert(0,str(HERE.parents[1]/'beamng.cad/FramePipeline'))
from components import read_geometry

CORNERS=('FL','FR','RL','RR')


def total(rows):
    mass=sum(m for m,_,_ in rows)
    cg=sum(m*c for m,c,_ in rows)/mass
    inertia=sum(I+m*((d@d)*np.eye(3)-np.outer(d,d))
                for m,c,I in rows for d in [c-cg])
    return mass,cg,inertia


def moments(parts):
    rows=[]
    for part in parts:
        _,(m,c,I),_=read_geometry(part)
        rows.append(dict(id=part['Id'],role=part['MvpRole'],mass=m,center=c.tolist(),inertia=I.tolist()))
    return rows


def corner_mass(mechanism,rows):
    # Virtual work gives the gravitational load. Kinetic energy gives wheel-hop inertia.
    dh=1e-4
    ts=[mechanism.component_transforms(mechanism.solve(h)[0]) for h in (-dh,dh)]
    mapping=dict(upper_wishbone='upper_arm',lower_wishbone='lower_arm',upper_radius_rod='radius_upper',
                 lower_radius_rod='radius_lower',toe_link='tie',tie_rod='tie_rod',spring_damper='shock_body')
    grav=kin=0.
    for r in rows:
        role=r['role'].split('_',1)[1]
        key=mapping.get(role,role)
        if key not in ts[0]:raise ValueError((role,ts[0].keys()))
        transforms=[key] if role!='spring_damper' else ['shock_body','shock_rod']
        for name in transforms:
            d=(ts[1][name]-ts[0][name])/(2*dh)
            velocity=(d@np.r_[r['center'],1])[:3]
            w=np.array([d[2,1]-d[1,2],d[0,2]-d[2,0],d[1,0]-d[0,1]])/2
            grav+=r['mass']*velocity[2]/len(transforms)
            kin+=(r['mass']*(velocity@velocity)+w@r['inertia']@w)/len(transforms)
    return grav,kin


def prepare(a):
    m=json.loads(a.manifest.read_bytes()); spec=json.loads((HERE/'protocol.json').read_bytes())
    if checksum(a.archive)!=spec['baseline_sha256']:raise ValueError('Wrong vehicle')
    parts=json.loads(a.manifest.with_name('project.snapshot.json').read_bytes())['Components']
    rows=moments(parts) if not a.moments else json.loads(a.moments.read_bytes())
    if set(r['id'] for r in rows)!={p['Id'] for p in parts}:raise ValueError('CAD body coverage mismatch')
    cad=total([(r['mass'],np.array(r['center']),np.array(r['inertia'])) for r in rows])
    predictor=Predictor(m)
    hs=np.linspace(-.12,.12,25);rs=np.linspace(-.022,.022,9)
    grid=np.full((4,len(hs),len(rs),5),np.nan)
    native=[(n['mass_kg'],np.array(n['position']),np.zeros((3,3))) for n in m['nodes'].values()]
    params=[];wheels=m['wheels']
    with zipfile.ZipFile(a.archive) as z:
        model=spec['model'];base=f'vehicles/{model}/{model}'
        tune=json.loads(z.read(base+'__engine_tune.jbeam'))[model+'__baja_10hp']['mainEngine']
    for i,c in enumerate(CORNERS):
        w=wheels[c]; mech=predictor.mechanisms[c]
        h=np.mean([m['nodes'][n]['position'] for n in w['tire_contract']['axle_nodes']],axis=0)
        ax=np.diff([m['nodes'][n]['position'] for n in w['tire_contract']['axle_nodes']],axis=0)[0]
        ax/=np.linalg.norm(ax)
        alloc=w['mass_allocation'];contact=alloc['contact_resolution']
        spin=contact['spin_inertia_kg_m2'];trans=contact['transverse_inertia_kg_m2']
        native.append((w['wheel_mass_kg'],h,trans*np.eye(3)+(spin-trans)*np.outer(ax,ax)))
        grav,kin=corner_mass(mech,[r for r in rows if r['role'].lower().startswith(c.lower()+'_')])
        spring=w['coilover_spring'];bound=w['installed_shock_travel'];ref=spring['design_length_m']
        params.append([*h,w['motion_ratio'],w['spring_n_m'],w['damper_ns_m'],w['spring_preload_n'],
                       ref,ref-bound['min_eye_length_m'],bound['max_eye_length_m']-ref,w['brake_torque_nm'],
                       grav,kin,w['effective_unsprung_mass_kg'],alloc['cad_spin_inertia_kg_m2'],spin])
        for j,r in enumerate(rs if i<2 else [0.]):
            previous=None
            for k,d in enumerate(hs):
                try:x,p=mech.solve(d,r,previous)
                except ValueError:continue
                previous=x
                axis=p['hub_axis']-p['hub'];axis*=np.sign(axis[0])
                angle=np.arctan2(axis[1],axis[0])
                grid[i,k,j]=[*p['hub'][:2],angle,np.arctan2(axis[2],np.linalg.norm(axis[:2])),
                              np.linalg.norm(p['shock_bottom']-p['shock_top'])]
            if i>=2:grid[i]=np.repeat(grid[i,:,:1],len(rs),axis=1)
    sim=total(native)
    for actual,required in [(cad[0],m['cad_dry_mass_kg']),(sim[0],m['expected_dry_mass_kg'])]:
        if abs(actual-required)>1e-5:raise ValueError((actual,required))
    a.output.mkdir(parents=True,exist_ok=True)
    np.savez(a.output/'plant.npz',hs=hs,rs=rs,grid=grid,corners=params,
             cad=np.r_[cad[0],cad[1],cad[2].ravel()],matched=np.r_[sim[0],sim[1],sim[2].ravel()],
             engine=np.array(tune['torque'][1:]),source=np.array([checksum(a.manifest),checksum(a.archive)]))
    (a.output/'moments.json').write_text(json.dumps(rows))
    print('mass, CAD and numerical',cad[0],sim[0],'reachable poses',np.isfinite(grid[:,:,:,0]).sum(),grid[:,:,:,0].size)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('manifest','archive','output'):p.add_argument(key,type=Path)
    p.add_argument('--moments',type=Path)
    prepare(p.parse_args())
