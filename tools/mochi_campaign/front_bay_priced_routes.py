"""Choose new routes by their cost in the original-fixture work and timestep dual."""
import argparse
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import archive_part, spring_columns
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_port_compare import cad_frame
from front_bay_modal_routes import reconstruct
from front_bay_paths import allowed_routes
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def route_cost(keys, positions, data):
    assembled=list(data['assembled_names'])
    chassis=list(data['fixture_names'])
    ga=spring_columns(keys,positions,assembled)
    gf=spring_columns(keys,positions,chassis)
    penalty=np.asarray(ga.power(2).T@data['principal']).ravel()+np.sum((ga.T@data['spectral_fields'])**2,axis=1)
    benefit=np.sum((gf.T@data['work_fields'])**2,axis=1)
    return penalty-benefit, penalty, benefit, ga, assembled


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','archive','audit','calibration','recipe','fit','dual','output'):
        cli.add_argument(field,type=Path)
    cli.add_argument('--groups',type=int,default=96)
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    spec=load(a.original/'reference.json')
    recipe,fit=load(a.recipe),load(a.fit)
    source=checksum(a.archive)
    if (not spec['archive_sha256']==recipe['archive_sha256']==fit['archive_sha256']==source
            or checksum(a.recipe)!=fit['prototype_sha256'] or checksum(a.audit)!=recipe['audit_sha256']):
        raise ValueError('Priced route inputs differ from the frozen assembly')
    fixture=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    part,previous=reconstruct(fixture,recipe,fit)
    frame=cad_frame(a.audit,a.calibration,spec['welded_components'])
    members=set(recipe['selected_cad_members'])
    spans=[e for e in frame['elements'] if e['member'] in members]
    positions={n:np.asarray(v['position']) for n,v in node_table(part).items()
               if '__sh' in n or '__mount_' in n}
    candidates,_=allowed_routes(part,frame,spans,positions,True)
    keys=sorted(set(candidates)-previous.keys())
    novel={n:positions[n] for _,ids in keys for n in ids}
    full=node_table(archive_part(a.archive,'mochi_pickup_test'))
    with np.load(a.dual,allow_pickle=False) as data:
        if (data['archive_sha256'].item()!=source or data['audit_sha256'].item()!=checksum(a.audit)
                or data['prototype_sha256'].item()!=checksum(a.recipe)
                or data['seed_sha256'].item()!=checksum(a.fit)
                or data['original_setup_sha256'].item()!=checksum(a.original/'reference.json')):
            raise ValueError('Dual prices differ from the original fixture and seed')
        cost,penalty,benefit,ga,roster=route_cost(keys,novel,data)
    m=np.array([full[n]['options']['nodeWeight']+recipe['mass_changes_kg'].get(n,0.) for n in roster])
    G=ga.multiply(np.repeat(1/np.sqrt(m),3)[:,None])
    rate=STEP_LIMIT/(DT**2*np.asarray(G.power(2).sum(axis=0)).ravel())
    group=grouped_pairs(keys,novel)
    prices=np.bincount(group,weights=rate*cost)
    selected=[g for g in np.argsort(prices,kind='stable')[:a.groups] if prices[g]<-1.e-9]
    use=set(selected)
    selected_rows=[dict(kind=kind,nodes=ids,reference_rate=float(rate[i]),cad_members=candidates[kind,ids],
                        dimensionless_route_price=float(rate[i]*cost[i]),step_unit_cost=float(rate[i]*penalty[i]),
                        work_unit_benefit=float(rate[i]*benefit[i]))
                   for i,(kind,ids) in enumerate(keys) if group[i] in use]
    result=dict(recipe,new_rows=recipe['new_rows']+selected_rows,
                route_prices=dict(dual_sha256=checksum(a.dual),seed_sha256=checksum(a.fit),
                                  assessed_groups=len(prices),negative_groups=int(np.sum(prices<-1.e-9)),
                                  best_group_price=float(np.min(prices)),selected_groups=len(selected),
                                  selected_rows=len(selected_rows)))
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
