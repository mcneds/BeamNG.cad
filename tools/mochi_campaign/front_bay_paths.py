"""Choose native front-bay spring routes from the original CAD load paths."""
import argparse
from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import angular_key, read_cad_scores, spring_columns
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_load_path import edge, table
from frame_port_compare import cad_frame, frame_prediction
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def closest_span(positions, frame, spans):
    """Match physical frame points within the campaign's tube envelope."""
    p=np.array(list(positions.values()))
    match={}
    distance=np.full(len(p),np.inf)
    for i,e in enumerate(spans):
        start,end=frame['positions'][[e['a'],e['b']]]
        direction=end-start
        t=np.clip((p-start)@direction/(direction@direction),0.,1.)
        d=np.linalg.norm(p-start-t[:,None]*direction,axis=1)
        take=np.flatnonzero((d<distance)&(d<=e['section']['radius_m']+.04))
        distance[take]=d[take]
        match.update({j:i for j in take})
    names=list(positions)
    return {names[j]:i for j,i in match.items()}


def allowed_routes(part, frame, spans, positions, include_angular):
    sections=closest_span(positions,frame,spans)
    at_span=defaultdict(set)
    for name,i in sections.items():
        at_span[i].add(name)
    at_weld=defaultdict(set)
    for i,e in enumerate(spans):
        for joint in (e['a'],e['b']):
            at_weld[joint].add(i)
    adjacent=[at_weld[e['a']]|at_weld[e['b']] for e in spans]
    # Include long chords on one member and across up to two actual CAD welds.
    # The original topology, installed mass and failure-controlled rows stay intact.
    existing={edge(row[:2]) for row in table(part,'beams')}
    angular={angular_key(row[:4]) for row in table(part,'torsionbars')}
    rows={}
    for i,points in at_span.items():
        neighbourhood=set().union(*(adjacent[j] for j in adjacent[i]))
        for a in points:
            for j in neighbourhood:
                for b in at_span.get(j,()):
                    key=edge((a,b))
                    if a==b or key in existing or np.linalg.norm(positions[a]-positions[b])<.12:
                        continue
                    rows['axial',key]=sorted({spans[i]['member'],spans[j]['member']})
    for junction,incident in at_weld.items():
        if not include_angular or len({spans[i]['member'] for i in incident})<2:
            continue
        center=frame['positions'][junction]
        neighbourhood=set().union(*(adjacent[i] for i in incident))
        pool=set()
        for i in sorted(neighbourhood):
            eligible=at_span.get(i,())
            # A station away from the weld contributes usable angular leverage.
            # Include a near station too where the member has one.
            by_distance=sorted(eligible,key=lambda n:(np.linalg.norm(positions[n]-center),n))
            if by_distance:
                pool.update((by_distance[0],by_distance[-1]))
        if len(pool)>14:
            pool=set(sorted(pool,key=lambda n:(np.linalg.norm(positions[n]-center),n))[:10])|set(
                sorted(pool,key=lambda n:(-np.linalg.norm(positions[n]-center),n))[:4])
        neighbours=sorted(pool)
        for b,c in combinations(neighbours,2):
            offset=positions[c]-positions[b]
            length=np.linalg.norm(offset)
            if length<.10:
                continue
            direction=offset/length
            arm=[n for n in neighbours if n not in (b,c)
                 and np.linalg.norm(np.cross(positions[n]-positions[b],direction))>=.06]
            for a,d in combinations(arm,2):
                key=angular_key((a,b,c,d))
                if key in angular:
                    continue
                rows['angular',key]=sorted({spans[sections[n]]['member'] for n in key})
    return rows,sections


def choose_routes(routes,positions,masses,training,ideal,work,per_case,angular_per_case):
    names=list(positions)
    keys=sorted(routes)
    gradients=spring_columns(keys,positions,names)
    weights=np.repeat([masses[n]**-.5 for n in names],3)
    H=gradients.multiply(weights[:,None])
    reference_rates=STEP_LIMIT/(DT**2*np.asarray(H.power(2).sum(axis=0)).ravel())
    U=np.column_stack([np.concatenate([ideal[case['id']][n] for n in names])/1000 for case in training])
    sensitivity=reference_rates[:,None]*(gradients.T@U)**2/work
    groups=grouped_pairs(keys,positions)
    rank=np.zeros((int(groups.max())+1,len(training)))
    np.maximum.at(rank,groups,sensitivity)
    keep=set()
    for kind,count in (('axial',per_case),('angular',angular_per_case)):
        eligible=np.unique([i for (row_kind,_),i in zip(keys,groups) if row_kind==kind])
        if not count or not len(eligible):
            continue
        for values in rank.T:
            ranked=eligible[np.argsort(-values[eligible],kind='stable')[:count]]
            keep.update(ranked[values[ranked]>0])
    return [dict(kind=kind,nodes=ids,reference_rate=float(reference_rates[i]),
                 cad_members=routes[kind,ids],training_work_ratio=sensitivity[i].tolist())
            for i,(kind,ids) in enumerate(keys) if groups[i] in keep]


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','archive','audit','calibration','work_map','mass_plan','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--groups-per-case',type=int,default=36)
    cli.add_argument('--angular-per-case',type=int,default=0)
    cli.add_argument('--field',action='store_true',help='Retain CAD displacement fields under the original loads')
    cli.add_argument('--attachment-manifest',type=Path,help='Protect short existing links at declared rack attachments')
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    work_map=load(a.work_map)
    original=load(a.original/'reference.json')
    source=checksum(a.archive)
    if (not source==work_map['archive_sha256']==original['archive_sha256']
            or work_map['cad_audit_sha256']!=checksum(a.audit)
            or work_map['original_setup_sha256']!=checksum(a.original/'reference.json')):
        raise ValueError('Front-bay work map differs from the frozen calibration source')
    frame=cad_frame(a.audit,a.calibration,original['welded_components'])
    selected=set(work_map['selected_tube_members'])
    spans=[e for e in frame['elements'] if e['member'] in selected]
    fixture=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    nodes=node_table(fixture)
    positions={n:np.array(v['position']) for n,v in nodes.items()
               if '__sh' in n or '__mount_' in n}
    rates,matched=allowed_routes(fixture,frame,spans,positions,a.angular_per_case>0)
    scope={n:p for n,p in positions.items() if n in matched}
    masses={n:v['options']['nodeWeight'] for n,v in nodes.items()}
    training=[item for item in original['levels'] if item['id'].endswith('+1')]
    expected=read_cad_scores(a.original,original,a.audit,a.calibration)
    work=np.array([sum(np.dot(f,expected[c['id']][n]) for n,f in c['forces'].items())/1000 for c in training])
    train=original|{'levels':training,'rest':{n:p.tolist() for n,p in scope.items()}|original['rest']}
    ideal=frame_prediction(frame,train,True)
    for case,ports in expected.items():
        if case in ideal and any(not np.allclose(ideal[case][n],v,atol=1.e-7,rtol=1.e-7) for n,v in ports.items()):
            raise ValueError('Extended original CAD displacement field changes the frozen output')
    new_rows=choose_routes(rates,scope,masses,training,ideal,work,a.groups_per_case,a.angular_per_case)
    mass=load(a.mass_plan)
    if mass['archive_sha256']!=source:
        raise ValueError('Mass policy does not match the sealed frame')
    seed=(mass['original_with_geometry_prior']['mass_changes_kg'] if 'original_with_geometry_prior' in mass
          else mass['mass_changes_kg'])
    result=dict(archive_sha256=source,audit_sha256=checksum(a.audit),original_setup_sha256=checksum(a.original/'reference.json'),
                selected_cad_members=sorted(selected),work_map_sha256=checksum(a.work_map),mass_plan_sha256=checksum(a.mass_plan),
                points={},added_mass_kg={},mass_changes_kg=seed,new_rows=new_rows,matched_frame_points=len(matched),
                routes_available=len(rates),fit_cases=[c['id'] for c in training])
    if a.attachment_manifest:
        if checksum(a.attachment_manifest)!=original['manifest_sha256']:
            raise ValueError('Attachment manifest does not match the frozen original fixture')
        manifest=load(a.attachment_manifest)
        contract=manifest['fixed_attachment_contract'][manifest['steering_contract']['component']]
        parents={n.replace(manifest['model']+'__','mochi_pickup_test__',1)
                 for record in contract['constraints'] for n in record['selected_parents']}
        xyz={n:np.array(v['position']) for n,v in nodes.items()}
        protect=[]
        for row in table(fixture,'beams'):
            a_node,b_node=row[:2]
            if parents.intersection((a_node,b_node)) and np.linalg.norm(xyz[a_node]-xyz[b_node])<.12:
                protect.append(edge((a_node,b_node)))
        result.update(attachment_manifest_sha256=checksum(a.attachment_manifest),
                      protected_rack_links=sorted(set(protect)),rack_parent_nodes=sorted(parents))
    if a.field:
        owner={n:spans[matched[n]]['member'] for n in scope if n not in original['supports']}
        count=defaultdict(int)
        for member in owner.values():
            count[member]+=1
        result['training_field']=dict(
            point_weight={n:1./count[member] for n,member in owner.items()},
            cases={c['id']:{n:ideal[c['id']][n].tolist() for n in owner} for c in training})
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
