"""Trace the front frame's load path in CAD and the sealed BeamNG spring graph."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import null_space
from scipy.sparse import bmat, csc_matrix, lil_matrix
from scipy.sparse.linalg import splu

from frame_load_path import edge, stiffness, table
from frame_port_compare import cad_frame, cad_port_maps, relative
from frame_harness.member_stiffness import rigid_map
from frame_harness.torsion import gradient
from run import checksum


def elastic_work(matrix, u, loads):
    energy=np.sum(u*(matrix@u),axis=0)
    applied=np.sum(u*loads,axis=0)
    if np.any(applied<=0) or not np.allclose(energy,applied,rtol=1e-6):
        raise ValueError('Elastic work and applied work differ')
    return applied


def cad_trace(frame, setup, stages, span_mapping):
    ports=cad_port_maps(frame,setup['rest'],span_mapping)
    matrix=csc_matrix(frame['matrix'])
    pins=csc_matrix(np.vstack([ports[n] for n in setup['supports']]))
    loads=np.column_stack([sum(ports[n].T@v for n,v in l['forces'].items()) for l in stages])
    result=splu(bmat([[matrix,pins.T],[pins,None]],format='csc')).solve(
        np.vstack([loads,np.zeros((pins.shape[0],loads.shape[1]))]))
    u=result[:matrix.shape[0]]
    if np.max(abs(pins@u))>1e-9 or np.max(abs((matrix@u+pins.T@result[matrix.shape[0]:])-loads))>1e-3:
        raise ValueError('CAD frame reactions failed equilibrium')
    applied=elastic_work(matrix,u,loads)
    components=np.zeros((len(stages),4))
    members={}
    spans=[]
    for e in frame['elements']:
        local=e['transform']@u[e['dofs']]
        f=e['local']@local
        axial=local[0]*f[0]+local[6]*f[6]
        twist=local[3]*f[3]+local[9]*f[9]
        total=np.sum(local*f,axis=0)
        y=frame['positions'][[e['a'],e['b']],1]
        shares=total/applied
        components[:,:3]+=np.column_stack([axial,twist,total-axial-twist])/applied[:,None]
        members.setdefault(e['member'],np.zeros(len(stages)))[:] += shares
        spans.append(dict(member=e['member'], endpoints_m=frame['positions'][[e['a'],e['b']]].tolist(),
                          work_fraction=shares.tolist(), transverse_work_fraction=((total-axial-twist)/applied).tolist()))
    components[:,3]=1-components[:,:3].sum(axis=1)
    if np.min(components)<-1e-6:
        raise ValueError('CAD work decomposition produced a negative share')
    return dict(force_weighted_displacement_mm=(4*applied).tolist(), work_fractions=dict(
        zip(('axial','twist','bending_and_shear','welded_sheets'),components.T.tolist())),
        member_work_fraction={n:v.tolist() for n,v in members.items()},spans=spans)


def rigid_reduction(positions, fixed, groups):
    """Allow each diagnostic group only its rigid motions compatible with the pins."""
    n=len(positions)
    r=lil_matrix((3*n,3*n))
    cursor=0
    taken=set()
    for group in groups:
        if taken.intersection(group):
            raise ValueError('Rigid test groups overlap')
        taken.update(group)
        p=positions[group]-positions[group].mean(axis=0)
        basis=rigid_map(p)
        dofs=np.array(group)[:,None]*3+np.arange(3)
        pinned=np.isin(group,list(fixed))
        if pinned.any():
            basis=basis@null_space(basis[np.repeat(pinned,3)])
        width=basis.shape[1]
        r[dofs.ravel(),cursor:cursor+width]=basis
        cursor+=width
    free=sorted(set(range(n))-taken-fixed)
    dofs=(np.array(free)[:,None]*3+np.arange(3)).ravel()
    r[dofs,np.arange(cursor,cursor+len(dofs))]=1
    return r[:,:cursor+len(dofs)].tocsc()


def jbeam_trace(part, setup, stages):
    pos={row[0]:np.asarray(row[1:4]) for row in table(part,'nodes')}
    beams={edge(row[:2]):row[-1] for row in table(part,'beams')}
    bars=list(table(part,'torsionbars'))
    if len(beams)!=len(part['beams'])-1 or any(o.get('beamPrecompression',1)!=1 for o in beams.values()):
        raise ValueError('Sealed frame requires unique unstressed spring rows')
    K, ids=stiffness(beams,bars,pos)
    labels=sorted(ids,key=ids.get)
    xyz=np.array([pos[n] for n in labels])
    fixed={ids[n] for n in setup['supports']}
    loads=np.zeros((K.shape[0],len(stages)))
    for k,stage in enumerate(stages):
        for name,value in stage['forces'].items():
            loads[3*ids[name]:3*ids[name]+3,k]=value
    x,y,z=xyz.T
    # The nose cut is inherited from the archived front-bay study. The rail
    # window extends from that cut to just beyond the moved front supports.
    nose=np.flatnonzero(y<=.356).tolist()
    rail_window=(y>.356)&(y<=1.16)
    left=np.flatnonzero(rail_window&(x>=.17)&(z<.20)).tolist()
    right=np.flatnonzero(rail_window&(x<=-.17)&(z<.20)).tolist()
    layouts={'sealed':[], 'nose_rigid':[nose],
             'separate_lower_rails_rigid':[left,right],
             'nose_and_separate_rails_rigid':[nose,left,right],
             'full_support_corridor_rigid':[np.flatnonzero(rail_window).tolist()]}
    tests={row['id']:row for row in setup['test_cases']}
    rack=tests['rack_lateral']['sites']
    pivots=sorted({n for key,t in tests.items() if not key.startswith('rack_') for n in t['sites']})
    response={}
    for key,groups in layouts.items():
        R=rigid_reduction(xyz,fixed,groups)
        Kb=R.T@K@R
        fb=R.T@loads
        ub=splu(Kb.tocsc()).solve(fb)
        if np.max(abs(Kb@ub-fb))>1e-4:
            raise ValueError(f'{key} spring graph fails constrained equilibrium')
        u=R@ub
        work=elastic_work(K,u,loads)
        d=u.reshape(-1,3,len(stages))*1000
        response[key]=dict(group_count=len(groups),group_sizes=[len(g) for g in groups],
            force_weighted_displacement_mm=(4*work).tolist(),
            relative_rack_pivot_mm=[relative(dict(zip(labels,d[:,:,i])),tests[s['id'].rsplit('_',1)[0]],
                                            rack,pivots).tolist() for i,s in enumerate(stages)])
        if key=='sealed':
            contributions=[]
            for nodes,options in beams.items():
                a,b=(ids[n] for n in nodes)
                axis=xyz[b]-xyz[a];axis/=np.linalg.norm(axis)
                extension=axis@(u.reshape(-1,3,len(stages))[b]-u.reshape(-1,3,len(stages))[a])
                contributions.append((nodes,options['beamSpring']*extension**2/work))
            for row in bars:
                nodes=row[:4];i=[ids[n] for n in nodes]
                g=gradient(xyz[i])
                angle=np.einsum('ij,ijk->k',g,u.reshape(-1,3,len(stages))[i])
                contributions.append((nodes,row[-1]['spring']*angle**2/work))
            if not np.allclose(sum(v for _,v in contributions),1,rtol=1e-6):
                raise ValueError('Sealed spring work shares fail closure')
            response[key]['work_by_element']=[
                dict(nodes=nodes, midpoint_m=np.mean([pos[n] for n in nodes],axis=0).tolist(),
                     work_fraction=v.tolist()) for nodes,v in contributions]
    return response


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','audit','calibration','output'):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    result={}
    base=None
    for tag,folder in (('original',a.original),('alternate',a.alternate)):
        setup=json.loads((folder/'reference.json').read_bytes())
        sealed=(setup['archive_sha256'],setup['manifest_sha256'],tuple(setup['welded_components']))
        if base is None:
            base=sealed
            frame=cad_frame(a.audit,a.calibration,sealed[2])
        if sealed!=base:
            raise ValueError('Fixtures use different sealed source inputs')
        part=json.loads((folder/'fixture.jbeam').read_bytes())['cad_welded_mochi']
        stages=[r for r in setup['levels'] if r['forces'] and r['id'].endswith('+1')]
        result[tag]=dict(cases=[r['id'] for r in stages],
            cad_span=cad_trace(frame,setup,stages,True),cad_station=cad_trace(frame,setup,stages,False),
            jbeam=jbeam_trace(part,setup,stages),
            setup_sha256=checksum(folder/'reference.json'),fixture_sha256=checksum(folder/'fixture.jbeam'))
    a.output.write_text(json.dumps(dict(archive_sha256=base[0],manifest_sha256=base[1],
        cad_audit_sha256=checksum(a.audit),layouts=result),indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
