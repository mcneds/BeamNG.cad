"""Extend the sparse native graph along CAD modes it currently underrepresents."""
import argparse
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import spring_columns
from fit_cross_section_vehicle import axial_rates, grouped_pairs, write_axial_rate
from frame_harness.build import node_table
from frame_port_compare import cad_frame
from front_bay_paths import allowed_routes
from rail_cross_sections import assemble, matrix
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def reconstruct(fixture, recipe, fit):
    seed={(r['kind'],tuple(r['nodes'])):r['reference_rate'] for r in recipe['new_rows']}
    points={n:np.array(v) for n,v in recipe['points'].items()}
    part=assemble(fixture,points,recipe['added_mass_kg'],recipe['mass_changes_kg'],seed,1.)
    member=fit.get('member_rate_diagnostic',False)
    axial=axial_rates(part,set(node_table(part)),member)
    angular={tuple(row[:4]):row[-1] for row in part['torsionbars'][1:] if isinstance(row,list)}
    for row in fit['rates']:
        nodes=tuple(row['nodes'])
        if row['kind']=='axial':
            write_axial_rate(axial['axial',nodes],row['rate'],member)
        else:
            angular[nodes]['spring']=row['rate']
    return part,seed


def rank_groups(keys, source, points, weights, shapes, missing, count):
    names=list(points)
    G=spring_columns(keys,points,names)
    weighted=G.multiply(np.repeat(1/np.sqrt(weights),3)[:,None])
    rates=STEP_LIMIT/(DT**2*np.asarray(weighted.power(2).sum(axis=0)).ravel())
    group=grouped_pairs(keys,points)
    strains=G.T@shapes
    i,j=np.triu_indices(missing.shape[0])
    weight=np.where(i==j,1.,np.sqrt(2.))
    target=missing[i,j]*weight
    block=np.zeros((int(group.max())+1,len(i)))
    for k,g in enumerate(group):
        block[g]+=rates[k]*strains[k,i]*strains[k,j]*weight
    norm=np.linalg.norm(block,axis=1)
    eligible=norm>1.e-12
    normalized=np.divide(block,norm[:,None],out=np.zeros_like(block),where=eligible[:,None])
    start=float(np.linalg.norm(target))
    selected={}
    for _ in range(count):
        projection=normalized@target
        projection[~eligible]=-np.inf
        g=int(np.argmax(projection))
        if projection[g]<=1.e-10:
            break
        magnitude=min(float(projection[g]),norm[g])
        eligible[g]=False
        selected[g]=magnitude/norm[g]
        target-=magnitude*normalized[g]
    new=[dict(kind=k,nodes=ids,reference_rate=float(rates[i]),cad_members=source[k,ids],
              selection_scale=selected[group[i]]) for i,(k,ids) in enumerate(keys) if group[i] in selected]
    stats=dict(candidate_groups=len(norm),selected_groups=len(selected),
               starting_modal_residual=start,projected_modal_residual=float(np.linalg.norm(target)))
    return new,stats


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','archive','audit','calibration','recipe','fit','modal_basis','output'):
        cli.add_argument(field,type=Path)
    cli.add_argument('--groups',type=int,default=90)
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    setup=load(a.original/'reference.json')
    recipe,fit=load(a.recipe),load(a.fit)
    source=checksum(a.archive)
    if (not source==setup['archive_sha256']==recipe['archive_sha256']==fit['archive_sha256']
            or checksum(a.recipe)!=fit['prototype_sha256'] or checksum(a.audit)!=recipe['audit_sha256']):
        raise ValueError('Route selection inputs do not match the frozen vehicle')
    frame=cad_frame(a.audit,a.calibration,setup['welded_components'])
    members=set(recipe['selected_cad_members'])
    spans=[e for e in frame['elements'] if e['member'] in members]
    fixture=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    part,previous=reconstruct(fixture,recipe,fit)
    nodes=node_table(part)
    points={n:np.array(v['position']) for n,v in nodes.items()}
    geometric={n:p for n,p in points.items() if '__sh' in n or '__mount_' in n}
    proposals,_=allowed_routes(part,frame,spans,geometric,True)
    keys=sorted(set(proposals)-previous.keys())
    K,names=matrix(part)
    weights=[nodes[n]['options']['nodeWeight'] for n in names]
    with np.load(a.modal_basis,allow_pickle=False) as data:
        if (data['archive_sha256'].item()!=source or data['audit_sha256'].item()!=checksum(a.audit)
                or data['mass_prior_sha256'].item()!=recipe['mass_plan_sha256']
                or data['original_setup_sha256'].item()!=checksum(a.original/'reference.json')):
            raise ValueError('Route selection uses a different modal target')
        origin={n:i for i,n in enumerate(data['names'])}
        field=data['displacements'][[3*origin[n]+i for n in names for i in range(3)]]
    missing=np.eye(field.shape[1])-field.T@(K@field)
    selected,stats=rank_groups(keys,proposals,{n:points[n] for n in names},np.array(weights),field,missing,a.groups)
    recipe['new_rows']+=selected
    recipe['modal_route_selection']=stats|dict(seed_recipe_sha256=checksum(a.recipe),
                                              seed_fit_sha256=checksum(a.fit),basis_sha256=checksum(a.modal_basis))
    a.output.write_text(json.dumps(recipe,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
