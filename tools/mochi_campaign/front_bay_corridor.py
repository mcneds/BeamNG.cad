"""Build long, source-routed spring alternatives for the lower front rail corridor."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import shortest_path

from distributed_rail_fit import angular_key, archive_part
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_load_path import edge, table
from frame_port_compare import cad_frame
from front_bay_modal_routes import reconstruct
from front_bay_paths import closest_span
from front_bay_priced_routes import route_cost
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def source_spans(frame, full_depth=False, aft_return=False):
    result=[]
    for element in frame['elements']:
        p=frame['positions'][[element['a'],element['b']]]
        if -.06<=p[:,1].min() and (aft_return or p[:,1].max()<=1.55) and (full_depth or p[:,2].max()<=.32):
            result.append(element)
    return result


def path_distance(points, matches, frame, spans):
    xyz=frame['positions']
    routes=np.array([[e['a'],e['b']] for e in spans])
    length=np.linalg.norm(xyz[routes[:,0]]-xyz[routes[:,1]],axis=1)
    # Duplicate CAD paths at a weld must keep the shortest physical link.
    edges={}
    for pair,L in zip(routes,length):
        q=tuple(sorted(pair))
        edges[q]=min(edges.get(q,np.inf),L)
    ij=np.array(list(edges))
    network=coo_matrix((list(edges.values()),(ij[:,0],ij[:,1])),shape=(len(xyz),len(xyz))).tocsr()
    distance=shortest_path(network,directed=False)
    names=sorted(matches)
    selected=np.array([matches[n] for n in names])
    ends=routes[selected]
    loc=np.array([points[n] for n in names])
    a,b=xyz[ends[:,0]],xyz[ends[:,1]]
    direction=b-a
    t=np.clip(np.sum((loc-a)*direction,axis=1)/length[selected]**2,0.,1.)
    along=np.c_[t,1-t]*length[selected,None]
    ideal=np.full((len(names),len(names)),np.inf)
    for u,v in product((0,1),repeat=2):
        ideal=np.minimum(ideal,distance[np.ix_(ends[:,u],ends[:,v])]+along[:,u,None]+along[None,:,v])
    assigned=selected[:,None]==selected[None,:]
    ideal[assigned]=np.abs(along[:,0,None]-along[None,:,0])[assigned]
    return names,ideal


def make_routes(frame, part, points, full_depth=False, aft_return=False):
    spans=source_spans(frame,full_depth,aft_return)
    match=closest_span(points,frame,spans)
    names,path=path_distance(points,match,frame,spans)
    xyz=np.array([points[n] for n in names])
    separation=np.linalg.norm(xyz[:,None,:]-xyz[None,:,:],axis=2)
    plausible=np.isfinite(path)&(path<=np.maximum(1.35*separation,separation+.40))
    # Short host-specific routes already belong to the audited baseline.
    # Condense the longer measured paths and retain both sides of their bay.
    long=plausible&(separation>.22)&(separation<1.36)
    if aft_return:
        y=xyz[:,1]
        z=xyz[:,2]
        long&=(np.minimum(y[:,None],y[None,:])<1.55)&(np.maximum(y[:,None],y[None,:])>1.55)
        long&=np.minimum(z[:,None],z[None,:])<.32
    elif full_depth:
        z=xyz[:,2]
        long&=(np.minimum(z[:,None],z[None,:])<.26)&(np.abs(z[:,None]-z[None,:])>.22)
    local=plausible&(separation>=.095)&(separation<=.38)
    beams={edge(row[:2]) for row in table(part,'beams')}
    angular={angular_key(row[:4]) for row in table(part,'torsionbars')}
    rows={}
    for b,c in zip(*np.nonzero(np.triu(long,1))):
        key=edge((names[b],names[c]))
        if key not in beams:
            rows['axial',key]=sorted({spans[match[n]]['member'] for n in key})
        direction=(xyz[c]-xyz[b])/separation[b,c]
        ends=[]
        for endpoint,other in ((b,c),(c,b)):
            nearby=np.flatnonzero(local[endpoint])
            nearby=nearby[nearby!=other]
            leverage=np.linalg.norm(np.cross(xyz[nearby]-xyz[endpoint],direction),axis=1)
            available=nearby[np.argsort(-leverage,kind='stable')[:3]]
            ends.append([j for j in available
                         if np.linalg.norm(np.cross(xyz[j]-xyz[endpoint],direction))>=.10])
        for a,d in product(*ends):
            if a==d:
                continue
            key=angular_key((names[a],names[b],names[c],names[d]))
            if key not in angular:
                rows['angular',key]=sorted({spans[match[n]]['member'] for n in key})
    return rows,len(match),len(spans)


def selection(groups, weights, bins, count):
    result=set()
    # Allocate routes across fixed geometric segments. This gives the
    # corridor actual support throughout its extent regardless of a clamp.
    for region in np.unique(bins):
        available=np.unique(groups[bins==region])
        best=available[np.argsort(weights[available],kind='stable')[:count]]
        result.update(best[weights[best]<-1.e-9])
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','archive','audit','calibration','recipe','fit','dual','output'):
        cli.add_argument(field,type=Path)
    cli.add_argument('--groups-per-region',type=int,default=36)
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    setup=load(a.original/'reference.json')
    recipe,fit=load(a.recipe),load(a.fit)
    source=checksum(a.archive)
    if (not setup['archive_sha256']==recipe['archive_sha256']==fit['archive_sha256']==source
            or checksum(a.recipe)!=fit['prototype_sha256'] or checksum(a.audit)!=recipe['audit_sha256']):
        raise ValueError('Corridor inputs differ from the frozen assembly')
    piece=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    part,_=reconstruct(piece,recipe,fit)
    nodes=node_table(part)
    points={n:np.asarray(v['position']) for n,v in nodes.items() if '__sh' in n or '__mount_' in n}
    frame=cad_frame(a.audit,a.calibration,setup['welded_components'])
    routes,point_count,span_count=make_routes(frame,part,points)
    keys=sorted(routes)
    with np.load(a.dual,allow_pickle=False) as data:
        if (data['archive_sha256'].item()!=source or data['prototype_sha256'].item()!=checksum(a.recipe)
                or data['seed_sha256'].item()!=checksum(a.fit)
                or data['original_setup_sha256'].item()!=checksum(a.original/'reference.json')):
            raise ValueError('Corridor pricing differs from its original fixture and fit')
        cost,_,_,G,names=route_cost(keys,points,data)
    full=node_table(archive_part(a.archive,'mochi_pickup_test'))
    m=np.array([full[n]['options']['nodeWeight']+recipe['mass_changes_kg'].get(n,0.) for n in names])
    H=G.multiply(np.repeat(1/np.sqrt(m),3)[:,None])
    rate=STEP_LIMIT/(DT**2*np.asarray(H.power(2).sum(axis=0)).ravel())
    pair=grouped_pairs(keys,points)
    prices=np.bincount(pair,weights=rate*cost)
    bands=np.array([.36,.60,.85,1.20])
    bins=np.digitize([np.mean([points[n][1] for n in ids]) for _,ids in keys],bands)
    kept=selection(pair,prices,bins,a.groups_per_region)
    additions=[dict(kind=k,nodes=ids,reference_rate=float(rate[i]),cad_members=routes[k,ids],
                    route_price=float(rate[i]*cost[i]),longitudinal_region=int(bins[i]))
               for i,(k,ids) in enumerate(keys) if pair[i] in kept]
    result=dict(recipe,new_rows=recipe['new_rows']+additions,
                corridor_geometry=dict(available_groups=len(prices),negative_groups=int(sum(prices< -1.e-9)),
                                       selected_groups=len(kept),selected_rows=len(additions),matched_points=point_count,
                                       source_span_count=span_count,region_boundaries_m=bands.tolist(),
                                       dual_sha256=checksum(a.dual),seed_sha256=checksum(a.fit)))
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
