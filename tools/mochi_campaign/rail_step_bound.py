"""Bound frame compliance under the full-assembly step budget at sealed masses."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.sparse import eye
from scipy.sparse.linalg import splu

from distributed_rail_fit import archive_part, damping_control, fixtures, largest, read_cad_scores
from frame_harness.build import node_table
from frame_harness.member_stiffness import rigid_map
from rail_span_screen import DT, STEP_LIMIT
from rigid_bracing import assemble_step_budget
from run import checksum


def fixed_step(part, frame_names, retain_frame_damping=False):
    """Keep assembled constraints for which at least one endpoint is outside the frame."""
    nodes=node_table(part)
    adjustable=[]
    if retain_frame_damping:
        part=deepcopy(part)
    for section,count,key in (('beams',2,'beamSpring'),('torsionbars',4,'spring')):
        for row in part[section][1:]:
            if isinstance(row,list) and set(row[:count])<=frame_names:
                if row[-1].get('beamPrecompression',1)!=1:
                    raise ValueError('The bound requires unstressed replaceable frame rows')
                adjustable.append(row[-1])
                if retain_frame_damping:
                    row[-1][key]=0.
    A,sealed,_,_,_,_=assemble_step_budget(part,nodes,[] if retain_frame_damping else adjustable,adjust_sliders=False)
    fixed=(A.multiply(sealed)@A.T).tocsc()
    return fixed,nodes,len(adjustable)


def frame_budget(part, frame_names, retain_frame_damping=False):
    """Eliminate the fixed nonframe step coordinates, retaining their coupling."""
    fixed,nodes,count=fixed_step(part,frame_names,retain_frame_damping)
    eig=float(largest(fixed)[0][-1])
    if eig>=STEP_LIMIT:
        raise ValueError('Fixed nonframe blocks alone exceed the timestep budget')
    slack=(STEP_LIMIT*eye(fixed.shape[0],format='csc')-fixed).tocsc()
    ordered=[name for name in nodes if name in frame_names]
    kept=np.flatnonzero(np.repeat([name in frame_names for name in nodes],3))
    omitted=np.setdiff1d(np.arange(slack.shape[0]),kept)
    cross=slack[kept][:,omitted]
    reduction=splu(slack[omitted][:,omitted]).solve(cross.T.toarray())
    S=slack[kept][:,kept].toarray()-cross@reduction
    S=.5*(S+S.T)
    cho_factor(S)
    # Each allowed internal frame operator must annihilate its six rigid
    # modes in mass-normalized coordinates. Short the remaining budget
    # onto the complement of those modes.
    mass=np.repeat([np.sqrt(nodes[n]['options']['nodeWeight']) for n in ordered],3)
    xyz=np.array([nodes[n]['position'] for n in ordered])
    modes=mass[:,None]*rigid_map(xyz-xyz.mean(axis=0))
    coupling=S@modes
    maximal=S-coupling@np.linalg.solve(modes.T@coupling,coupling.T)
    if np.max(abs(maximal@modes))>1e-8:
        raise ValueError('Bound violates rigid-body invariance')
    K=mass[:,None]*maximal*mass[None,:]/DT**2
    return .5*(K+K.T),ordered,eig,count


def score_bound(K, names, setup, cad):
    free,loads,_,stages=fixtures(setup,names)
    loads=loads[free]
    u=cho_solve(cho_factor(K[np.ix_(free,free)]),loads)
    work=4*np.sum(u*loads,axis=0)
    targets=np.array([4e-3*sum(np.dot(force,cad[stage['id']][n]) for n,force in stage['forces'].items())
                       for stage in stages])
    # CAD displacements in the receipts are already in mm.
    return {stage['id']:dict(minimum_force_weighted_mm=float(value),cad_mm=float(target),
                             minimum_ratio=float(value/target),excluded_by_work_gate=bool(value>1.10*target))
            for stage,value,target in zip(stages,work,targets)}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','archive','audit','calibration','output'):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    folders={'original':a.original,'alternate':a.alternate}
    setups={k:json.loads((p/'reference.json').read_bytes()) for k,p in folders.items()}
    archive=checksum(a.archive)
    if any(s['archive_sha256']!=archive for s in setups.values()):
        raise ValueError('Both fixtures must use the sealed archive')
    frame=json.loads((a.original/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    names=set(node_table(frame))
    part=archive_part(a.archive,'mochi_pickup_test')
    part,control=damping_control(part)
    K,order,eig,count=frame_budget(part,names)
    scores={k:score_bound(K,order,s,read_cad_scores(folders[k],s,a.audit,a.calibration)) for k,s in setups.items()}
    record=dict(archive_sha256=archive,fixed_part_step=eig,step_limit=STEP_LIMIT,
                frame_nodes=len(names),replaced_rows_in_relaxation=count,damping_control_rows=len(control),
                scope='Arbitrary positive frame tangent at sealed point masses, with zero internal frame damping.',
                results=scores)
    a.output.write_text(json.dumps(record,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
