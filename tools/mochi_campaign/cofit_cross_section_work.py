"""Screen original-fixture compliance while fitting masses and native spring rates jointly."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, hstack, vstack
from scipy.sparse.linalg import splu

from distributed_rail_fit import (
    archive_part, damping_control, fixtures, largest, read_cad_scores, response, spring_columns,
    step_matrix,
)
from fit_cross_section_vehicle import axial_rates, scale_frame_damping, write_axial_rate
from frame_harness.build import node_table
from rail_cross_sections import assemble, matrix
from rail_fixture_mass_bound import moments
from rail_span_screen import DT, STEP_LIMIT, score
from run import checksum


def apply_rates(model, keys, rates, chassis, allow_members=False):
    axial=axial_rates(model,chassis,allow_members)
    angular={('angular',tuple(r[:4])):r[-1] for r in model['torsionbars'][1:] if isinstance(r,list)}
    for key,rate in zip(keys,rates):
        if key[0]=='axial':
            write_axial_rate(axial[key],float(rate),allow_members)
        else:
            angular[key]['spring']=float(rate)


class CoFit:
    def __init__(self, full, fixture, sealed, keys, start, bridge, train, target, transfer, floor, freeze_mass=False,
                 collect_prices=False):
        self.n=len(keys)
        self.moving=list(sealed)
        self.count=len(self.moving)
        self.variables=self.n+2*self.count+1
        self.base=np.array([sealed[n]['options']['nodeWeight'] for n in self.moving])
        full_nodes=node_table(full)
        geometry={n:np.asarray(v['position']) for n,v in full_nodes.items()}
        step,names=step_matrix(full)
        self.assembled_names=names
        self.index=np.array([names.index(n) for n in self.moving])
        self.full_mass=np.array([full_nodes[n]['options']['nodeWeight'] for n in names])
        self.reference_mass=self.full_mass[self.index]
        self.P=spring_columns(keys,geometry,names)
        sqrt_mass=np.repeat(np.sqrt(self.full_mass),3)
        normalized=self.P.multiply((1/sqrt_mass)[:,None])
        self.rate_scale=1/(DT**2*np.asarray(normalized.power(2).sum(axis=0)).ravel())
        self.initial=start/self.rate_scale
        self.origin=step.multiply(sqrt_mass[:,None]).multiply(sqrt_mass[None,:]).tocsc()
        self.origin-=(self.P.multiply(DT**2*start)@self.P.T).tocsc()
        K,frame_names=matrix(fixture)
        self.fixture_names=frame_names
        self.G=spring_columns(keys,geometry,frame_names)
        free,F,_,stages=fixtures(train,frame_names)
        self.free=free
        self.loads=F[free]
        self.Gfree=self.G[free]
        self.K0=(K[free][:,free]-self.Gfree.multiply(start)@self.Gfree.T).tocsc()
        self.target=np.array([1.10*sum(np.dot(f,target[v['id']][n]) for n,f in v['forces'].items())/1000
                              for v in stages])
        self.cap=STEP_LIMIT
        self.constraints,self.ceilings=self.principal_rows(names)
        self.pricing_cuts=[] if collect_prices else None
        M=moments(np.array([geometry[n] for n in self.moving]))
        D=moments(np.array([geometry[n] for n in bridge]).reshape(-1,3))
        extra=np.array([bridge[n] for n in bridge])
        self.mass_floor=np.array([floor[n] for n in self.moving])
        self.transfer_limit=2*transfer-extra.sum()
        self.equality=hstack((csr_matrix((10,self.n)),csr_matrix(M),csr_matrix((10,self.count+1)))).tocsr()
        self.equal_target=M@self.base-D@extra
        if freeze_mass:
            if np.max(abs(M@self.reference_mass-self.equal_target))>1.e-7:
                raise ValueError('Frozen mass receipt does not preserve chassis mass and inertia')
            selector=hstack((csr_matrix((self.count,self.n)),csr_matrix(np.eye(self.count)),
                             csr_matrix((self.count,self.count+1))))
            self.equality=selector.tocsr()
            self.equal_target=self.reference_mass.copy()
        I=np.eye(self.count)
        transfer_rows=np.vstack((np.c_[I,-I],np.c_[-I,-I],np.r_[np.zeros(self.count),np.ones(self.count)]))
        rows=hstack((csr_matrix((len(transfer_rows),self.n)),csr_matrix(transfer_rows),
                     csr_matrix((len(transfer_rows),1)))).tocsr()
        self.constraints.append(rows)
        self.ceilings.append(np.r_[self.base,-self.base,self.transfer_limit])
        self.rate_floor=np.maximum(1.e-11,self.initial*1.e-4)
        self.bounds=([(r,None) for r in self.rate_floor]
                     +[(floor[n],None) for n in self.moving]+[(0.,None)]*(self.count+1))
        self.transfer_row=3*len(names)+2*self.count
        frame_mass=float(self.base.sum())
        largest_row=np.asarray(self.P.power(2).max(axis=0).toarray()).ravel()*DT**2*self.rate_scale
        upper_work=self.cap*max(frame_mass,float(self.full_mass.max()))+max(0.,-self.origin.diagonal().min())
        self.proof_upper=np.r_[upper_work/largest_row,np.full(2*self.count,frame_mass),100.]

    def principal_rows(self, names):
        map_node={n:i for i,n in enumerate(self.moving)}
        d=np.array([map_node.get(n,-1) for n in names])
        ids=np.repeat(d,3)
        rows=np.flatnonzero(ids>=0)
        mass=csr_matrix((np.full(len(rows),-self.cap),(rows,ids[rows])),
                        shape=(3*len(names),self.count))
        fixed=np.repeat(self.full_mass,3).copy()
        fixed[rows]=0.
        constraints=hstack((self.P.power(2).multiply(DT**2*self.rate_scale),mass,
                            csr_matrix((len(ids),self.count+1)))).tocsr()
        return [constraints],[self.cap*fixed-self.origin.diagonal()]

    def mass_root(self, mass):
        total=self.full_mass.copy()
        total[self.index]=mass
        return np.repeat(1/np.sqrt(total),3)

    def compliance(self, x):
        rate=self.rate_scale*x
        u=splu((self.K0+self.Gfree.multiply(rate)@self.Gfree.T).tocsc()).solve(self.loads)
        return np.sum(self.loads*u,axis=0)/self.target,u

    def evaluate(self, x, mass, near_boundary=False):
        rate=self.rate_scale*x
        inv=self.mass_root(mass)
        raw=self.origin+(self.P.multiply(DT**2*rate)@self.P.T).tocsc()
        step=raw.multiply(inv[:,None]).multiply(inv[None,:])
        e,V=largest(step,18)
        shape=V[:,e>self.cap-(.02 if near_boundary else 0.)]*inv[:,None]
        if shape.shape[1]:
            square=np.sum(shape.reshape(-1,3,shape.shape[1])**2,axis=1).T
            includes=self.full_mass.copy()
            includes[self.index]=0.
            springs=(DT**2*self.rate_scale[:,None]*(self.P.T@shape)**2).T
            ceiling=self.cap*(square@includes)-np.sum(shape*(self.origin@shape),axis=0)
            cuts=np.c_[springs,-self.cap*square[:,self.index],np.zeros((len(square),self.count+1))]
            if self.pricing_cuts is not None:
                self.pricing_cuts.append((len(self.constraints),'spectrum',shape))
            self.constraints.append(csr_matrix(cuts))
            self.ceilings.append(ceiling)
        compliance,u=self.compliance(x)
        slope=(-self.rate_scale[:,None]*(self.Gfree.T@u)**2/self.target).T
        work=np.c_[slope,np.zeros((len(slope),2*self.count)),-np.ones(len(slope))]
        if self.pricing_cuts is not None:
            self.pricing_cuts.append((len(self.constraints),'work',u))
        self.constraints.append(csr_matrix(work))
        self.ceilings.append(slope@x-compliance)
        return float(e[-1]),float(compliance.max())

    def recover_stable(self, x, mass):
        inv=self.mass_root(mass)
        P=self.P.multiply(inv[:,None])
        base=self.origin.multiply(inv[:,None]).multiply(inv[None,:])
        base+=(P.multiply(DT**2*self.rate_scale*self.rate_floor)@P.T).tocsc()
        if largest(base)[0][-1]>self.cap:
            return None
        change=P.multiply(DT**2*self.rate_scale*(x-self.rate_floor))@P.T
        low,high=0.,1.
        for _ in range(19):
            t=(low+high)/2
            if largest(base+t*change)[0][-1]<=self.cap:
                low=t
            else:
                high=t
        recovered=self.rate_floor+low*(x-self.rate_floor)
        step=float(largest(base+low*change)[0][-1])
        work=float(self.compliance(recovered)[0].max())
        return work,step,recovered,mass.copy()

    def approach_from_stable(self, x, mass, known):
        """Search a segment in mass and rate space using the affine timestep inequality."""
        if known is None:
            return None
        _,_,old_rates,old_mass=known
        # A small spectral margin gives the line search room if the seed is
        # already on the exact cap. Hold positive rates above their floor.
        start=self.rate_floor+.97*(old_rates-self.rate_floor)
        start_raw=self.origin+(self.P.multiply(DT**2*self.rate_scale*start)@self.P.T).tocsc()
        increment=(self.P.multiply(DT**2*self.rate_scale*(x-start))@self.P.T).tocsc()
        lo,hi=0.,1.
        for _ in range(23):
            t=(lo+hi)/2
            mass_t=old_mass+t*(mass-old_mass)
            inv=self.mass_root(mass_t)
            peak=largest((start_raw+t*increment).multiply(inv[:,None]).multiply(inv[None,:]))[0][-1]
            if peak<=self.cap-1.e-7:
                lo=t
                last_step=float(peak)
            else:
                hi=t
        if lo==0.:
            return None
        selected=start+lo*(x-start)
        selected_mass=old_mass+lo*(mass-old_mass)
        work=float(self.compliance(selected)[0].max())
        return work,last_step,selected,selected_mass

    def solve_relaxation(self, objective, bounds, diagnostic=False):
        result=linprog(objective,A_ub=vstack(self.constraints,format='csc'),b_ub=np.concatenate(self.ceilings),
                       A_eq=self.equality,b_eq=self.equal_target,bounds=bounds,
                       method='highs-ipm' if diagnostic else 'highs',
                       options={'time_limit':20.} if diagnostic else None)
        if not result.success and (not diagnostic or result.status!=1):
            raise ValueError('Joint work relaxation failed: '+result.message)
        return result

    def prove_lower_bound(self, collision_floors, historical):
        """Evaluate an independent dual bound for the collected necessary cuts."""
        objective=np.zeros(self.variables)
        objective[-1]=1.
        A=vstack(self.constraints,format='csc')
        ceiling=np.concatenate(self.ceilings)
        if historical:
            floors=self.mass_floor
        else:
            floors=collision_floors
            keep=np.ones(A.shape[0],dtype=bool)
            keep[self.transfer_row]=False
            A,ceiling=A[keep],ceiling[keep]
        lower=np.r_[np.zeros(self.n),floors,np.zeros(self.count+1)]
        box=list(zip(lower,self.proof_upper))
        r=linprog(objective,A_ub=A,b_ub=ceiling,A_eq=self.equality,b_eq=self.equal_target,
                  bounds=box,method='highs-ipm',options={'time_limit':30.})
        if not r.success:
            return dict(status=int(r.status),message=r.message)
        inequality=np.minimum(0.,r.ineqlin.marginals)
        if historical:
            self.pricing_duals=-inequality
        equality=r.eqlin.marginals
        residual=objective-A.T@inequality-self.equality.T@equality
        bound=ceiling@inequality+self.equal_target@equality+np.minimum(residual*lower,residual*self.proof_upper).sum()
        return dict(status=0,lower_bound=float(bound),primal_relaxation=float(r.fun),
                    inequality_rows=A.shape[0],scope='Includes zero spring rates. Static and spectral cuts use the original fixture.')

    def save_pricing(self, output, source_metadata):
        if not hasattr(self,'pricing_duals'):
            raise ValueError('Pricing requires a resolved original-fixture dual relaxation')
        first=np.cumsum([0]+[A.shape[0] for A in self.constraints])
        spectral=[]
        work=[]
        for block,category,v in self.pricing_cuts:
            multipliers=self.pricing_duals[first[block]:first[block+1]]
            keep=multipliers>1.e-12
            if category=='spectrum':
                spectral.append(v[:,keep]*(DT*np.sqrt(multipliers[keep])))
            else:
                work.append(v[:,keep]*np.sqrt(multipliers[keep]/self.target[keep]))
        forces=np.zeros((3*len(self.fixture_names),sum(w.shape[1] for w in work)))
        forces[self.free]=np.column_stack(work)
        np.savez_compressed(output,assembled_names=self.assembled_names,fixture_names=self.fixture_names,
                            principal=DT**2*self.pricing_duals[:first[1]],
                            spectral_fields=np.column_stack(spectral),work_fields=forces,**source_metadata)

    def optimize(self, iterations, trust_region, stable_segments):
        x=self.initial.copy()
        mass=self.reference_mass.copy()
        objective=np.zeros(self.variables)
        objective[-1]=1
        history=[]
        best=None
        lower=0.
        for iteration in range(iterations):
            step,work=self.evaluate(x,mass,near_boundary=stable_segments)
            mass_ok=(np.all(mass>=self.mass_floor-1.e-9)
                     and np.sum(abs(mass-self.base))<=self.transfer_limit+1.e-7)
            if mass_ok and step<=self.cap and (best is None or work<best[0]):
                best=(work,step,x.copy(),mass.copy())
            if trust_region and mass_ok and step>self.cap and iteration%4==0:
                trial=self.recover_stable(x,mass)
                if stable_segments:
                    on_segment=self.approach_from_stable(x,mass,best)
                    if on_segment is not None and (trial is None or on_segment[0]<trial[0]):
                        trial=on_segment
                if trial is not None and (best is None or trial[0]<best[0]):
                    best=trial
                    # This tangent keeps the relaxation accurate near the
                    # usable side of the timestep boundary.
                    self.evaluate(trial[2],trial[3])
            history.append(dict(iteration=iteration,step=step,work_ratio=work,work_lower_bound=lower))
            print(f'Iteration {iteration} work {work:.6f} step {step:.6f} lower bound {lower:.6f}',flush=True)
            if mass_ok and step<=self.cap and work<=1+1.e-7:
                break
            if trust_region:
                v=np.r_[x,mass]
                radius=np.r_[.35*np.maximum(x,.025),.35*mass]
                bounds=[(max(a,x-r),x+r) for (a,_),x,r in zip(self.bounds,v,radius)]
                r=self.solve_relaxation(objective,bounds+self.bounds[len(bounds):])
                x=.3*x+.7*r.x[:self.n]
                mass=.3*mass+.7*r.x[self.n:self.n+self.count]
            else:
                r=self.solve_relaxation(objective,self.bounds)
                lower=max(lower,float(r.fun))
                if lower>1.00001:
                    break
                x=r.x[:self.n]
                mass=r.x[self.n:self.n+self.count]
        if trust_region:
            diagnostic=self.solve_relaxation(objective,self.bounds,diagnostic=True)
            lower=float(diagnostic.fun) if diagnostic.success else None
        return best,lower,history


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','alternate','archive','audit','calibration','prototype','fitted','floor_archive','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--maximum-transfer-kg',type=float,default=24.52940126063111)
    cli.add_argument('--iterations',type=int,default=70)
    cli.add_argument('--trust-region',action='store_true')
    cli.add_argument('--proof',action='store_true',help='Verify dual bounds with and without the historical mass policy')
    cli.add_argument('--collision-floors-only',action='store_true',help='Omit the inherited 50 percent per-node mass floor')
    cli.add_argument('--stable-segments',action='store_true',help='Recover feasible joint rates and masses by exact timestep line search')
    cli.add_argument('--freeze-mass',action='store_true',help='Adjust spring rates while holding the existing mass plan fixed')
    cli.add_argument('--pricing-output',type=Path,help='Save dual costs for evaluating unused source-derived spring routes')
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    source=checksum(a.archive)
    recipe,fitted=load(a.prototype),load(a.fitted)
    original=load(a.original/'reference.json')
    if (not source==recipe['archive_sha256']==fitted['archive_sha256']==original['archive_sha256']
            or checksum(a.prototype)!=fitted['prototype_sha256'] or checksum(a.audit)!=recipe['audit_sha256']):
        raise ValueError('Joint work screen uses mismatched inputs')
    fixture=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    frame=node_table(fixture)
    native=archive_part(a.archive,'mochi_pickup_test')
    label=node_table(native)
    historical=node_table(archive_part(a.floor_archive,'mochi_roof_pull'))
    floor={}
    collision={}
    for n,v in frame.items():
        previous=historical['mochi_roof_pull__'+n.removeprefix('mochi_pickup_test__')]
        if not np.allclose(previous['position'],v['position'],rtol=0,atol=1.e-8):
            raise ValueError('Historical mass floor uses different CAD coordinates')
        collision_floor=min(label[n]['options']['nodeWeight'],
                            .30 if label[n]['options'].get('collision') else .05)
        collision[n]=collision_floor
        floor[n]=collision_floor if a.collision_floors_only else max(.5*previous['options']['nodeWeight'],collision_floor)
    coords={n:np.asarray(v) for n,v in recipe['points'].items()}
    added=recipe['added_mass_kg']
    delta=recipe['mass_changes_kg']
    new={(r['kind'],tuple(r['nodes'])):r['reference_rate'] for r in recipe['new_rows']}
    controlled,_=damping_control(native)
    full=assemble(controlled,coords,added,delta,new,1.)
    part=assemble(fixture,coords,added,delta,new,1.)
    keys=[(r['kind'],tuple(r['nodes'])) for r in fitted['rates']]
    start=np.array([r['rate'] for r in fitted['rates']])
    chassis=set(frame)|coords.keys()
    member_rates=fitted.get('member_rate_diagnostic',False)
    changes=scale_frame_damping(full,chassis,fitted.get('frame_damping_scale',1.))
    if changes!=fitted.get('frame_damping_changes',[]):
        raise ValueError('Fitted damping controls do not replay')
    for model in (full,part):
        apply_rates(model,keys,start,chassis,member_rates)
    train=original|{'levels':[v for v in original['levels'] if v['id'].endswith('+1')]}
    expected=read_cad_scores(a.original,original,a.audit,a.calibration)
    problem=CoFit(full,part,frame,keys,start,added,train,expected,a.maximum_transfer_kg,floor,a.freeze_mass,
                  collect_prices=a.pricing_output is not None)
    best,lower,history=problem.optimize(a.iterations,a.trust_region,a.stable_segments)
    out=dict(archive_sha256=source,prototype_sha256=checksum(a.prototype),seed_sha256=checksum(a.fitted),
             floor_archive_sha256=checksum(a.floor_archive),training_work_lower_bound=lower,iteration_history=history,
             force_weighted_upper_limit_ratio=1.10,step_limit=STEP_LIMIT,maximum_transfer_kg=a.maximum_transfer_kg,
             trust_region=a.trust_region,collision_floors_only=a.collision_floors_only,
             stable_segments=a.stable_segments,freeze_mass=a.freeze_mass,member_rate_diagnostic=member_rates)
    if a.proof:
        collision_floors=np.array([collision[n] for n in problem.moving])
        out['bounds']={}
        for tag,history_policy in (('chosen_mass_policy',True),('total_mass_only',False)):
            print(f'Checking dual bound with {tag}',flush=True)
            out['bounds'][tag]=problem.prove_lower_bound(collision_floors,history_policy)
            print(out['bounds'][tag],flush=True)
    if a.pricing_output:
        if not a.proof or not a.freeze_mass:
            raise ValueError('Route pricing requires a fixed-mass dual proof')
        problem.save_pricing(a.pricing_output,dict(
            archive_sha256=source,prototype_sha256=checksum(a.prototype),seed_sha256=checksum(a.fitted),
            original_setup_sha256=checksum(a.original/'reference.json'),audit_sha256=checksum(a.audit)))
    if best is not None:
        work,step,x,mass=best
        rates=x*problem.rate_scale
        mass_delta={n:float(v) for n,v in zip(problem.moving,mass-problem.base) if abs(v)>1.e-10}
        for model in (full,part):
            for r in model['nodes'][1:]:
                if isinstance(r,list) and r[0] in frame:
                    r[-1]['nodeWeight']=frame[r[0]]['options']['nodeWeight']+mass_delta.get(r[0],0.)
            apply_rates(model,keys,rates,chassis,member_rates)
        assembled=float(largest(step_matrix(full)[0])[0][-1])
        if abs(assembled-step)>1.e-7:
            raise ValueError('Selected rate and mass replay differs from the exact assembled step')
        out['candidate']=dict(original_work_ratio=work,assembled_step=assembled,changes_kg=mass_delta,
                              rates=[dict(kind=k,nodes=ids,rate=float(rate)) for (k,ids),rate in zip(keys,rates)])
        a.output.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')
        K,names=matrix(part)
        results={}
        for label,folder in (('original',a.original),('alternate',a.alternate)):
            spec=load(folder/'reference.json')
            if spec['archive_sha256']!=source:
                raise ValueError('Verification fixture differs from the sealed archive')
            ref=read_cad_scores(folder,spec,a.audit,a.calibration)
            results[label]=score(spec,response(K,fixtures(spec,names),names),ref)
        out['results']=results
    out['archive_unchanged']=checksum(a.archive)==source
    a.output.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
