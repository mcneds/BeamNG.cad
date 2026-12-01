"""Evaluate a compact three-point representation of the measured lower rails."""
import argparse
from copy import deepcopy
from itertools import combinations, product
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog, nnls

from distributed_rail_fit import (
    archive_part, cad_rail_membership, damping_control, fixtures, largest,
    read_cad_scores, response, spring_columns, step_matrix,
)
from frame_harness.build import node_table
from frame_harness.materials import load_snapshot
from frame_harness.member_stiffness import rigid_map
from frame_harness.reference import element_matrix
from frame_load_path import edge, stiffness, table
from frame_port_compare import cad_frame
from rail_fixture_mass_bound import moments
from rail_span_screen import STEP_LIMIT, score, spans_in_lower_rails
from run import checksum


def lower_rail_stations(frame, part):
    nodes=node_table(part)
    rails={}
    for e in spans_in_lower_rails(frame,1.89):
        a,b=frame['positions'][[e['a'],e['b']]]
        rails.setdefault(e['member'],[]).append(dict(member=e['member'],endpoints_m=[a,b],radius_m=e['section']['radius_m']))
    names=[n for n in nodes if '__sh' in n]
    xyz=np.array([nodes[n]['position'] for n in names])
    memberships=cad_rail_membership([s for spans in rails.values() for s in spans],names,xyz)
    chosen={}
    for member,spans in rails.items():
        for span in spans:
            a,b=span['endpoints_m']
            axis=b-a
            for n in sorted(memberships[member]):
                p=np.asarray(nodes[n]['position'])
                center=a+np.clip((p-a)@axis/(axis@axis),0,1)*axis
                distance=float(np.linalg.norm(p-center))
                if distance<span['radius_m']+.04 and (n not in chosen or distance<chosen[n][0]):
                    chosen[n]=(distance,member,center,axis/np.linalg.norm(axis),span['radius_m'])
    return chosen


def span_laws(stations, points, properties):
    sections=[section['names'] for section in stations]
    a,b=[section['center'] for section in stations]
    axis=(b-a)/np.linalg.norm(b-a)
    transverse=np.cross(axis,[0.,0.,1.])
    transverse/=np.linalg.norm(transverse)
    rotation=np.array([axis,transverse,np.cross(axis,transverse)])
    transform=np.kron(np.eye(4),rotation)
    mat,s=properties
    target=transform.T@element_matrix(np.linalg.norm(b-a),s['area_m2'],s['Iy_m4'],s['Iz_m4'],s['J_m4'],
                                     mat['young_pa'],mat['poisson'],mat['shear_pa'])@transform
    # The existing station-to-station row may be controlled by the member
    # fracture script. Only the new nodes are used to add independent paths.
    axial=[('axial',edge(pair)) for pair in product(*sections)
           if pair!=(sections[0][0],sections[1][0])]
    angular=[]
    names=sum(sections,[])
    for p,q in combinations(names,2):
        axis=points[q]-points[p]
        axis/=np.linalg.norm(axis)
        for i,j in combinations([n for n in names if n not in (p,q)],2):
            if len({i,j,p,q}&set(sections[0])) in (0,4):
                continue
            offsets=np.array([points[i]-points[p],points[j]-points[q]])
            if np.all(np.linalg.norm(np.cross(offsets,axis),axis=1)>.25*np.linalg.norm(offsets,axis=1)):
                angular.append(('angular',(i,p,q,j)))
    candidates=axial+angular
    G=spring_columns(candidates,points,names)
    maps=rigid_map(np.array([points[n]-b for n in sections[1]]))
    gradients=G[9:].T@maps
    v,Q=np.linalg.eigh(target[6:,6:])
    H=gradients@(Q/np.sqrt(v))
    i,j=np.triu_indices(6)
    weights=np.where(i==j,1.,np.sqrt(2.))
    design=(H[:,i]*H[:,j]).T*weights[:,None]
    norm=np.linalg.norm(design,axis=0)
    keep=norm>1.e-20
    rate,error=nnls(np.asfortranarray(design[:,keep]/norm[keep]),np.eye(6)[i,j]*weights,maxiter=1000)
    rates=rate/norm[keep]
    laws=[(kind,ids,float(k)) for (kind,ids),k in zip(np.array(candidates,dtype=object)[keep],rates) if k>1.e-8]
    return laws,float(error/np.sqrt(6))


def section_geometry(frame, fixture, audit, materials):
    positions={n:np.array(v['position']) for n,v in node_table(fixture).items()}
    points={}
    rails={}
    for name,(_,member,center,axis,radius) in lower_rail_stations(frame,fixture).items():
        radial=positions[name]-center
        tangent=np.cross(axis,radial)
        if np.linalg.norm(tangent)<1.e-6:
            raise ValueError('Station requires a nonzero radial offset')
        tangent*=radius/np.linalg.norm(tangent)
        names=[name,name+'_rail_a',name+'_rail_b']
        points.update({names[1]:center+tangent,names[2]:center-tangent})
        offsets=np.array([positions[name],points[names[1]],points[names[2]]])-center
        if np.linalg.matrix_rank(rigid_map(offsets))!=6:
            raise ValueError('Three-point station cannot transfer a general force and moment')
        rails.setdefault(member,[]).append(dict(names=names,center=center))
    positions.update(points)
    laws={}
    fits=[]
    new_mass={}
    for member,stations in sorted(rails.items()):
        s=audit[member]
        material=materials[member]
        stations.sort(key=lambda item:item['center'][1])
        if len(stations)<2:
            raise ValueError('Lower rail requires at least two distinct stations')
        local_rates=[]
        for a,b in zip(stations,stations[1:]):
            fitted,error=span_laws((a,b),positions,(material,s))
            if not fitted:
                raise ValueError('No native positive span fit')
            for kind,ids,k in fitted:
                key=(kind,tuple(ids))
                laws[key]=laws.get(key,0.)+k
            local_rates.append(max(k for kind,_,k in fitted if kind=='axial'))
            segment_mass=np.linalg.norm(a['center']-b['center'])*s['area_m2']*material['density_kg_m3']
            for station in (a,b):
                for n in station['names'][1:]:
                    new_mass[n]=new_mass.get(n,0.)+.125*segment_mass
            fits.append(dict(member=member,stations=[a['names'][0],b['names'][0]],fit_error=error))
        # Close the cross-section with three unstressed axial rows. Finite
        # cross-section rigidity is included in the full assembly screen.
        for k,station in enumerate(stations):
            close=max(local_rates[max(0,k-1):min(len(local_rates),k+1)])
            for pair in combinations(station['names'],2):
                laws['axial',edge(pair)]=close
    return points, laws, fits, new_mass


def balance_mass(part, points, masses, seed):
    nodes=node_table(part)
    frame=[n for n in nodes if n in seed or '__sh' in n]
    base=np.array([nodes[n]['options']['nodeWeight'] for n in frame])
    shifted=base+np.array([seed.get(n,0.) for n in frame])
    M=moments(np.array([nodes[n]['position'] for n in frame]))
    extra=moments(np.array(list(points.values())))@np.array([masses[n] for n in points])
    I=np.eye(len(frame))
    A=np.block([[I,-I],[-I,-I]])
    lower=np.array([.30 if nodes[n]['options'].get('collision') else .05 for n in frame])
    r=linprog(np.r_[np.zeros(len(frame)),np.ones(len(frame))],A_ub=A,b_ub=np.zeros(2*len(frame)),
              A_eq=np.c_[M,np.zeros_like(M)], b_eq=M@(base-shifted)-extra,
              bounds=list(zip(lower-shifted,[None]*len(frame)))+[(0,None)]*len(frame),method='highs')
    if not r.success:
        raise ValueError('Could not fund new CAD stations while preserving frame mass moments: '+r.message)
    delta=shifted+r.x[:len(frame)]-base
    if np.max(abs(M@delta+extra))>1.e-7:
        raise ValueError('Prototype mass moments changed')
    return {n:float(v) for n,v in zip(frame,delta) if abs(v)>1.e-10}


def assemble(part, points, masses, mass_changes, laws, rate_scale):
    candidate=deepcopy(part)
    for r in table(candidate,'nodes'):
        if r[0] in mass_changes:
            r[-1]['nodeWeight']+=mass_changes[r[0]]
    for n,p in points.items():
        candidate['nodes'].append([n,*p.tolist(),dict(nodeWeight=masses[n],collision=False,selfCollision=False)])
    for (kind,ids),rate in laws.items():
        value=rate*rate_scale
        if kind=='axial':
            candidate['beams'].append([*ids,dict(beamSpring=value,beamDamp=0.)])
        else:
            candidate['torsionbars'].append([*ids,dict(spring=value,damp=0.)])
    return candidate


def matrix(part):
    points={r[0]:np.array(r[1:4]) for r in table(part,'nodes')}
    beams={edge(row[:2]):row[-1] for row in table(part,'beams')}
    if len(beams)!=sum(1 for _ in table(part,'beams')):
        raise ValueError('Prototype repeats a native axial connection')
    K,indices=stiffness(beams,list(table(part,'torsionbars')),points)
    return K,list(indices)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','alternate','archive','audit','calibration','output'):
        cli.add_argument(field,type=Path)
    cli.add_argument('--training-mass',type=Path)
    args=cli.parse_args()
    source=checksum(args.archive)
    root='cad_welded_mochi'
    fixture=json.loads((args.original/'fixture.jbeam').read_bytes())[root]
    original=json.loads((args.original/'reference.json').read_bytes())
    if source!=original['archive_sha256']:
        raise ValueError('Original fixture source differs from the sealed archive')
    baseline=archive_part(args.archive,'mochi_pickup_test')
    controlled,edits=damping_control(baseline)
    sections=json.loads(args.audit.read_bytes())['sections']
    materials=load_snapshot(args.calibration/'material-snapshot.json')
    frame=cad_frame(args.audit,args.calibration,original['welded_components'])
    points,laws,span_fits,new_mass=section_geometry(frame,fixture,sections,materials)
    seed={}
    if args.training_mass:
        training=json.loads(args.training_mass.read_bytes())
        if training['archive_sha256']!=source:
            raise ValueError('Mass prior differs from the sealed archive')
        seed=training['original_with_station_length_prior']['mass_changes_kg']
    changes=balance_mass(controlled,points,new_mass,seed)
    masses={n:v['options']['nodeWeight'] for n,v in node_table(fixture).items()}
    if not changes.keys()<=masses.keys():
        raise ValueError('Prototype mass policy can only change chassis-owned nodes')
    base_candidate=assemble(controlled,points,new_mass,changes,laws,0.)
    exact_candidate=assemble(controlled,points,new_mass,changes,laws,1.)
    bare,_=step_matrix(base_candidate)
    exact,_=step_matrix(exact_candidate)
    update=exact-bare
    base_step=float(largest(bare)[0][-1])
    exact_step=float(largest(exact)[0][-1])
    low,high=0.,1.
    if base_step<STEP_LIMIT:
        for _ in range(30):
            scale=(low+high)/2
            if largest(bare+scale*update)[0][-1]<=STEP_LIMIT-.002:
                low=scale
            else:
                high=scale
    candidate=assemble(fixture,points,new_mass,changes,laws,low) if low>0 else None
    report=dict(archive_sha256=source,audit_sha256=checksum(args.audit),
                mass_prior_sha256=checksum(args.training_mass) if args.training_mass else None,
                points={n:p.tolist() for n,p in points.items()},added_mass_kg=new_mass,mass_changes_kg=changes,
                new_rows=[dict(kind=k,nodes=ids,reference_rate=v) for (k,ids),v in laws.items()],
                span_fits=span_fits,damping_control=edits,step_limit=STEP_LIMIT,
                timestep=dict(base_with_new_masses=base_step,full_cad_rates=exact_step,
                              stable_rate_scale=low,scaled=float(largest(bare+low*update)[0][-1])))
    # Freeze the prototype laws before loading the moved-support fixture.
    args.output.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    results={}
    for label,folder in (('original',args.original),('alternate',args.alternate)):
        setup=json.loads((folder/'reference.json').read_bytes())
        if setup['archive_sha256']!=source:
            raise ValueError('Fixture source differs from the sealed archive')
        target=read_cad_scores(folder,setup,args.audit,args.calibration)
        results[label]={}
        for tag,model in (('sealed',fixture),('full_cad_rates',assemble(fixture,points,new_mass,changes,laws,1.)),
                          ('step_limited',candidate)):
            if model is None:
                continue
            K,names=matrix(model)
            results[label][tag]=score(setup,response(K,fixtures(setup,names),names),target)
    report['results']=results
    report['archive_unchanged']=checksum(args.archive)==source
    args.output.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
