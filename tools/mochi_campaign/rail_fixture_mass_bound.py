"""Quantify the minimum fixture-node mass needed by the frame timestep screen."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog, minimize
from scipy.sparse import diags
from scipy.sparse.linalg import splu

from distributed_rail_fit import archive_part, cad_rail_membership, damping_control, fixtures, largest, read_cad_scores
from frame_harness.build import node_table
from frame_harness.member_stiffness import rigid_map
from rail_span_screen import DT, STEP_LIMIT
from rail_step_bound import fixed_step
from run import checksum


class LoadWorkBound:
    """Use the least mass-weighted support reactions that balance each load."""

    def __init__(self, setup, positions, cad):
        names=list(positions)
        xyz=np.array(list(positions.values()))
        self.rigid=rigid_map(xyz-xyz.mean(axis=0))
        free,loads,_,stages=fixtures(setup,names)
        if np.any(loads[np.setdiff1d(np.arange(loads.shape[0]),free)]):
            raise ValueError('The work bound requires loads separate from fixed supports')
        self.loads=loads.reshape(len(names),3,-1)
        self.load_square=np.sum(self.loads**2,axis=1)
        self.reactions=np.array([names.index(n) for n in setup['supports']])
        self.support_modes=self.rigid.reshape(len(names),3,6)[self.reactions]
        self.wrench=self.rigid.T@loads
        self.stages=stages
        self.targets=np.array([sum(np.dot(f,cad[s['id']][n]) for n,f in s['forces'].items())/250
                               for s in stages])

    def evaluate(self, masses):
        reaction_modes=self.support_modes
        balance=np.einsum('nri,n,nrj->ij',reaction_modes,masses[self.reactions],reaction_modes)
        dual=np.linalg.solve(balance,self.wrench)
        scale=(1000/250)*DT**2/STEP_LIMIT
        work=scale*(self.load_square.T@(1/masses)+np.sum(self.wrench*dual,axis=0))
        gradient=-self.load_square/masses[:,None]**2
        gradient[self.reactions]-=np.sum((reaction_modes@dual)**2,axis=1)
        return work,scale*gradient.T

    def score(self, masses):
        work,_=self.evaluate(masses)
        return {s['id']:dict(minimum_force_weighted_mm=float(x),cad_mm=float(y),minimum_ratio=float(x/y),
                             excluded_by_work_gate=bool(x>1.1000001*y))
                for s,x,y in zip(self.stages,work,self.targets)}


class AssemblyHeadroom:
    """Mass-independent fixed stiffness/damping and its remaining step budget."""

    def __init__(self, part, frame_names, movable, fixed_operator=None, cap=STEP_LIMIT-1.e-5):
        if fixed_operator is None:
            operator,nodes,_=fixed_step(part,frame_names)
        else:
            operator,nodes=fixed_operator,node_table(part)
        self.names=list(nodes)
        self.xyz={n:v['position'] for n,v in nodes.items()}
        self.base=np.array([v['options']['nodeWeight'] for v in nodes.values()])
        self.movable=np.array([self.names.index(n) for n in movable])
        self.sealed=np.setdiff1d(np.arange(len(nodes)),self.movable)
        root=np.repeat(np.sqrt(self.base),3)
        self.operator=operator.multiply(root[:,None]).multiply(root[None,:]).tocsc()
        self.mass=None
        self.cap=cap
        self.guard_only=fixed_operator is not None
        self.minimum_mass=np.array([np.linalg.eigvalsh(
            self.operator[3*i:3*i+3,3*i:3*i+3].toarray())[-1]/self.cap for i in self.movable])

    def prepare(self, m):
        if self.mass is not None and np.array_equal(m,self.mass):
            return self.cut
        self.mass=m.copy()
        full=self.base.copy()
        full[self.movable]=m
        root=np.repeat(1/np.sqrt(full),3)
        A=self.operator.multiply(root[:,None]).multiply(root[None,:])
        eig,V=largest(A,12)
        self.peak=float(eig[-1])
        failed=eig>self.cap
        if failed.any():
            square=np.sum((V[:,failed]*root[:,None]).reshape(len(full),3,-1)**2,axis=1)
            rhs=self.cap*(square[self.sealed].T@full[self.sealed])-eig[failed]
            self.cut=(-self.cap*square[self.movable].T,rhs)
            self.solver=None
        else:
            self.cut=None
            if not self.guard_only:
                self.solver=splu(diags(np.repeat(STEP_LIMIT*full,3),format='csc')-self.operator)
        return self.cut


class AssemblyLoadWorkBound(LoadWorkBound):
    """Minimize the support reaction energy against the remaining assembled budget."""

    def __init__(self, headroom, setup, cad):
        super().__init__(setup,headroom.xyz,cad)
        self.headroom=headroom
        self.F=self.loads.reshape(3*len(headroom.names),-1)
        self.pin=(3*self.reactions[:,None]+np.arange(3)).ravel()
        self.E=np.zeros((len(self.F),len(self.pin)))
        self.E[self.pin,np.arange(len(self.pin))]=1.
        self.balance=self.rigid[self.pin].T

    def evaluate(self, masses):
        if self.headroom.prepare(masses) is not None:
            raise ValueError('The fixed assembly exceeds the proposed mass budget')
        X=self.headroom.solver.solve(np.column_stack((self.E,self.F)))
        p=len(self.pin)
        model=np.block([[X[self.pin,:p],self.balance.T],
                        [self.balance,np.zeros((6,6))]])
        reactions=np.linalg.solve(model,np.vstack((-X[self.pin,p:],-self.wrench)))[:p]
        h=self.F+self.E@reactions
        y=X[:,p:]+X[:,:p]@reactions
        if np.max(abs(self.rigid.T@h))>1.e-6:
            raise ValueError('Assembled trial reactions do not balance the load')
        scale=4*DT**2
        work=scale*np.sum(h*y,axis=0)
        gradient=-scale*STEP_LIMIT*np.sum(y.reshape(-1,3,y.shape[1])**2,axis=1)
        return work,gradient[self.headroom.movable].T


def minimum_receiving_mass(base, cases):
    targets=np.concatenate([1.10*c.targets for c in cases])

    def limits(m):
        responses=[c.evaluate(m) for c in cases]
        return 1-np.concatenate([result[0] for result in responses])/targets, np.vstack(
            [-result[1] for result in responses])/targets[:,None]

    # A uniform mass increase is a deterministic feasible start for this
    # optimistic problem, since its work bound is homogeneous of degree -1.
    start=base*max(1.,1.01*np.max(1-limits(base)[0]))
    result=minimize(lambda m:float(m.sum()),start,jac=lambda m:np.ones_like(m),
                    bounds=list(zip(base,[None]*len(base))), method='SLSQP',
                    constraints=[dict(type='ineq',fun=lambda m:limits(m)[0],jac=lambda m:limits(m)[1])],
                    options={'maxiter':250,'ftol':1e-10})
    if not result.success or min(limits(result.x)[0]) < -1e-7:
        raise ValueError('Could not solve the minimum fixture-node mass problem: '+result.message)
    return result.x


def moments(xyz):
    x,y,z=xyz.T
    return np.vstack((np.ones(len(xyz)),x,y,z,x*x,y*y,z*z,x*y,x*z,y*z))


def preserve_moments(nodes, receiving, added):
    # Test a deliberately generous donor envelope. Shell nodes can give
    # up mass down to zero here. This is a feasibility bound only.
    donors={n:v for n,v in nodes.items() if '__sh' in n and n not in receiving}
    P=moments(np.array([v['position'] for v in donors.values()]))
    target=moments(np.array([nodes[n]['position'] for n in receiving]))@added
    bounds=[(0.,v['options']['nodeWeight']) for v in donors.values()]
    solution=linprog(np.zeros(len(donors)),A_eq=P,b_eq=target,bounds=bounds,method='highs')
    if solution.status not in (0,2):
        raise ValueError('Mass-moment donor screen failed: '+solution.message)
    if not solution.success:
        return dict(moment_feasible=False)
    residual=float(np.max(abs(P@solution.x-target)))
    if residual>1.e-7:
        raise ValueError('Mass donor quantities do not balance the moments')
    return dict(moment_feasible=True,max_moment_residual=residual,
                donor_masses_removed_kg={n:float(m) for n,m in zip(donors,solution.x) if m>1e-8})


def mass_moment_screen(positions, base, protected, original, alternate, include_alternate=False,
                       rail_groups=(), headroom=None, donor_floor=.60, minimum_mass=None,
                       transfer_limit=None, work_ratio=1.10, rail_weights=None, step_guard=None,
                       safeguard=False):
    """Find a moment-preserving mass plan or disprove this optimistic relaxation."""
    count=len(base)
    I=np.eye(count)
    objective=np.r_[np.zeros(count),np.ones(count)]
    rows=np.vstack((np.column_stack((I,-I)),np.column_stack((-I,-I))))
    limits=np.r_[base,-base]
    if transfer_limit is not None:
        rows=np.vstack((rows,objective))
        limits=np.r_[limits,2*transfer_limit]
    M=moments(np.array(list(positions.values())))
    equal=np.column_stack((M,np.zeros_like(M)))
    equal_targets=M@base
    W=I if rail_weights is None else I/np.asarray(rail_weights)[:,None]
    for group in rail_groups:
        if len(group)<2:
            continue
        differences=W[group[1:]]-W[group[0]]
        equal=np.vstack((equal,np.column_stack((differences,np.zeros_like(differences)))))
        equal_targets=np.r_[equal_targets,differences@base]
    required=[original,alternate] if include_alternate else [original]
    targets=np.concatenate([work_ratio*c.targets for c in required])
    tied={i for g in rail_groups for i in g}
    keep=protected|np.isin(np.arange(count),list(tied))
    # A geometry-based demonstration may borrow up to 40% from the
    # remaining shell donors. The unrestricted runs also report the
    # lower bound without this illustrative donor floor.
    minimum=np.maximum(base*donor_floor,1.e-6) if rail_groups else np.full(count,1.e-6)
    minimum=np.where(keep,base,minimum)
    if minimum_mass is not None:
        minimum=np.maximum(minimum,minimum_mass)
    if headroom is not None:
        minimum=np.maximum(minimum,headroom.minimum_mass)
    if step_guard is not None:
        minimum=np.maximum(minimum,step_guard.minimum_mass)
    bounds=list(zip(minimum,[None]*count))+[(0.,None)]*count
    m=base.copy()
    anchor=None
    best=None

    def step_constraints(mass):
        cut=step_guard.prepare(mass) if step_guard is not None else None
        if cut is None and headroom is not None:
            cut=headroom.prepare(mass)
        return cut

    for iteration in range(100):
        if iteration==0 and np.any(m<minimum-1.e-9):
            raise ValueError('Certified mass bounds exclude the sealed starting point')
        step_cut=step_constraints(m)
        if step_cut is not None and safeguard and anchor is not None:
            rows=np.vstack((rows,np.column_stack((np.atleast_2d(step_cut[0]),np.zeros_like(np.atleast_2d(step_cut[0]))))))
            limits=np.r_[limits,np.atleast_1d(step_cut[1])]
            for _ in range(24):
                m=(anchor+m)*.5
                step_cut=step_constraints(m)
                if step_cut is None:
                    break
        if step_cut is None:
            observations=[c.evaluate(m) for c in required]
            work=np.concatenate([a[0] for a in observations])
            error=work/targets-1.
            if safeguard and (best is None or error.max()<best):
                best=float(error.max())
                anchor=m.copy()
            failed=error>1.e-7
            if not failed.any():
                transfer=.5*float(np.sum(abs(m-base)))
                results=dict(original=original.score(m))
                if alternate is not None:
                    results['alternate']=alternate.score(m)
                return dict(status='feasible_for_work_floor',iterations=iteration,transferred_kg=transfer,
                            fitting_work_ratio=work_ratio,
                            fixed_assembly_step=headroom.peak if headroom is not None else None,
                            guarded_step=step_guard.peak if step_guard is not None else None,
                            peak_moment_residual=float(np.max(abs(M@(m-base)))),
                            mass_changes_kg={n:float(v) for n,v in zip(positions,m-base) if abs(v)>1.e-8},
                            results=results)
            # A tangent lower bound on the convex energy is a necessary
            # linear inequality for feasible masses.
            gradient=np.vstack([a[1] for a in observations])/targets[:,None]
            cuts=gradient[failed]
            ceilings=cuts@m-error[failed]
        else:
            cuts,ceilings=np.atleast_2d(step_cut[0]),np.atleast_1d(step_cut[1])
        rows=np.vstack((rows,np.column_stack((cuts,np.zeros_like(cuts)))))
        limits=np.r_[limits,ceilings]
        if safeguard:
            scale=np.r_[base,base]
            result=linprog(objective*scale,A_ub=rows*scale,b_ub=limits,A_eq=equal*scale,b_eq=equal_targets,
                           bounds=[(lo/s,None) for (lo,_),s in zip(bounds,scale)],method='highs-ipm')
        else:
            scale=1.
            result=linprog(objective,A_ub=rows,b_ub=limits,A_eq=equal,b_eq=equal_targets,bounds=bounds,method='highs')
        if result.status==2:
            return dict(status='infeasible_for_work_floor',iterations=iteration+1)
        if not result.success:
            raise ValueError('Mass/moment relaxation failed: '+result.message)
        m=(result.x*scale)[:count]
    record=dict(status='iteration_limit',iterations=100)
    if best is not None:
        record['best_observed_work_ratio']=work_ratio*(1+best)
        record['best_guarded_mass_candidate']=dict(
            peak_moment_residual=float(np.max(abs(M@(anchor-base)))),
            transferred_kg=.5*float(np.sum(abs(anchor-base))),
            mass_changes_kg={n:float(v) for n,v in zip(positions,anchor-base) if abs(v)>1.e-8},
        )
        if step_guard is not None:
            if step_guard.prepare(anchor) is not None:
                raise ValueError('Recorded best mass point violates the protected timestep')
            record['best_guarded_mass_candidate']['guarded_step']=step_guard.peak
    return record


def minimax_work_floor(positions, base, headroom, cases):
    """Find a feasible abstract mass distribution or bound its best possible worst case."""
    M=moments(np.array(list(positions.values())))
    equal=np.column_stack((M,np.zeros(len(M))))
    objective=np.r_[np.zeros(len(base)),1.]
    bounds=[(max(float(m),1.e-6),None) for m in headroom.minimum_mass]+[(0.,None)]
    targets=np.concatenate([1.10*c.targets for c in cases])
    # Scale the linear-program variables by sealed masses to keep very light
    # shell stations and heavier frame supports in comparable ranges.
    equal[:,:-1]*=base
    weight=np.r_[base,1.]
    bounds=[(lo/s,None) for (lo,_),s in zip(bounds,weight)]
    cuts=[]; ceilings=[]
    m=base.copy()
    anchor=base.copy()
    lower=None
    best=None
    for iteration in range(120):
        constraint=headroom.prepare(m)
        if constraint is not None:
            cuts.extend(np.column_stack((constraint[0]*base,np.zeros(len(constraint[1])))))
            ceilings.extend(constraint[1])
            # Keep the valid modal cuts from an outlying LP trial.
            # Evaluate elastic work at a feasible point along that move.
            for _ in range(25):
                m=anchor+.5*(m-anchor)
                if headroom.prepare(m) is None:
                    break
            else:
                m=anchor.copy()
        evaluations=[c.evaluate(m) for c in cases]
        error=np.concatenate([entry[0] for entry in evaluations])/targets
        worst=float(np.max(error))
        if best is None or worst<best:
            best=worst
            anchor=m.copy()
        if worst<=1.0000001:
            return dict(status='feasible_for_work_floor',iterations=iteration,
                        lower_bound_on_worst_normalized_work=lower,achieved_worst_normalized_work=worst,
                        transferred_kg=.5*float(np.sum(abs(m-base))),
                        changes_kg={n:float(x) for n,x in zip(positions,m-base) if abs(x)>1.e-8})
        grad=np.vstack([a[1] for a in evaluations])/targets[:,None]
        cuts.extend(np.column_stack((grad*base,-np.ones(len(error)))))
        ceilings.extend(grad@m-error)
        result=linprog(objective,A_ub=np.array(cuts),b_ub=ceilings,A_eq=equal,
                       b_eq=M@base,bounds=bounds,method='highs')
        if not result.success:
            raise ValueError('Minimax mass lower bound failed: '+result.message)
        lower=float(result.fun)
        if lower>1.0000001:
            return dict(status='infeasible_for_work_floor',iterations=iteration+1,
                        lower_bound_on_worst_normalized_work=lower,best_observed_normalized_work=best)
        m=result.x[:-1]*base
    return dict(status='iteration_limit',iterations=120,lower_bound_on_worst_normalized_work=lower,
                best_observed_normalized_work=best)


def rail_mass_groups(path, audit, archive, positions):
    rail=json.loads(path.read_bytes())
    if rail['cad_audit_sha256']!=checksum(audit) or rail['archive_sha256']!=archive:
        raise ValueError('Rail span definitions do not match the sealed geometry')
    sections=json.loads(audit.read_bytes())['sections']
    names=list(positions)
    xyz=np.array(list(positions.values()))
    assigned=set()
    groups=[]
    for scope in ('front_transition','front_and_main_rails'):
        spans=[e|dict(radius_m=sections[e['member']]['radius_m'])
               for e in rail['results'][scope][0]['fit']['spans']]
        rails=cad_rail_membership(spans,names,xyz)
        sites={n for n in set().union(*rails.values()) if '__sh' in n}-assigned
        groups.append(sorted(names.index(n) for n in sites))
        assigned.update(sites)
    return groups


def rail_station_weights(positions, groups):
    """Tie mass per longitudinal metre while keeping mirrored stations equal."""
    y=np.array([v[1] for v in positions.values()])
    weights=np.ones(len(y))
    for group in groups:
        stations,membership=np.unique(np.round(y[group],6),return_inverse=True)
        if len(stations)>1:
            boundaries=np.r_[stations[0],(stations[1:]+stations[:-1])/2,stations[-1]]
            lengths=np.diff(boundaries)
            weights[group]=lengths[membership]/lengths.mean()
    return weights


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','archive','audit','calibration','output'):
        cli.add_argument(name,type=Path)
    cli.add_argument('--rail-spans',type=Path,help='Also screen ballast distributed over measured lower rails')
    cli.add_argument('--assembled',action='store_true',help='Screen the remaining assembled step budget as well')
    cli.add_argument('--historical-mass',nargs=4,metavar=('FLOOR_ARCHIVE','FLOOR_MODEL','PRIOR_ARCHIVE','PRIOR_MODEL'),
                     help='Run only the assembled checks using the recorded four-corner mass policy')
    a=cli.parse_args()
    folders={'original':a.original,'alternate':a.alternate}
    setups={k:json.loads((folder/'reference.json').read_bytes()) for k,folder in folders.items()}
    archive=checksum(a.archive)
    if any(s['archive_sha256']!=archive for s in setups.values()):
        raise ValueError('Both fixtures must use the sealed archive')
    part=json.loads((a.original/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    nodes=node_table(part)
    if a.historical_mass:
        record=historical_mass_screen(a,nodes,folders,setups,archive)
        a.output.write_text(json.dumps(record,indent=2,allow_nan=False),encoding='utf-8')
        return
    relevant=sorted(set().union(*(set(s['supports'])|
                    {n for level in s['levels'] for n in level['forces']} for s in setups.values())))
    positions={n:nodes[n]['position'] for n in relevant}
    masses=np.array([nodes[n]['options']['nodeWeight'] for n in relevant])
    cases={k:LoadWorkBound(s,positions,read_cad_scores(folders[k],s,a.audit,a.calibration))
           for k,s in setups.items()}
    record=dict(archive_sha256=archive,step_seconds=DT,step_limit=STEP_LIMIT,
        scope='Optimistic lower bound with all nonframe stiffness and damping omitted.',
        frame_mass_kg=sum(n['options']['nodeWeight'] for n in nodes.values()),
        original_mass_at_fixture_nodes_kg=float(masses.sum()),
        baseline={k:c.score(masses) for k,c in cases.items()})
    for label,trained in (('fit_original',[cases['original']]),('both_limits_diagnostic',list(cases.values()))):
        new=minimum_receiving_mass(masses,trained)
        add=new-masses
        record[label]=dict(
            minimum_mass_moved_to_fixture_nodes_kg=float(add.sum()),
            extra_mass_by_node_kg={n:float(x) for n,x in zip(relevant,add) if x>1e-8},
            donor_diagnostic=preserve_moments(nodes,relevant,add),
            results={k:c.score(new) for k,c in cases.items()})
    movable=sorted(set(relevant)|{n for n in nodes if '__sh' in n})
    point_map={n:nodes[n]['position'] for n in movable}
    weights=np.array([nodes[n]['options']['nodeWeight'] for n in movable])
    protected=np.isin(movable,relevant)
    reference={k:read_cad_scores(folders[k],s,a.audit,a.calibration) for k,s in setups.items()}
    work={k:LoadWorkBound(s,point_map,reference[k]) for k,s in setups.items()}
    args=(point_map,weights,protected,work['original'],work['alternate'])
    record['moment_constrained_original']=mass_moment_screen(*args)
    record['moment_constrained_both_diagnostic']=mass_moment_screen(*args,include_alternate=True)
    groups=[]
    if a.rail_spans is not None:
        groups=rail_mass_groups(a.rail_spans,a.audit,archive,point_map)
        record['cad_rail_mass_original']=mass_moment_screen(*args,rail_groups=groups)
        record['cad_rail_mass_groups']=[[movable[i] for i in group] for group in groups]
    if a.assembled:
        controlled,_=damping_control(archive_part(a.archive,'mochi_pickup_test'))
        headroom=AssemblyHeadroom(controlled,set(nodes),movable)
        coupled={k:AssemblyLoadWorkBound(headroom,s,reference[k]) for k,s in setups.items()}
        record['coupled_baseline']={k:c.score(weights) for k,c in coupled.items()}
        record['coupled_rail_mass_original']=mass_moment_screen(
            point_map,weights,protected,coupled['original'],coupled['alternate'],
            rail_groups=groups,headroom=headroom)
        record['coupled_rail_mass_relaxed_original']=mass_moment_screen(
            point_map,weights,protected,coupled['original'],coupled['alternate'],
            rail_groups=groups,headroom=headroom,donor_floor=0.)
        record['coupled_shell_mass_original']=mass_moment_screen(
            point_map,weights,protected,coupled['original'],coupled['alternate'],headroom=headroom)
        # Feasibility diagnostics may use both setups, but never feed their
        # masses to a train/held-out fitted candidate.
        whole=sorted(nodes)
        all_points={n:nodes[n]['position'] for n in whole}
        all_mass=np.array([nodes[n]['options']['nodeWeight'] for n in whole])
        broad=AssemblyHeadroom(controlled,set(nodes),whole)
        bounds={k:AssemblyLoadWorkBound(broad,s,reference[k]) for k,s in setups.items()}
        record['coupled_all_frame_mass_diagnostic']=minimax_work_floor(
            all_points,all_mass,broad,list(bounds.values()))
    a.output.write_text(json.dumps(record,indent=2,allow_nan=False),encoding='utf-8')


def historical_mass_screen(args,nodes,folders,setups,archive):
    floor_path,floor_model,prior_path,prior_model=args.historical_mass
    names=sorted(nodes)
    positions={n:nodes[n]['position'] for n in names}
    root='mochi_pickup_test'
    released=archive_part(args.archive,root)
    release_nodes=node_table(released)
    base=np.array([release_nodes[n]['options']['nodeWeight'] for n in names])
    if not np.array_equal(base,[nodes[n]['options']['nodeWeight'] for n in names]):
        raise ValueError('Fixture masses differ from the sealed frame')

    def matched_mass(path,model):
        source=node_table(archive_part(path,model))
        matched=[source[model+'__'+n.removeprefix(root+'__')] for n in names]
        if not np.allclose([n['position'] for n in matched],list(positions.values()),atol=1.e-8,rtol=0):
            raise ValueError('Historical archive has different frame coordinates')
        return np.array([n['options']['nodeWeight'] for n in matched])

    old_mass=matched_mass(floor_path,floor_model)
    prior_mass=matched_mass(prior_path,prior_model)
    minimum=np.maximum(.5*old_mass,[.30 if release_nodes[n]['options'].get('collision') else .05 for n in names])
    transfer=.5*float(np.sum(abs(base-prior_mass)))
    controlled,_=damping_control(released)
    headroom=AssemblyHeadroom(controlled,set(nodes),names)
    bounds={k:AssemblyLoadWorkBound(headroom,s,read_cad_scores(folders[k],s,args.audit,args.calibration))
            for k,s in setups.items()}
    fixed=np.zeros(len(names),dtype=bool)
    cases=(positions,base,fixed,bounds['original'],bounds['alternate'])
    policy=dict(headroom=headroom,minimum_mass=minimum)
    original=mass_moment_screen(*cases,**policy,transfer_limit=transfer)
    uncapped=mass_moment_screen(*cases,**policy)
    # Joint feasibility is diagnostic. It can disprove the envelope, but does
    # not produce inputs for the withheld-support fit.
    joint=mass_moment_screen(*cases,**policy,include_alternate=True,transfer_limit=transfer)
    result=dict(archive_sha256=archive,floor_archive_sha256=checksum(Path(floor_path)),
                previous_archive_sha256=checksum(Path(prior_path)),frame_nodes=len(names),frame_mass_kg=float(base.sum()),
                transfer_limit_kg=transfer,floor='Half the older mass at the matched node, with collision and noncollision minima of 0.30 and 0.05 kg.',
                original_within_prior_transfer=original,original_uncapped=uncapped,both_layouts_diagnostic=joint)
    if args.rail_spans is not None:
        groups=rail_mass_groups(args.rail_spans,args.audit,archive,positions)
        result['cad_rail_mass_groups']=[[names[i] for i in group] for group in groups]
        result['cad_rail_spans_sha256']=checksum(args.rail_spans)
        result['original_with_geometry_prior']=mass_moment_screen(
            *cases,**policy,transfer_limit=transfer,rail_groups=groups,donor_floor=0.)
        # Leave room between the best possible work and the allowed CAD error
        # for the eventual graph, which cannot realize an arbitrary operator.
        result['original_with_geometry_margin']=mass_moment_screen(
            *cases,**policy,transfer_limit=transfer,rail_groups=groups,donor_floor=0.,work_ratio=.90)
        weights=rail_station_weights(positions,groups)
        result['cad_rail_station_weights']={names[i]:float(weights[i]) for group in groups for i in group}
        result['original_with_station_length_prior']=mass_moment_screen(
            *cases,**policy,transfer_limit=transfer,rail_groups=groups,donor_floor=0.,rail_weights=weights)
    return result


if __name__=='__main__':
    main()
