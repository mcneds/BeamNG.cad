"""Add full-depth routes informed by the support-independent CAD transfer error."""
import argparse
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import archive_part, damping_control, largest, spring_columns, step_matrix
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_port_compare import cad_frame
from front_bay_corridor import make_routes
from front_bay_modal_routes import reconstruct
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','archive','audit','calibration','recipe','fit','transfer_basis','output','seed_output'):
        cli.add_argument(field,type=Path)
    cli.add_argument('--groups-per-region',type=int,default=24)
    cli.add_argument('--aft-return',action='store_true',help='Connect measured paths across the front-to-aft boundary')
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    spec=load(a.original/'reference.json')
    recipe,fit=load(a.recipe),load(a.fit)
    source=checksum(a.archive)
    if (not spec['archive_sha256']==recipe['archive_sha256']==fit['archive_sha256']==source
            or checksum(a.recipe)!=fit['prototype_sha256'] or checksum(a.audit)!=recipe['audit_sha256']):
        raise ValueError('Full-depth route inputs differ from the frozen assembly')
    raw=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    part,_=reconstruct(raw,recipe,fit)
    points={n:np.asarray(v['position']) for n,v in node_table(part).items()
            if '__sh' in n or '__mount_' in n}
    frame=cad_frame(a.audit,a.calibration,spec['welded_components'])
    routes,matched,spans=make_routes(frame,part,points,full_depth=True,aft_return=a.aft_return)
    keys=sorted(routes)
    with np.load(a.transfer_basis,allow_pickle=False) as data:
        if (data['archive_sha256'].item()!=source or data['recipe_sha256'].item()!=checksum(a.recipe)
                or data['seed_sha256'].item()!=checksum(a.fit)
                or data['original_setup_sha256'].item()!=checksum(a.original/'reference.json')):
            raise ValueError('Transfer sensitivity differs from the original fixture and spring seed')
        roster=data['assembled_names'].tolist()
        G=spring_columns(keys,points,roster)
        A=spring_columns(keys,points,data['native_names'].tolist())
        step=np.sum((G.T@data['step_basis'])**2,axis=1)
        gain=((A.T@data['transfer_basis'])**2)@data['direction']
    full,_=damping_control(archive_part(a.archive,'mochi_pickup_test'))
    nodes=node_table(full)
    mass=np.array([nodes[n]['options']['nodeWeight']+recipe['mass_changes_kg'].get(n,0.) for n in roster])
    H=G.multiply(np.repeat(1/np.sqrt(mass),3)[:,None])
    reference=STEP_LIMIT/(DT**2*np.asarray(H.power(2).sum(axis=0)).ravel())
    group=grouped_pairs(keys,points)
    benefit=np.bincount(group,weights=reference*gain)
    cost=np.bincount(group,weights=reference*step)
    rank=benefit/(1+20.*cost)
    y=[np.mean([points[n][1] for n in ids]) for _,ids in keys]
    bins=np.digitize(y,[1.20,1.43,1.65,1.85] if a.aft_return else [.36,.60,.85,1.20])
    chosen=set()
    for index in np.unique(bins):
        for kind in ('axial','angular'):
            eligible=np.unique(np.asarray(
                [g for route,g,region in zip(keys,group,bins) if region==index and route[0]==kind],
                dtype=int,
            ))
            order=eligible[np.argsort(-rank[eligible],kind='stable')[:a.groups_per_region]]
            chosen.update(g for g in order if rank[g]>1.e-9)
    additions=[dict(kind=k,nodes=ids,reference_rate=float(reference[i]),cad_members=routes[k,ids],
                    transfer_improvement=float(reference[i]*gain[i]),step_cost=float(reference[i]*step[i]))
               for i,(k,ids) in enumerate(keys) if group[i] in chosen]
    updated=dict(recipe,new_rows=recipe['new_rows']+additions,
                 full_depth_routes=dict(source_fit_sha256=checksum(a.fit),source_basis_sha256=checksum(a.transfer_basis),
                                        available_groups=len(rank),added_rows=len(additions),
                                        matched_points=matched,source_spans=spans,selected=len(chosen),
                                        includes_aft_return=a.aft_return))
    a.output.write_text(json.dumps(updated,indent=2,allow_nan=False),encoding='utf-8')
    active=[dict(kind=row['kind'],nodes=row['nodes'],rate=row['reference_rate']*1.e-8) for row in additions]
    expanded=dict(fit,prototype_sha256=checksum(a.output),rates=fit['rates']+active)
    model,_=reconstruct(full,updated,expanded)
    peak=float(largest(step_matrix(model)[0])[0][-1])
    if peak>STEP_LIMIT:
        raise ValueError('Positive initial routes exceed the assembled step budget')
    expanded.update(assembled_step=peak,source_fit_sha256=checksum(a.fit))
    expanded.pop('results',None)
    a.seed_output.write_text(json.dumps(expanded,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
