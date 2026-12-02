"""Find mass moments that leave more assembled timestep margin at fixed rates."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

from distributed_rail_fit import archive_part, damping_control, step_matrix
from frame_harness.build import node_table
from frame_port_compare import cad_frame
from front_bay_corridor import source_spans
from front_bay_modal_routes import reconstruct
from front_bay_paths import closest_span
from rail_fixture_mass_bound import AssemblyHeadroom, moments
from run import checksum


def condition(part, names, xyz, mass, floor, target, maximum, moment_target=None):
    # Solve slightly inside the requested cap so the LP's feasibility
    # tolerance cannot leave every iterate infinitesimally above the target.
    guard=AssemblyHeadroom(part,set(names),names,step_matrix(part)[0],cap=target-.0002)
    n=len(mass)
    I=np.eye(n)
    A=np.block([[I,-I],[-I,-I]])
    b=np.r_[mass,-mass]
    A=np.vstack((A,np.r_[np.zeros(n),np.ones(n)]))
    b=np.r_[b,2*maximum]
    M=moments(xyz)
    if moment_target is None:
        moment_target=M@mass
    bounds=[(v,None) for v in np.maximum(floor,guard.minimum_mass)]+[(0,None)]*n
    scale=np.r_[mass,mass]
    actual=mass.copy()
    for i in range(120):
        cut=guard.prepare(actual)
        error=float(np.max(abs(M@actual-moment_target)))
        if guard.peak<=target and error<=1.e-7:
            delta=actual-mass
            return dict(status='feasible',iteration=i,stable_step=guard.peak,
                        transfer_from_seed_kg=.5*float(np.sum(abs(delta))),moment_error=error,
                        adjustment_kg={n:float(v) for n,v in zip(names,delta) if abs(v)>1.e-9})
        if cut is not None:
            C,limit=cut
            A=np.vstack((A,np.c_[C,np.zeros_like(C)]))
            b=np.r_[b,limit]
        solved=linprog(np.r_[np.zeros(n),mass],A_ub=A*scale,b_ub=b,A_eq=np.c_[M,np.zeros_like(M)]*scale,
                       b_eq=moment_target,bounds=[(low/s,None) for (low,_),s in zip(bounds,scale)],method='highs-ipm')
        if solved.status==2:
            return dict(status='infeasible',iteration=i+1)
        if not solved.success:
            raise ValueError('Mass conditioning linear solve failed: '+solved.message)
        actual=solved.x[:n]*mass
        if np.max(abs(M@actual-moment_target))>1.e-7:
            raise ValueError('Step mass adjustment changed the requested chassis mass moments')
    return dict(status='iteration_limit',iteration=120)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','archive','audit','calibration','recipe','fit','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--maximum-transfer-kg',type=float,default=8.)
    cli.add_argument('--targets',type=float,nargs='+',default=(3.08,3.12,3.16))
    args=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    setup=load(args.original/'reference.json')
    recipe,fit=load(args.recipe),load(args.fit)
    source=checksum(args.archive)
    if (not setup['archive_sha256']==recipe['archive_sha256']==fit['archive_sha256']==source
            or checksum(args.recipe)!=fit['prototype_sha256'] or checksum(args.audit)!=recipe['audit_sha256']):
        raise ValueError('Step mass inputs do not match the source archive')
    sealed=archive_part(args.archive,'mochi_pickup_test')
    controlled,_=damping_control(sealed)
    full,_=reconstruct(controlled,recipe,fit)
    original_nodes=node_table(sealed)
    frame=load(args.original/'fixture.jbeam')['cad_welded_mochi']
    names=sorted(node_table(frame))
    node=node_table(full)
    xyz={n:np.asarray(node[n]['position']) for n in names}
    cad=cad_frame(args.audit,args.calibration,setup['welded_components'])
    at_rail=closest_span({n:p for n,p in xyz.items() if '__sh' in n and .36<=p[1]<=1.45},cad,source_spans(cad))
    base=np.array([original_nodes[n]['options']['nodeWeight'] for n in names])
    masses=np.array([node[n]['options']['nodeWeight'] for n in names])
    policy=np.minimum(base,[.30 if original_nodes[n]['options'].get('collision') else .05 for n in names])
    # Keep the geometry-driven rail receiving masses already validated by
    # the work floor. Other chassis mass can be redistributed at fixed rates.
    floor=np.where(np.isin(names,list(at_rail)),masses,policy)
    trials={}
    plan={}
    for target in args.targets:
        trial=condition(full,names,np.array(list(xyz.values())),masses,floor,target,args.maximum_transfer_kg)
        trials[str(target)]=trial
        print(target,trial['status'],trial.get('transfer_from_seed_kg'),flush=True)
        if trial['status']=='feasible':
            plan={n:float(v) for n,v in zip(names,masses-base) if abs(v)>1.e-9}
            for n,v in trial['adjustment_kg'].items():
                plan[n]=plan.get(n,0.)+v
            break
    out=dict(archive_sha256=source,original_setup_sha256=checksum(args.original/'reference.json'),
             fitted_rates_sha256=checksum(args.fit),route_recipe_sha256=checksum(args.recipe),
             frozen_rail_mass_nodes=sorted(at_rail),trials=trials)
    if plan:
        out['mass_changes_kg']=plan
        out['transfer_from_sealed_kg']=.5*sum(abs(v) for v in plan.values())
    args.output.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
