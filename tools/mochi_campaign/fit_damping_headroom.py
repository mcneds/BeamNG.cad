"""Find a localized numerical damping control for the rest-state timestep screen."""
import argparse
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.spatial import cKDTree

from distributed_rail_fit import (
    angular_key, archive_part, damping_control, largest, spring_columns, step_matrix,
)
from frame_harness.build import node_table
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def symmetric_groups(rows, positions):
    names=list(positions)
    xyz=np.array(list(positions.values()))
    distance,nearest=cKDTree(xyz).query(xyz*[-1,1,1])
    mirror={n:names[j] for i,(n,j) in enumerate(zip(names,nearest)) if distance[i]<.015 and nearest[j]==i}

    def canonical(section, nodes):
        return tuple(sorted(nodes)) if section=='beams' else angular_key(nodes)

    by_pair=defaultdict(list)
    for i,row in enumerate(rows):
        section,nodes=row['section'],row['nodes']
        if not all(n in mirror for n in nodes):
            continue
        a=canonical(section,nodes)
        b=canonical(section,[mirror[n] for n in nodes])
        by_pair[(section,*sorted((a,b)))].append(i)
    return [indices for (_,a,b),indices in sorted(by_pair.items())
            if (a==b and len(indices)==1) or (a!=b and len(indices)==2)]


def trial(part, rows, groups, cap):
    S,names=step_matrix(part)
    nodes=node_table(part)
    pos={n:np.array(nodes[n]['position']) for n in names}
    inv=np.repeat([1/np.sqrt(nodes[n]['options']['nodeWeight']) for n in names],3)
    selected=[rows[i] for g in groups for i in g]
    G=spring_columns([('axial' if r['section']=='beams' else 'angular',r['nodes'])
                      for r in selected],pos,names).multiply(inv[:,None])
    G=G.multiply(np.sqrt([2*DT*r['before'] for r in selected]))
    group_index=np.repeat(np.arange(len(groups)),[len(g) for g in groups])
    x=np.zeros(len(groups));cuts=[];limits=[]
    for iteration in range(70):
        damping=G.multiply(x[group_index])@G.T
        e,V=largest(S-damping,8)
        if e[-1]<=cap+1.e-6:
            candidate=deepcopy(part)
            edits=[]
            for row,fraction in zip(selected,x[group_index]):
                if fraction<1.e-7:
                    continue
                section,i=row['section'],row['index']
                key='beamDamp' if section=='beams' else 'damp'
                after=row['before']*(1-fraction)
                candidate[section][i][-1][key]=after
                edits.append(row|{'after':after})
            assembled,_=step_matrix(candidate)
            peak=float(largest(assembled)[0][-1])
            if abs(peak-e[-1])>1.e-7 or peak>STEP_LIMIT:
                raise ValueError('Independent damping replay differs from the fitted operator')
            return dict(status='fits_step_screen',iterations=iteration,assembled_step=peak,changes=edits)
        for value,v in zip(e,V.T):
            if value>cap:
                cuts.append(-np.bincount(group_index,weights=(G.T@v)**2,minlength=len(groups)))
                limits.append(float(cap-v@(S@v)))
        r=linprog([len(g) for g in groups],A_ub=cuts,b_ub=limits,bounds=[(0.,.95)]*len(groups),method='highs',
                  options={'primal_feasibility_tolerance':1.e-9,'dual_feasibility_tolerance':1.e-9})
        if r.status==2:
            return dict(status='infeasible',iterations=iteration+1)
        if not r.success:
            raise ValueError('The damping fit failed: '+r.message)
        x=r.x
    return dict(status='iteration_limit',iterations=70,last_assembled_step=float(e[-1]))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('output',type=Path)
    args=cli.parse_args()
    part=archive_part(args.archive,'mochi_pickup_test')
    _,rows=damping_control(part)
    nodes=node_table(part)
    pos={n:np.asarray(v['position']) for n,v in nodes.items()}
    groups=symmetric_groups(rows,pos)
    result=trial(part,rows,groups,STEP_LIMIT-.02)
    data=dict(archive_sha256=checksum(args.archive),eligible_symmetric_rows=sum(len(g) for g in groups),
              step_limit=STEP_LIMIT,fitting_limit=STEP_LIMIT-.02,symmetric=result)
    if result['status']!='fits_step_screen':
        data['independent']=trial(part,rows,[[i] for i in range(len(rows))],STEP_LIMIT-.02)
    args.output.write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
