"""Certify work lower bounds for a frozen native spring graph without fitting it."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, vstack
from scipy.sparse.linalg import splu

from distributed_rail_fit import (
    archive_part, damping_control, fixtures, largest, read_cad_scores, spring_columns, step_matrix,
)
from frame_harness.build import node_table
from frame_port_compare import cad_frame, frame_prediction
from front_bay_modal_routes import reconstruct
from rail_cross_sections import matrix
from rail_span_screen import DT, STEP_LIMIT
from rail_step_bound import frame_budget
from run import checksum


class NativeStiffnessEnvelope:
    """Relax the assembled spectral cap into certified necessary inequalities."""

    def __init__(self, step, H, rates):
        self.H=H
        self.S0=(step-H.multiply(rates)@H.T).tocsc()
        self.A=[H.power(2).tocsr()]
        self.b=[STEP_LIMIT-self.S0.diagonal()]
        squared=H.power(2).tocsc()
        self.upper=np.empty(squared.shape[1])
        for j in range(squared.shape[1]):
            offsets=slice(squared.indptr[j],squared.indptr[j+1])
            where=squared.indices[offsets]
            nonzero=squared.data[offsets]>0.
            self.upper[j]=np.min(self.b[0][where[nonzero]]/squared.data[offsets][nonzero])
        if np.any(self.upper<0.) or not np.all(np.isfinite(self.upper)):
            raise ValueError('Invalid principal stiffness bounds on the native graph')

    def upper_energy(self, slope, fixed, iterations):
        cost=-slope
        peak=None
        best=np.inf
        for k in range(iterations):
            A=vstack(self.A,format='csc')
            b=np.concatenate(self.b)
            result=linprog(cost,A_ub=A,b_ub=b,bounds=list(zip(np.zeros(len(cost)),self.upper)),
                           method='highs-ipm',options={'time_limit':20.})
            if not result.success:
                if result.status==1 and np.isfinite(best):
                    break
                raise ValueError('Stiffness certificate solve failed: '+result.message)
            y=np.minimum(result.ineqlin.marginals,0.)
            residual=cost-A.T@y
            # Explicitly bound the effect of a nonzero dual residual. Primal
            # ray directions are not used as an energy certificate.
            upper=fixed-b@y-np.minimum(residual,0.)@self.upper
            best=min(best,float(upper+1.e-9*abs(upper)))
            step=self.S0+self.H.multiply(result.x)@self.H.T
            value,direction=largest(step,8)
            peak=float(value[-1])
            fail=value>STEP_LIMIT+1.e-8
            if not fail.any():
                break
            V=direction[:,fail]
            self.A.append(csr_matrix(((self.H.T@V)**2).T))
            self.b.append(STEP_LIMIT-np.sum(V*(self.S0@V),axis=0))
        return best,dict(iterations=k+1,last_relaxed_step=peak,inequalities=sum(x.shape[0] for x in self.A))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','verification_fixture','archive','audit','calibration','recipe','fit','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--iterations',type=int,default=14)
    args=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    original=load(args.original/'reference.json')
    verification=load(args.verification_fixture/'reference.json')
    recipe,fit=load(args.recipe),load(args.fit)
    source=checksum(args.archive)
    if (not source==recipe['archive_sha256']==fit['archive_sha256']==original['archive_sha256']==verification['archive_sha256']
            or checksum(args.recipe)!=fit['prototype_sha256'] or checksum(args.audit)!=recipe['audit_sha256']):
        raise ValueError('Work certificate inputs differ from the frozen candidate')
    base,changes=damping_control(archive_part(args.archive,'mochi_pickup_test'))
    if changes!=fit['damping_control'] or fit.get('frame_damping_changes'):
        raise ValueError('Unexpected damping in graph certificate seed')
    full,_=reconstruct(base,recipe,fit)
    part,_=reconstruct(load(args.original/'fixture.jbeam')['cad_welded_mochi'],recipe,fit)
    K,order=matrix(part)
    S,full_order=step_matrix(full)
    nodes=node_table(full)
    point={n:np.array(v['position']) for n,v in nodes.items()}
    keys=[(r['kind'],tuple(r['nodes'])) for r in fit['rates']]
    rates=np.array([r['rate'] for r in fit['rates']])
    G=spring_columns(keys,point,full_order)
    mass=np.repeat([nodes[n]['options']['nodeWeight'] for n in full_order],3)
    H=G.multiply(DT/np.sqrt(mass)[:,None])
    scale=1./np.asarray(H.power(2).sum(axis=0)).ravel()
    H=H.multiply(np.sqrt(scale))
    envelope=NativeStiffnessEnvelope(S,H,rates/scale)
    B=spring_columns(keys,point,order)
    K0=(K-B.multiply(rates)@B.T).tocsc()
    upper,upper_order,_,_=frame_budget(full,set(order),retain_frame_damping=True)
    index={n:i for i,n in enumerate(upper_order)}
    perm=[3*index[n]+j for n in order for j in range(3)]
    upper=upper[np.ix_(perm,perm)]
    positive=verification|{'levels':[s for s in verification['levels']
                                   if s['id'].startswith(('FL_lower','FR_lower')) and s['id'].endswith('+1')]}
    free,F,_,stages=fixtures(positive,order)
    cad=cad_frame(args.audit,args.calibration,original['welded_components'])
    predicted=frame_prediction(cad,positive|{'rest':{n:point[n].tolist() for n in order}|positive['rest']},True)
    target=read_cad_scores(args.verification_fixture,verification,args.audit,args.calibration)
    conservative=np.linalg.solve(upper[np.ix_(free,free)],F[free])
    observed=splu(K[free][:,free].tocsc()).solve(F[free])
    results={}
    for j,s in enumerate(stages):
        field=np.concatenate([predicted[s['id']][n] for n in order])[free]/1000.
        witnesses={'source_field':field,'full_step_floor':conservative[:,j],'seed_field':observed[:,j]}
        reviews={}
        work=sum(np.dot(force,target[s['id']][n]) for n,force in s['forces'].items())/1000.
        for name,u in witnesses.items():
            slope=scale*(B[free].T@u)**2
            fixed=float(u@(K0[free][:,free]@u))
            limit,solver=envelope.upper_energy(slope,fixed,args.iterations)
            lower=float((F[free,j]@u)**2/limit)
            reviews[name]=dict(lower_work_ratio=lower/work,upper_candidate_energy=limit,solver=solver)
            print(s['id'],name,'lower work/CAD',round(lower/work,6),flush=True)
        best=max(r['lower_work_ratio'] for r in reviews.values())
        results[s['id']]=dict(best_lower_work_ratio=float(best),exceeds_allowance=bool(best>1.10),witnesses=reviews)
    out=dict(archive_sha256=source,fit_sha256=checksum(args.fit),recipe_sha256=checksum(args.recipe),
             fixture_sha256=checksum(args.verification_fixture/'reference.json'),
             scope='Held-out validation bound only. No fitted spring rates are returned or used downstream.',
             results=results,archive_unchanged=checksum(args.archive)==source)
    args.output.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
