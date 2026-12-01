"""Build an offline load-path replacement at measured front CAD welds."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import qr
from scipy.sparse.linalg import splu

from distributed_rail_fit import archive_part, damping_control, fixtures, largest, read_cad_scores, spring_columns, step_matrix
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_load_path import edge
from frame_port_compare import cad_frame, frame_prediction
from front_bay_corridor import path_distance, source_spans
from front_bay_modal_routes import reconstruct
from front_bay_paths import allowed_routes, choose_routes
from front_bay_rack_transfer import declared_rack_loads
from front_bay_step_mass import condition
from rail_cross_sections import matrix
from rail_fixture_mass_bound import moments
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def retired_routes(recipe, fit, part, original, target, weld_members, count, assembled=None,
                   work_limit=.005):
    """Retire weak prototype-only rows on the affected front member paths."""
    positions={n:np.asarray(v['position']) for n,v in node_table(part).items()}
    proposal=[(r['kind'],tuple(r['nodes'])) for r in recipe['new_rows']
              if weld_members.intersection(r['cad_members'])
              and max(positions[n][1] for n in r['nodes'])<1.2]
    if not proposal or count==0:
        return set(),0.,0.
    rates={(r['kind'],tuple(r['nodes'])):r['rate'] for r in fit['rates']}
    K,names=matrix(part)
    free,force,_,stages=fixtures(original,names)
    U=splu(K[free][:,free].tocsc()).solve(force[free])
    work=np.array([sum(np.dot(f,target[s['id']][n]) for n,f in s['forces'].items())/1000
                   for s in stages])
    energy=(spring_columns(proposal,positions,names)[free].T@U)**2
    energy*=np.array([rates[k] for k in proposal])[:,None]/work
    group=grouped_pairs(proposal,positions)
    contribution=np.zeros((int(group.max())+1,len(stages)))
    np.add.at(contribution,group,energy)
    modal_cost=np.zeros(len(contribution))
    if assembled is not None:
        full_nodes=node_table(assembled)
        full_xyz={n:np.asarray(v['position']) for n,v in full_nodes.items()}
        full_step,order=step_matrix(assembled)
        _,modes=largest(full_step,24)
        inverse_root=np.repeat([full_nodes[n]['options']['nodeWeight']**-.5 for n in order],3)
        projected=spring_columns(proposal,full_xyz,order).T@(modes*inverse_root[:,None])
        rate=np.array([rates[k] for k in proposal])
        modal_cost=np.bincount(group,weights=DT**2*rate*np.mean(projected**2,axis=1),
                               minlength=len(contribution))
    priority=contribution.max(axis=1)
    if assembled is not None:
        priority/=np.maximum(modal_cost,1.e-9)
    selected=set()
    released=0.
    total=np.zeros(len(stages))
    for g in np.argsort(priority,kind='stable'):
        rows=np.flatnonzero(group==g)
        if len(selected)+len(rows)>count or (total+contribution[g]).max()>work_limit:
            continue
        total+=contribution[g]
        selected.update(rows)
        released+=modal_cost[g]
    return {proposal[i] for i in selected},float(total.max()),float(released)


def replacement_routes(part, frame, points, locations, masses, original, target, per_case):
    spans=source_spans(frame,full_depth=True)
    candidates={n:p for n,p in locations.items() if
                min(np.linalg.norm(p-center) for center in points.values())<.75}
    all_routes,match=allowed_routes(part,frame,spans,candidates,include_angular=True)
    routes={k:members for k,members in all_routes.items() if set(k[1]).intersection(points)}
    names,distances=path_distance(candidates,match,frame,spans)
    for name,p in points.items():
        if name not in match:
            raise ValueError(f'No measured span maps to weld station {name}')
        index=names.index(name)
        for other,length in zip(names,distances[index]):
            d=np.linalg.norm(candidates[other]-p)
            # Permit a measured return through more than two short FE elements.
            # This lets a low weld reach the upper part of a welded diagonal.
            if .10<=d<=.75 and length<=max(1.35*d,d+.40):
                routes.setdefault(('axial',edge((name,other))),
                                  sorted({spans[match[n]]['member'] for n in (name,other)}))
    cad=frame_prediction(frame,original|{'rest':candidates|original['rest']},True)
    stages=[s for s in original['levels'] if s['id'].endswith('+1')]
    work=np.array([sum(np.dot(f,target[s['id']][n]) for n,f in s['forces'].items())/1000 for s in stages])
    ranked=choose_routes(routes,candidates,masses,stages,cad,work,per_case,per_case)
    keep={(r['kind'],tuple(r['nodes'])):r for r in ranked}

    # Each new point must carry independent translations at the small seed rates.
    # Add a well-conditioned axial tripod if the CAD work ranking selected coplanar rows.
    names=list(candidates)
    keys=sorted(routes)
    columns=spring_columns(keys,candidates,names)
    weights=np.repeat([masses[n]**-.5 for n in names],3)
    costs=np.asarray(columns.multiply(weights[:,None]).power(2).sum(axis=0)).ravel()
    groups=grouped_pairs(keys,candidates)
    attached={}
    for name in points:
        offset=3*names.index(name)
        axial=np.array([i for i,k in enumerate(keys) if k[0]=='axial' and name in k[1]],dtype=int)
        local=columns[offset:offset+3,axial].toarray()
        if np.linalg.matrix_rank(local,tol=.05)!=3:
            raise ValueError(f'CAD routes do not span translations at {name} using {len(axial)} axial paths')
        _,_,pivots=qr(local,pivoting=True,mode='economic')
        keep_groups=np.unique(groups[axial[pivots[:3]]])
        for i in np.flatnonzero(np.isin(groups,keep_groups)):
            kind,ends=keys[i]
            if keys[i] not in keep:
                keep[keys[i]]=dict(kind=kind,nodes=ends,reference_rate=float(STEP_LIMIT/(DT**2*costs[i])),
                                   cad_members=routes[keys[i]],translation_support=True)
        attached[name]=dict(axial_candidates=len(axial),
                            selected_tripod=[keys[i][1] for i in axial[pivots[:3]]])
    return list(keep.values()),len(routes),attached


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('original','archive','audit','calibration','weld_audit','recipe','fit','output_recipe','output_seed'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--weld-points',nargs='+',type=int,required=True)
    parser.add_argument('--station-mass-kg',type=float,default=.60)
    parser.add_argument('--seed-step-target',type=float,default=3.18)
    parser.add_argument('--groups-per-case',type=int,default=3)
    parser.add_argument('--retire',type=int,default=64)
    parser.add_argument('--rack-manifest',type=Path,
                        help='Include the original support response to the declared fore-aft rack wrench')
    parser.add_argument('--spectral-retirement',action='store_true',
                        help='Prioritize earlier rows with high assembled step cost per unit of original work')
    args=parser.parse_args()
    if (not .05<=args.station_mass_kg or args.retire<0 or args.groups_per_case<1
            or not 0.<args.seed_step_target<=STEP_LIMIT):
        parser.error('Require positive CAD station mass and at least one route group per case')
    if len(set(args.weld_points))!=len(args.weld_points):
        parser.error('Weld point IDs must be distinct')
    load=lambda p:json.loads(p.read_bytes())
    setup_file=args.original/'reference.json'
    setup,review,recipe,fit=map(load,(setup_file,args.weld_audit,args.recipe,args.fit))
    source=checksum(args.archive)
    if (len({source,setup['archive_sha256'],review['archive_sha256'],recipe['archive_sha256'],
             fit['archive_sha256']})!=1 or checksum(args.recipe)!=fit['prototype_sha256']
            or checksum(args.audit)!=recipe['audit_sha256']
            or checksum(setup_file)!=review['original_fixture_sha256']
            or recipe['points'] or recipe['added_mass_kg']):
        raise ValueError('Weld replacement inputs do not identify the same existing point graph')
    audit={r['cad_node']:r for r in review['junctions']}
    frame=cad_frame(args.audit,args.calibration,setup['welded_components'])
    points={f'mochi_pickup_test__weld_station_{i}':np.asarray(audit[i]['position_m']) for i in args.weld_points}
    if any(np.linalg.norm(p-frame['positions'][i])>1.e-9 for i,p in zip(args.weld_points,points.values())):
        raise ValueError('A new point differs from the measured CAD weld position')
    members=set().union(*(audit[i]['welded_members'] for i in args.weld_points))
    sealed=archive_part(args.archive,'mochi_pickup_test')
    native,damping=damping_control(sealed)
    if damping!=fit['damping_control'] or fit.get('frame_damping_changes'):
        raise ValueError('Unexpected changes to the verified damping settings')
    stock=load(args.original/'fixture.jbeam')['cad_welded_mochi']
    original=setup|{'levels':[s for s in setup['levels'] if s['id'].endswith('+1')]}
    target=read_cad_scores(args.original,setup,args.audit,args.calibration)
    part,_=reconstruct(stock,recipe,fit)
    existing=node_table(part)
    mass={n:v['options']['nodeWeight'] for n,v in existing.items()}
    added_mass={n:args.station_mass_kg for n in points}
    all_positions={n:np.asarray(v['position']) for n,v in existing.items()}|points
    if any(min(np.linalg.norm(p-q) for n,q in all_positions.items() if n!=name)<.02 for name,p in points.items()):
        raise ValueError('A weld station would create a cluster within 20 mm of existing points')
    locations={n:p for n,p in all_positions.items()
               if n in points or '__sh' in n or ('__mount_' in n and 'fastener' not in n)}
    initial_assembly=reconstruct(native,recipe,fit)[0] if args.spectral_retirement else None
    removed,removed_work,released=retired_routes(recipe,fit,part,original,target,members,args.retire,initial_assembly)
    if args.rack_manifest:
        if checksum(args.rack_manifest)!=setup['manifest_sha256']:
            raise ValueError('The rack manifest differs from the original fixture')
        _,rack_fixture,rack_loads,_=declared_rack_loads(sealed,load(args.rack_manifest),original,list(existing))
        fore_aft=dict(rack_loads[1],id='rack_fore_aft_declared_+1')
        original=dict(rack_fixture,levels=original['levels']+[fore_aft])
        target=target|frame_prediction(frame,dict(original,levels=[fore_aft]),True)
    routes,count,tripods=replacement_routes(part,frame,points,locations,mass|added_mass,
                                            original,target,args.groups_per_case)
    keep=lambda row:(row['kind'],tuple(row['nodes'])) not in removed
    amended=dict(recipe,points={n:p.tolist() for n,p in points.items()},added_mass_kg=added_mass,
                 new_rows=[r for r in recipe['new_rows'] if keep(r)]+routes)
    seed=dict(fit,rates=[r for r in fit['rates'] if keep(r)]
              +[dict(kind=r['kind'],nodes=r['nodes'],rate=.001*r['reference_rate']) for r in routes])
    seed.pop('results',None)
    full,_=reconstruct(native,amended,seed)
    sealed_nodes=node_table(sealed)
    names=list(existing)
    xyz=np.array([existing[n]['position'] for n in names])
    start=np.array([mass[n] for n in names])
    old=np.array([sealed_nodes[n]['options']['nodeWeight'] for n in names])
    floor=np.minimum(old,[.30 if sealed_nodes[n]['options'].get('collision') else .05 for n in names])
    extra=moments(np.array(list(points.values())))@np.array(list(added_mass.values()))
    funding=condition(full,names,xyz,start,floor,args.seed_step_target,4.,moments(xyz)@start-extra)
    print('Weld routes',count,'selected',len(routes),'retired',len(removed),'mass funding',funding['status'],flush=True)
    if funding['status']!='feasible':
        raise ValueError(f'Timestep funding failed for the new CAD weld nodes ({funding["status"]})')
    adjustment=funding.pop('adjustment_kg')
    after=start+np.array([adjustment.get(n,0.) for n in names])
    error=float(np.max(abs(moments(xyz)@(after-old)+extra)))
    if error>1.e-7 or np.any(after<floor-1.e-9):
        raise ValueError('Weld station funding violates the sealed chassis mass policy')
    amended.update(mass_changes_kg={n:float(m) for n,m in zip(names,after-old) if abs(m)>1.e-9},
                   weld_replacement=dict(weld_audit_sha256=checksum(args.weld_audit),
                                         original_fixture_sha256=checksum(setup_file),
                                         preceding_recipe_sha256=checksum(args.recipe),
                                         preceding_fit_sha256=checksum(args.fit),cad_weld_points=args.weld_points,
                                         route_library_size=count,selected_routes=len(routes),axial_tripods=tripods,
                                         declared_rack_manifest_sha256=setup['manifest_sha256'] if args.rack_manifest else None,
                                         retired_rows=sorted(removed),retired_work_fraction=removed_work,
                                         uses_spectral_retirement=args.spectral_retirement,
                                         retired_mean_top_mode_step_share=released,
                                         seed_step_target=args.seed_step_target,
                                         funding=funding,sealed_mass_moment_error=error))
    rebuilt,_=reconstruct(native,amended,seed)
    step=step_matrix(rebuilt)[0]
    peak=max(float(largest(step,k)[0][-1]) for k in (1,6))
    if peak>STEP_LIMIT:
        raise ValueError(f'Rebuilt weld station seed exceeds the timestep limit ({peak:.8f})')
    args.output_recipe.write_text(json.dumps(amended,indent=2,allow_nan=False),encoding='utf-8')
    seed.update(prototype_sha256=checksum(args.output_recipe),assembled_step=peak)
    if checksum(args.archive)!=source:
        raise ValueError('The sealed assembly changed during the weld-route experiment')
    args.output_seed.write_text(json.dumps(seed,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
