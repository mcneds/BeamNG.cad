"""Fit native axial and angular laws on the original frame fixture."""
import argparse
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import (
    archive_part, damping_control, fit, fixtures, largest, read_cad_scores,
    response, spring_columns, step_matrix,
)
from frame_harness.build import node_table
from frame_port_compare import relative
from rail_cross_sections import assemble, matrix
from rail_span_screen import DT, PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, STEP_LIMIT, score
from run import checksum


def axial_rates(part, chassis, include_member_rates=False):
    rates={}
    for row in part['beams'][1:]:
        if not isinstance(row,list) or not set(row[:2])<=chassis:
            continue
        p=row[-1]
        has_member=any(k.startswith('member') for k in p)
        known_member=(include_member_rates and 'memberK0' in p
                      and p['memberK0']==p['beamSpring']
                      and all(p[k]>=0 for k in ('memberK0','memberKA','memberKB') if k in p))
        if ((has_member and not known_member) or p.get('breakGroup')
                or p.get('beamType','|NORMAL')!='|NORMAL' or p.get('beamPrecompression',1)!=1):
            continue
        if p['beamSpring']>0:
            rates['axial',tuple(sorted(row[:2]))]=p
    return rates


def write_axial_rate(options, value, adjust_member):
    if adjust_member and 'memberK0' in options:
        # Maintain the exact intact-to-cut stiffness ratios used by the
        # member controller. The fracture record still needs native validation.
        factor=value/options['memberK0']
        for key in ('memberKA','memberKB'):
            if key in options:
                options[key]*=factor
        options['memberK0']=value
    options['beamSpring']=value


def scale_frame_damping(part, chassis, scale):
    changes=[]
    if scale==1.:
        return changes
    for section,width,key in (('beams',2,'beamDamp'),('torsionbars',4,'damp')):
        for index,row in enumerate(part[section][1:],1):
            if not isinstance(row,list) or not set(row[:width])<=chassis:
                continue
            options=row[-1]
            if options.get('beamType','|NORMAL')!='|NORMAL' or options.get('dampCutoffHz',0):
                continue
            if options.get(key,0)>0.:
                before=options[key]
                options[key]=before*scale
                changes.append(dict(section=section,index=index,key=key,before=before,after=options[key]))
    return changes


def grouped_pairs(keys, points):
    """Match true reflections. Leave distinct CAD attachment geometry independent."""
    from scipy.spatial import cKDTree
    names=list(points)
    xyz=np.array(list(points.values()))
    d,j=cKDTree(xyz).query(xyz*[-1,1,1])
    reflected={n:names[k] for i,(n,k) in enumerate(zip(names,j)) if d[i]<.015 and j[k]==i}

    def canonical(kind, ids):
        if kind=='axial':
            return kind,tuple(sorted(ids))
        a,b,c,d=ids
        return kind,min((a,b,c,d),(d,c,b,a),(a,c,b,d),(d,b,c,a))

    groups={}
    index=[]
    for kind,ids in keys:
        key=canonical(kind,ids)
        if all(n in reflected for n in ids):
            key=min(key,canonical(kind,tuple(reflected[n] for n in ids)))
        index.append(groups.setdefault(key,len(groups)))
    return np.array(index)


def stabilize(part, old, reference_rates, law_start):
    original={key:value['beamSpring'] for key,value in old.items()}
    unchanged,_=step_matrix(part)
    for value in old.values():
        value['beamSpring']=0.
    fixed,_=step_matrix(part)
    available=unchanged-fixed
    fixed_step=float(largest(fixed)[0][-1])
    if fixed_step>=STEP_LIMIT-.003:
        raise ValueError(f'Protected assembly rows and damping consume the step budget ({fixed_step:.6f})')
    lo,hi=0.,1.
    for _ in range(25):
        t=(lo+hi)/2
        if largest(fixed+t*available)[0][-1]<=STEP_LIMIT-.025:
            lo=t
        else:
            hi=t
    for k,value in old.items():
        value['beamSpring']=original[k]*lo
    start=original|{k:r*law_start for k,r in reference_rates.items()}
    return original,start,lo,fixed_step


def modal_penalty(path, strength, names, K, B, capacities, groups, source, audit, plan, setup):
    with np.load(path,allow_pickle=False) as data:
        if (data['archive_sha256'].item()!=source or data['audit_sha256'].item()!=audit
                or data['mass_prior_sha256'].item()!=plan or data['original_setup_sha256'].item()!=setup):
            raise ValueError('Modal target provenance differs from the current prototype')
        order={name:i for i,name in enumerate(data['names'])}
        indices=[3*order[n]+i for n in names for i in range(3)]
        shapes=data['displacements'][indices]
    n=shapes.shape[1]
    a,b=np.triu_indices(n)
    weight=np.sqrt(strength/n)*np.where(a==b,1.,np.sqrt(2.))
    q=B.T@shapes
    design=np.zeros((len(a),int(groups.max())+1))
    for i,g in enumerate(groups):
        design[:,g]+=capacities[i]*q[i,a]*q[i,b]*weight
    offset=(shapes.T@(K@shapes)-np.eye(n))[a,b]*weight
    return design,offset


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','alternate','archive','audit','calibration','prototype','output'):
        cli.add_argument(field,type=Path)
    cli.add_argument('--cycles',type=int,default=14)
    cli.add_argument('--field-strength',type=float,default=0.)
    cli.add_argument('--modal-target',type=Path)
    cli.add_argument('--modal-strength',type=float,default=25.)
    cli.add_argument('--projected-steps',type=int,default=0)
    cli.add_argument('--member-rate-diagnostic',action='store_true',
                     help='Also fit intact axial member rates, preserving cut ratios and failure groups')
    cli.add_argument('--frame-damping-scale',type=float,default=1.,
                     help='Offline sensitivity of the frame-owned passively damped rows')
    args=cli.parse_args()
    if not 0.<=args.frame_damping_scale<=1.:
        cli.error('Frame damping scale must be between zero and one')
    source=checksum(args.archive)
    prototype=json.loads(args.prototype.read_bytes())
    if prototype['archive_sha256']!=source or prototype['audit_sha256']!=checksum(args.audit):
        raise ValueError('Prototype inputs differ from the requested verification sources')
    fixture=json.loads((args.original/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    setup=json.loads((args.original/'reference.json').read_bytes())
    if setup['archive_sha256']!=source:
        raise ValueError('Original fixture does not use the sealed archive')
    positions={n:np.array(v) for n,v in prototype['points'].items()}
    rates={(r['kind'],tuple(r['nodes'])):r['reference_rate'] for r in prototype['new_rows']}
    m,delta=prototype['added_mass_kg'],prototype['mass_changes_kg']
    sealed=archive_part(args.archive,'mochi_pickup_test')
    sealed_nodes=node_table(sealed)
    controlled,damping=damping_control(sealed)
    law_start=1.e-7
    full=assemble(controlled,positions,m,delta,rates,law_start)
    chassis=set(node_table(fixture))|positions.keys()
    frame_damping=scale_frame_damping(full,chassis,args.frame_damping_scale)
    floor_crossings=[]
    for n,change in delta.items():
        options=sealed_nodes[n]['options']
        before=options['nodeWeight']
        floor=min(before,.30 if options.get('collision') else .05)
        if before+change<floor-1.e-9:
            floor_crossings.append(dict(node=n,collision=bool(options.get('collision')),floor_kg=floor,
                                        sealed_kg=before,fitted_kg=before+change))
    protected={('axial',tuple(ids)) for ids in prototype.get('protected_rack_links',())}
    old={key:p for key,p in axial_rates(full,chassis,args.member_rate_diagnostic).items()
         if key not in rates and key not in protected}
    before,start,multiplier,fixed_step=stabilize(full,old,rates,law_start)
    part=assemble(fixture,positions,m,delta,rates,law_start)
    old_fixture={k:p for k,p in axial_rates(part,chassis,args.member_rate_diagnostic).items()
                 if k not in rates and k not in protected}
    if not old_fixture.keys()==old.keys():
        raise ValueError('Protected numerical frame spring sets differ')
    for k,p in old_fixture.items():
        p['beamSpring']=old[k]['beamSpring']
    K,names=matrix(part)
    keys=list(start)
    all_nodes=node_table(full)
    points={n:np.array(all_nodes[n]['position']) for n in all_nodes}
    B=spring_columns(keys,points,names)
    step,global_names=step_matrix(full)
    if largest(step)[0][-1]>STEP_LIMIT:
        raise ValueError('Prepared cross-section fit does not start inside the timestep limit')
    participation=np.repeat(1/np.sqrt([all_nodes[n]['options']['nodeWeight'] for n in global_names]),3)
    H=spring_columns(keys,points,global_names).multiply(participation[:,None])
    caps=1/(DT**2*np.asarray(H.power(2).sum(axis=0)).ravel())
    group=grouped_pairs(keys,points)
    lower=np.zeros(max(group)+1)
    initial=np.array([before[k]*multiplier if k in before else start[k] for k in keys])
    for g in range(len(lower)):
        indices=np.flatnonzero(group==g)
        coeff=min(caps[indices]/initial[indices])
        caps[indices]=initial[indices]*coeff
        lower[g]=-.98/coeff
    train_spec=setup|{'levels':[v for v in setup['levels'] if v['id'].endswith('+1')]}
    train=fixtures(train_spec,names)
    reference=read_cad_scores(args.original,setup,args.audit,args.calibration)
    tests={t['id']:t for t in setup['test_cases']}
    rack=tests['rack_lateral']['sites']
    pivots=sorted({n for k,t in tests.items() if not k.startswith('rack_') for n in t['sites']})
    targets=np.array([relative(reference[v['id']],tests[v['id'].rsplit('_',1)[0]],rack,pivots) for v in train[-1]])
    works=np.array([sum(np.dot(f,reference[v['id']][n]) for n,f in v['forces'].items())/1000 for v in train[-1]])
    tolerance=np.maximum(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*np.linalg.norm(targets,axis=1))
    H=H.multiply(DT*np.sqrt(caps))
    field=None
    if args.field_strength>0:
        spec=prototype['training_field']
        points_to_fit=sorted(spec['point_weight'])
        lookup={dof:i for i,dof in enumerate(train[0])}
        indices=[lookup[3*names.index(n)+j] for n in points_to_fit for j in range(3)]
        values=np.array([[spec['cases'][stage['id']][n] for n in points_to_fit] for stage in train[-1]])
        scale=np.maximum(.025,np.percentile(np.linalg.norm(values,axis=2),90,axis=1))
        weights=np.array([spec['point_weight'][n] for n in points_to_fit])
        response_weights=np.repeat(np.sqrt(args.field_strength*weights/weights.sum()),3)[:,None]/scale[None,:]
        field=(indices,values.reshape(len(values),-1).T,response_weights)
    modal=None
    if args.modal_target:
        modal=modal_penalty(args.modal_target,args.modal_strength,names,K,B,caps,group,source,
                            checksum(args.audit),prototype['mass_plan_sha256'],checksum(args.original/'reference.json'))
    fitted,_,_,history=fit(K,B,H,step,group,caps,train,(works,targets),tolerance,lower,args.cycles,field,modal,
                           projected_steps=args.projected_steps)
    final=initial+caps*fitted[group]
    positive={key:float(k) for key,k in zip(keys,final)}
    if any(k<=0 for k in positive.values()):
        raise ValueError('Fitted native spring rates must be positive')
    for model in (full,part):
        axial=axial_rates(model,chassis)
        axial.update(old if model is full else old_fixture)
        angular={('angular',tuple(r[:4])):r[-1] for r in model['torsionbars'][1:] if isinstance(r,list)}
        for (kind,ids),k in positive.items():
            if kind=='axial':
                write_axial_rate(axial[kind,ids],k,args.member_rate_diagnostic)
            else:
                angular[kind,ids]['spring']=k
    exact_step=float(largest(step_matrix(full)[0])[0][-1])
    witness=dict(archive_sha256=source,prototype_sha256=checksum(args.prototype),
                 damping_control=damping,step_limit=STEP_LIMIT,assembled_step=exact_step,
                 fixed_step=fixed_step,seed_original_rate_scale=multiplier,history=history,field_strength=args.field_strength,
                 member_rate_diagnostic=args.member_rate_diagnostic,
                 frame_damping_scale=args.frame_damping_scale,frame_damping_changes=frame_damping,
                 mass_floor_crossings=floor_crossings,
                 rates=[dict(kind=kind,nodes=ids,rate=k) for (kind,ids),k in positive.items()])
    if modal is not None:
        matrix_p,offset=modal
        final=offset+matrix_p@fitted
        witness.update(modal_target_sha256=checksum(args.modal_target),modal_strength=args.modal_strength,
                       initial_modal_loss=float(.5*offset@offset),final_modal_loss=float(.5*final@final))
    # The fitted laws are complete before opening the moved-support fixture.
    args.output.write_text(json.dumps(witness,indent=2,allow_nan=False),encoding='utf-8')
    K,names=matrix(part)
    results={}
    for label,folder in (('original',args.original),('alternate',args.alternate)):
        spec=json.loads((folder/'reference.json').read_bytes())
        if spec['archive_sha256']!=source:
            raise ValueError('Scored fixture does not use the sealed archive')
        expected=read_cad_scores(folder,spec,args.audit,args.calibration)
        results[label]=score(spec,response(K,fixtures(spec,names),names),expected)
    witness['results']=results
    witness['archive_unchanged']=checksum(args.archive)==source
    args.output.write_text(json.dumps(witness,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
