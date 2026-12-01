"""Fit positive chassis springs on existing stations under the welded-frame step budget."""
import argparse
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import eigsh, splu
from scipy.spatial import cKDTree

from frame_load_path import edge, stiffness, table
from frame_port_compare import (
    PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, relative,
)
from rail_span_screen import DT, STEP_LIMIT, score
from run import checksum
from frame_harness.build import node_table
from frame_harness.torsion import gradient
from rigid_bracing import assemble_step_budget


RAYLEIGH_SECONDS=4e-5


def archive_part(path, model):
    with ZipFile(path) as archive:
        return json.loads(archive.read(f'vehicles/{model}/{model}.jbeam'))[model]


def step_matrix(part):
    nodes=node_table(part)
    columns,coefficients,*_=assemble_step_budget(part,nodes,[],adjust_sliders=False)
    return (columns.multiply(coefficients)@columns.T).tocsc(),list(nodes)


def spring_columns(rows, positions, names):
    ids={name:i for i,name in enumerate(names)}
    indices=[];cols=[];values=[]
    for i,(kind,nodes) in enumerate(rows):
        xyz=np.array([positions[n] for n in nodes])
        if kind=='axial':
            d=xyz[1]-xyz[0]
            d/=np.linalg.norm(d)
            columns=np.r_[-d,d]
        else:
            columns=gradient(xyz).ravel()
        indices.extend(3*ids[n]+j for n in nodes for j in range(3))
        cols.extend([i]*len(columns))
        values.extend(columns)
    return coo_matrix((values,(indices,cols)),shape=(3*len(names),len(rows))).tocsc()


def fixtures(setup, names):
    index={name:i for i,name in enumerate(names)}
    tests={t['id']:t for t in setup['test_cases']}
    rack=tests['rack_lateral']['sites']
    pivots=sorted({n for k,t in tests.items() if not k.startswith('rack_') for n in t['sites']})
    stages=[row for row in setup['levels'] if row['forces']]
    F=np.zeros((len(names)*3,len(stages)))
    W=np.zeros((len(names)*3,len(stages),3))
    for i,row in enumerate(stages):
        for node,f in row['forces'].items():
            F[index[node]*3:index[node]*3+3,i]=f
        test=tests[row['id'].rsplit('_',1)[0]]
        opposing=pivots if test['id'].startswith('rack_') else rack
        for ports,sign in ((test['sites'],1),(opposing,-1)):
            for node in ports:
                offset=3*index[node]
                W[offset:offset+3,i]+=sign*np.eye(3)/len(ports)
    fixed=[3*index[n]+axis for n in setup['supports'] for axis in range(3)]
    free=np.setdiff1d(np.arange(len(names)*3),fixed)
    return free,F,W,stages


def angular_key(nodes):
    a,b,c,d=nodes
    return min((a,b,c,d),(d,b,c,a),(a,c,b,d),(d,c,b,a))


def cad_rail_membership(spans, names, xyz):
    membership={}
    for e in spans:
        a,b=np.array(e['endpoints_m'])
        axis=b-a
        u=np.clip((xyz-a)@axis/(axis@axis),0,1)
        # Include mapped nodes within 40 mm of the exterior of the CAD tube.
        within=np.linalg.norm(xyz-a-u[:,None]*axis,axis=1)<=e['radius_m']+.04
        membership.setdefault(e['member'],set()).update(n for n,keep in zip(names,within) if keep)
    return membership


def available_springs(old, positions, beams, bars, fixture_ports, mixed, cad_rails, reallocate=False):
    def known(n):
        return n.replace('mochi_nov28_pivot__','mochi_pickup_test__',1)
    old_pos={known(r[0]):np.asarray(r[1:4]) for r in table(old,'nodes')}
    if not positions.keys()<=old_pos.keys() or max(np.linalg.norm(p-old_pos[n]) for n,p in positions.items())>1e-5:
        raise ValueError('Archived routing uses a different chassis')
    eligible={n for n,p in positions.items() if (n in fixture_ports or '__sh' in n)
              and p[1]<2.0 and 'fastener' not in n}
    names=sorted(eligible)
    xyz=np.array([positions[n] for n in names])
    distance,reflection=cKDTree(xyz).query(xyz*[-1,1,1])
    mirror={n:names[j] for i,(n,j) in enumerate(zip(names,reflection))
            if distance[i]<.02 and reflection[j]==i}
    candidates=set()
    if reallocate:
        # The member Lua controller changes marked springs at runtime. Keep
        # those rows and any explicitly grouped release paths sealed.
        for p,o in beams.items():
            if (all(n in mirror for n in p) and o.get('beamType','|NORMAL')=='|NORMAL'
                and o['beamSpring']>0 and not o.get('breakGroup')
                and not any(key.startswith('member') for key in o)):
                candidates.add(('axial',p))
    for row in table(old,'beams'):
        p=edge([known(n) for n in row[:2]])
        o=row[-1]
        if (p not in beams and all(n in mirror for n in p)
            and o.get('beamType','|NORMAL')=='|NORMAL' and not o.get('breakGroup')
            and o.get('beamPrecompression',1)==1 and np.linalg.norm(positions[p[1]]-positions[p[0]])>.12):
            candidates.add(('axial',p))
    tubes={}
    if cad_rails is not None:
        tubes=cad_rail_membership(cad_rails,names,xyz)
        for attached in tubes.values():
            for a,b in combinations(sorted(attached&mirror.keys()),2):
                p=(a,b)
                if p not in beams and np.linalg.norm(positions[b]-positions[a])>.12:
                    candidates.add(('axial',p))
    if mixed:
        existing={angular_key(row[:4]) for row in bars}
        for row in table(old,'torsionbars'):
            nodes=tuple(known(n) for n in row[:4])
            key=angular_key(nodes)
            if key in existing or not all(n in mirror for n in nodes) or row[-1].get('breakGroup'):
                continue
            if not all(edge([a,b]) in beams for a,b in zip(key,key[1:])):
                continue
            a,b,c,d=[positions[n] for n in key]
            axis=c-b
            length=np.linalg.norm(axis)
            if length>.10 and min(np.linalg.norm(np.cross(v,axis))/length for v in (a-b,d-c))>.06:
                candidates.add(('angular',key))

    def reflected(row):
        kind,nodes=row
        points=[mirror[n] for n in nodes]
        return kind,edge(points) if kind=='axial' else angular_key(points)

    groups={tuple(sorted({p,reflected(p)})) for p in candidates if reflected(p) in candidates
            and (p[0]!='axial' or (p[1] in beams)==(reflected(p)[1] in beams))}
    pairs=sorted(p for group in sorted(groups) for p in group)
    return pairs,sorted(groups),{body:sorted(stations) for body,stations in tubes.items()}


def read_cad_scores(folder, setup, audit, calibration):
    scores=json.loads((folder/'comparison.json').read_bytes())
    inputs=(folder/'reference.json',audit,calibration/'welded-panels.json',calibration/'material-snapshot.json')
    if (scores['archive_sha256']!=setup['archive_sha256']
        or any(scores['source_sha256'].get(f.name)!=checksum(f) for f in inputs)):
        raise ValueError('Stored CAD scores do not match the declared fixture and material inputs')
    return {case['case']:{n:np.asarray(v['cad_span_mm']) for n,v in case['ports'].items()} for case in scores['tests']}


def damping_control(part):
    """Apply the investigated damping-only control to a cloned assembly."""
    controlled=deepcopy(part)
    changes=[]
    for section,key in (('beams','beamDamp'),('torsionbars','damp')):
        for i,row in enumerate(controlled[section][1:],1):
            if not isinstance(row,list):
                continue
            nodes=row[:-1]
            o=row[-1]
            front=any(f'__mount_{side}_lower_inner_' in n for n in nodes for side in ('FL','FR'))
            rear=any(f'__mount_{side}_trailing_ball' in n for n in nodes for side in ('RL','RR'))
            if o.get(key,0)>0 and o.get('beamType','|NORMAL')=='|NORMAL' and (front or rear):
                before=o[key]
                o[key]*=.4 if front else .5
                changes.append(dict(section=section,index=i,nodes=nodes,before=before,after=o[key]))
    return controlled,changes


def response(K, protocol, names):
    free,F,_,stages=protocol
    u=np.zeros_like(F)
    u[free]=splu(K[free][:,free]).solve(F[free])
    if np.max(abs((K@u-F)[free]))>1e-4:
        raise ValueError('Candidate does not satisfy static equilibrium')
    return {stage['id']:dict(zip(names,1000*u[:,i].reshape(-1,3))) for i,stage in enumerate(stages)}


def largest(K, count=1):
    initial=np.random.default_rng(12).normal(size=K.shape[0])
    e,v=eigsh(K,k=count,which='LA',tol=1e-8,v0=initial)
    return e,v


def project_box_halfspaces(point, lower, cuts, ceilings):
    """Project onto the exact rate box and accumulated Rayleigh inequalities."""
    if not len(cuts):
        return np.clip(point,lower,1.)
    magnitude=np.linalg.norm(cuts,axis=1)
    take=magnitude>1.e-12
    if not np.any(take):
        return np.clip(point,lower,1.)
    A=np.asarray(cuts)[take]/magnitude[take,None]
    b=np.asarray(ceilings)[take]/magnitude[take]

    def dual(multiplier):
        x=np.clip(point-A.T@multiplier,lower,1.)
        change=x-point
        slack=b-A@x
        return float(multiplier@slack-.5*(change@change)),slack

    result=minimize(dual,np.zeros(len(b)),jac=True,method='L-BFGS-B',
                    bounds=[(0.,None)]*len(b),options={'maxiter':250,'ftol':1.e-14,'gtol':1.e-10})
    return np.clip(point-A.T@result.x,lower,1.)


def fit(K,B,H,step,group_index,k0,train,target,tolerance,lower,cycles=7,field=None,modal=None,
        projected_steps=0):
    free,F,W,_=train
    F,W=F[free],W[free]
    base=K[free][:,free]
    bf=B[free]
    cuts=[];ceilings=[]

    def stiffness_change(x):
        return B.multiply(k0*x[group_index])@B.T

    def step_change(x):
        return H.multiply(x[group_index])@H.T

    def stats(x, penalty):
        values=k0*x[group_index]
        solver=splu((base+bf.multiply(values)@bf.T).tocsc())
        u=solver.solve(F)
        strain=bf.T@u
        work=np.sum(u*F,axis=0)
        wr=np.log(work/target[0])/.10
        relative_mm=1000*np.einsum('dka,dk->ka',W,u)
        rr=(relative_mm-target[1])/tolerance[:,None]
        gradient=-np.sum(strain**2*(wr/(work*.10))[None,:],axis=1)
        adjoint_rhs=1000*np.einsum('dka,ka->dk',W,rr/tolerance[:,None])
        result=.5*(np.sum(wr**2)+np.sum(rr**2))
        if field is not None:
            indices,target_field,field_weights=field
            difference=(1000*u[indices]-target_field)*field_weights
            adjoint_rhs[indices]+=1000*field_weights*difference
            result+=.5*np.sum(difference**2)
        adjoint=solver.solve(adjoint_rhs)
        gradient-=np.sum((bf.T@adjoint)*strain,axis=1)
        by_group=np.bincount(group_index,weights=k0*gradient,minlength=len(x))
        if modal is not None:
            matrix,offset=modal
            error=offset+matrix@x
            result+=.5*(error@error)
            by_group+=matrix.T@error
        if cuts:
            cut=np.asarray(cuts)
            excess=np.maximum(cut@x-ceilings,0)
            result+=.5*penalty*(excess@excess)
            by_group+=penalty*(cut.T@excess)
        return result,by_group

    size=int(np.max(group_index)+1)
    x=np.zeros(size)
    diagnostics=[]
    cap=STEP_LIMIT-.002
    for cycle in range(cycles):
        result=minimize(stats,x,args=(5000.*(cycle+1),),jac=True,method='L-BFGS-B',
                        bounds=[(float(bound),1.) for bound in lower],options={'maxiter':150,'ftol':1e-8})
        x=result.x
        eigen,v=largest(step+step_change(x),8)
        diagnostics.append(dict(iteration=cycle,score=float(stats(x,0)[0]),largest_step=float(eigen[-1])))
        print(f'Cycle {cycle} original loss {diagnostics[-1]["score"]:.3f}, timestep value {eigen[-1]:.5f}',flush=True)
        if eigen[-1]<=cap+.0001:
            break
        for value,mode in zip(eigen,v.T):
            if value<=cap:
                continue
            cuts.append(np.bincount(group_index,weights=(H.T@mode)**2,minlength=size))
            ceilings.append(float(cap-mode@(step@mode)))
    if projected_steps:
        def feasible(point):
            for _ in range(20):
                trial=project_box_halfspaces(point,lower,cuts,ceilings)
                eigen,modes=largest(step+step_change(trial),6)
                if eigen[-1]<=STEP_LIMIT-.0002:
                    return trial,float(eigen[-1])
                for e,v in zip(eigen,modes.T):
                    if e>cap:
                        cuts.append(np.bincount(group_index,weights=(H.T@v)**2,minlength=size))
                        ceilings.append(float(cap-v@(step@v)))
            return None,None

        projected,peak=feasible(x)
        if projected is not None:
            x=projected
            original_loss,gradient=stats(x,0.)
            diagnostics.append(dict(phase='spectral_projection',score=float(original_loss),largest_step=peak))
            rate=.04/max(float(np.linalg.norm(gradient,np.inf)),1.)
            for iteration in range(projected_steps):
                trial,peak=feasible(x-rate*gradient)
                if trial is not None:
                    objective,slope=stats(trial,0.)
                    if objective<original_loss:
                        x,original_loss,gradient=trial,objective,slope
                        diagnostics.append(dict(phase='feasible_descent',iteration=iteration,
                                                score=float(original_loss),largest_step=peak))
                        print(f'Feasible step {iteration} original loss {original_loss:.3f}, timestep {peak:.6f}',
                              flush=True)
                        rate*=1.35
                        continue
                rate*=.5
                if rate<1.e-9:
                    break
    if largest(step+step_change(x))[0][-1]>STEP_LIMIT:
        low,high=0.,1.
        for _ in range(25):
            mid=(low+high)/2
            if largest(step+step_change(x*mid))[0][-1]>STEP_LIMIT:
                high=mid
            else:
                low=mid
        x=x*low
    return x,stiffness_change(x),step_change(x),diagnostics


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','archive','predecessor','audit','calibration','output'):
        cli.add_argument(name,type=Path)
    cli.add_argument('--mixed',action='store_true',help='Include archived angular rows with surviving supports')
    cli.add_argument('--full-step',action='store_true',help='Fit with the damping-only control and the full assembled step operator')
    cli.add_argument('--cad-rail-links',type=Path,
                     help='Use the screened rail spans in this receipt to test new axial chords along the measured rails')
    cli.add_argument('--reallocate',action='store_true',
                     help='Also fit the rates of eligible existing mirrored numerical chassis beams')
    cli.add_argument('--max-groups',type=int,default=140)
    args=cli.parse_args()
    if args.max_groups<1:
        cli.error('At least one group is required')
    folders={'original':args.original,'alternate':args.alternate}
    setups={k:json.loads((folder/'reference.json').read_bytes()) for k,folder in folders.items()}
    if any(setups['original'][k]!=setups['alternate'][k] for k in ('archive_sha256','manifest_sha256','welded_components')):
        raise ValueError('Fixtures use different sealed inputs')
    source=setups['original']['archive_sha256']
    if checksum(args.archive)!=source:
        raise ValueError('Installed ZIP differs from sealed fixtures')
    baseline=archive_part(args.archive,'mochi_pickup_test')
    old=archive_part(args.predecessor,'mochi_nov28_pivot')
    reference={k:read_cad_scores(folder,setups[k],args.audit,args.calibration) for k,folder in folders.items()}
    cad_rails=None
    if args.cad_rail_links is not None:
        rail=json.loads(args.cad_rail_links.read_bytes())
        if rail['cad_audit_sha256']!=checksum(args.audit) or rail['archive_sha256']!=source:
            raise ValueError('Rail span definitions do not match the sealed geometry')
        sections=json.loads(args.audit.read_bytes())['sections']
        cad_rails=[e|dict(radius_m=sections[e['member']]['radius_m'])
                   for e in rail['results']['front_and_main_rails'][0]['fit']['spans']]
    part=json.loads((args.original/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    positions={row[0]:np.asarray(row[1:4]) for row in table(part,'nodes')}
    beams={edge(row[:2]):row[-1] for row in table(part,'beams')}
    if len(beams)!=len(part['beams'])-1 or any(v.get('beamPrecompression',1)!=1 for v in beams.values()):
        raise ValueError('The isolated chassis needs unique unstressed axial rows')
    bars=list(table(part,'torsionbars'))
    K,indices=stiffness(beams,bars,positions)
    names=list(indices)
    original=setups['original']
    training=original|{'levels':[s for s in original['levels'] if s['id'].endswith('+1')]}
    train=fixtures(training,names)
    stages=train[-1]
    free,F,_,_=train
    u=np.zeros_like(F)
    u[free]=splu(K[free][:,free]).solve(F[free])
    pair,groups,rail_nodes=available_springs(old,positions,beams,bars,set(original['rest']),args.mixed,
                                           cad_rails,args.reallocate)
    lookup={p:i for i,p in enumerate(pair)}
    B=spring_columns(pair,positions,names)
    node_mass={row[0]:row[-1]['nodeWeight'] for row in table(part,'nodes')}
    inv_mass=np.repeat(1/np.sqrt([node_mass[n] for n in names]),3)
    H=B.multiply(inv_mass[:,None]).tocsc()
    old_rates=np.array([beams[p]['beamSpring'] if kind=='axial' and p in beams else 0.
                        for kind,p in pair])
    step_per_rate=np.full(len(pair),DT**2+2*DT*RAYLEIGH_SECONDS)
    # Adjust spring rate independently on existing numerical rows. Their
    # damping is already included in the sealed or controlled step operator.
    step_per_rate[old_rates>0]=DT**2
    capacity=1/np.asarray(H.power(2).sum(axis=0)).ravel()/step_per_rate
    sensitivity=np.mean(capacity[:,None]*(B.T@u)**2/np.sum(u*F,axis=0),axis=1)
    if args.reallocate:
        existing=[g for g in groups if old_rates[lookup[g[0]]]>0]
        additions=[g for g in groups if old_rates[lookup[g[0]]]==0]
        # Keep the independent geometry routes represented while fitting the
        # strongest existing paths. Only the original fixture ranks the rows.
        selected=additions+sorted(existing,key=lambda g:-sum(sensitivity[lookup[p]] for p in g))[:args.max_groups]
    else:
        selected=sorted(groups,key=lambda g:-sum(sensitivity[lookup[p]] for p in g))[:args.max_groups]
    ordered=[p for group in selected for p in group]
    active=[lookup[p] for p in ordered]
    grouping=np.repeat(np.arange(len(selected)),[len(g) for g in selected])
    lower=np.zeros(len(selected))
    for i,g in enumerate(selected):
        group_rows=[lookup[p] for p in g]
        if old_rates[group_rows[0]]>0:
            scale=min(capacity[group_rows]/old_rates[group_rows])
            capacity[group_rows]=old_rates[group_rows]*scale
            lower[i]=-.99/scale
    capacity=capacity[active]
    old_rates=old_rates[active]
    step_per_rate=step_per_rate[active]
    B=B[:,active]
    H=H[:,active].multiply(np.sqrt(capacity*step_per_rate))
    tests={t['id']:t for t in original['test_cases']}
    pivots=sorted({n for k,t in tests.items() if not k.startswith('rack_') for n in t['sites']})
    rack=tests['rack_lateral']['sites']
    t_rel=np.array([relative(reference['original'][s['id']],tests[s['id'].rsplit('_',1)[0]],rack,pivots) for s in stages])
    t_work=np.array([sum(np.dot(f,reference['original'][s['id']][n]) for n,f in s['forces'].items())*.001 for s in stages])
    tolerance=np.maximum(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*np.linalg.norm(t_rel,axis=1))
    step,norder=step_matrix(part)
    if norder!=names:
        permutation=np.array([[3*norder.index(n)+j for j in range(3)] for n in names]).ravel()
        step=step[permutation][:,permutation]
    base_step=float(largest(step)[0][-1])
    if base_step>=STEP_LIMIT:
        raise ValueError('Sealed welded frame already exceeds its isolated budget')
    full,nfull=step_matrix(baseline)
    controlled,edited=damping_control(baseline) if args.full_step else (baseline,[])
    controlled_step,cnames=step_matrix(controlled)
    if nfull!=cnames:
        raise ValueError('Damping control moved the full-assembly node ordering')
    full_nodes=node_table(baseline)
    participation=1/np.sqrt([full_nodes[n]['options']['nodeWeight'] for n in nfull])
    global_columns=spring_columns(ordered,positions,nfull).multiply(np.repeat(participation,3)[:,None])
    full_H=global_columns.multiply(np.sqrt(capacity*step_per_rate))
    controlled_peak=float(largest(controlled_step)[0][-1])
    optimize_step,opt_H=(controlled_step,full_H) if args.full_step else (step,H)
    if args.full_step and controlled_peak>=STEP_LIMIT:
        raise ValueError('Damping control does not create the required assembled headroom')
    x,update,_,history=fit(K,B,opt_H,optimize_step,grouping,capacity,train,(t_work,t_rel),tolerance,
                           lower,14 if args.reallocate else 7)
    variants={}
    for tag,matrix in (('sealed',K),('fitted',K+update)):
        variants[tag]={k:score(s,response(matrix,fixtures(s,names),names),reference[k]) for k,s in setups.items()}
    rates=capacity*x[grouping]
    springs=[dict(kind=kind,nodes=nodes,spring=float(rate),damping=float(RAYLEIGH_SECONDS*rate))
             for (kind,nodes),rate,old_rate in zip(ordered,rates,old_rates) if rate>1e-6 and old_rate==0]
    replacements=[dict(nodes=nodes,spring_before=float(old_rate),spring_after=float(old_rate+change))
                  for (_,nodes),old_rate,change in zip(ordered,old_rates,rates)
                  if old_rate>0 and abs(change)>1e-6]
    added=full_H.multiply(x[grouping])@full_H.T
    change=H.multiply(x[grouping])@H.T
    full_modes,full_basis=largest(full,6)
    top_nodes=[dict(node=nfull[i],share=float(p)) for i,p in sorted(enumerate(
                np.sum(full_basis[:,-1].reshape(-1,3)**2,axis=1)),key=lambda row:-row[1])[:8]]
    results=dict(archive_sha256=source,predecessor_sha256=checksum(args.predecessor),
        cad_reference_sha256={k:checksum(folder/'comparison.json') for k,folder in folders.items()},
        candidate_groups_available=len(groups),candidate_groups_fitted=len(selected),history=history,
        cad_rail_stations=rail_nodes,
        budget_scope='full assembly with damping control' if args.full_step else 'welded-frame fixture',
        timestep=dict(limit=STEP_LIMIT,isolated_baseline=base_step,isolated_fitted=float(largest(step+change)[0][-1]),
                      assembled_baseline=float(full_modes[-1]),assembled_top_modes=full_modes[::-1].tolist(),
                      assembled_after_damping=controlled_peak,
                      assembled_fitted=float(largest(controlled_step+added)[0][-1]),dominant_baseline_nodes=top_nodes),
        results=variants,offline_springs=springs,offline_replacements=replacements,damping_control=edited)
    args.output.write_text(json.dumps(results,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
