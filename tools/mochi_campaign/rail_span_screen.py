"""Screen CAD-local tube spring fits and their necessary native timestep mass."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import block_diag
from scipy.sparse import lil_matrix

from frame_port_compare import (
    PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, cad_frame, frame_prediction, relative,
)
from frame_load_path import work_displacement
from frame_harness.materials import load_snapshot
from frame_harness.member_stiffness import STATION_OFFSETS, fit_member_span, rigid_map
from run import checksum


DT = .0005
STEP_LIMIT = 3.2
AXIAL_RATES = (1.,.3,.1,.03,.01)


def spans_in_lower_rails(frame, end_y):
    result=[]
    for element in frame['elements']:
        start,end=frame['positions'][[element['a'],element['b']]]
        length=np.linalg.norm(end-start)
        if (length>=.04 and abs(end[1]-start[1])>=.8*length and .27<=min(start[1],end[1])
            and max(start[1],end[1])<=end_y and max(abs(start[2]),abs(end[2]))<=.025
            and start[0]*end[0]>0 and min(abs(start[0]),abs(end[0]))>=.095):
            result.append(element)
    return result


def native_mass_lower_bound(matrix):
    """Each 3x3 diagonal block must fit its point mass's timestep budget."""
    corners=[matrix[i:i+3,i:i+3].toarray() for i in range(0,matrix.shape[0],3)]
    return float(DT**2/STEP_LIMIT*sum(np.linalg.eigvalsh(c)[-1] for c in corners))


def axial_mass_floor(elements, axial_scale):
    """Necessary mass for the requested EA on these spans with explicit station points."""
    graph={}
    for e in elements:
        a,b=e['a'],e['b']
        graph.setdefault(a,set()).add(b)
        graph.setdefault(b,set()).add(a)
    signs={}
    for start in graph:
        if start in signs:
            continue
        signs[start]=1
        pending=[start]
        while pending:
            a=pending.pop()
            for b in graph[a]:
                if b in signs:
                    if signs[b]==signs[a]:
                        raise ValueError('Rail mass witness requires chains without odd cycles')
                    continue
                signs[b]=-signs[a]
                pending.append(b)
    # Alternate unit longitudinal translations at adjacent stations. Every
    # particle has unit displacement, independent of the station lever arms.
    # Axial work alone is a lower bound on the total elastic work.
    axial_work=sum(4*e['transform'][0,1]**2*e['local'][0,0] for e in elements)*axial_scale
    return float(DT**2/STEP_LIMIT*axial_work)


def fit_spans(frame, elements, material, axial_scale, width_scale):
    xyz=frame['positions']
    stations=sorted({index for e in elements for index in (e['a'],e['b'])})
    indices={i:j for j,i in enumerate(stations)}
    radii={i:width_scale*max(e['section']['radius_m'] for e in elements if i in (e['a'],e['b']))
           for i in stations}
    width=3*len(STATION_OFFSETS)
    point=lil_matrix((width*len(stations),width*len(stations)))
    projected=frame['matrix'].copy()
    physical_mass=0.
    receipts=[]
    for e in elements:
        ids=[e['a'],e['b']]
        local=e['local'].copy()
        local[np.ix_([0,6],[0,6])]*=axial_scale
        T=e['transform']
        target=T.T@local@T
        r=[radii[i] for i in ids]
        tangent,laws,error=fit_member_span(xyz[ids],r,target)
        rigidity=block_diag(*(rigid_map(STATION_OFFSETS*rad) for rad in r))
        replacement=rigidity.T@tangent@rigidity
        dofs=np.concatenate([np.arange(width*indices[i],width*(indices[i]+1)) for i in ids])
        point[np.ix_(dofs,dofs)]+=tangent
        projected[np.ix_(e['dofs'],e['dofs'])]+=replacement-T.T@e['local']@T
        length=np.linalg.norm(xyz[ids[0]]-xyz[ids[1]])
        physical_mass+=material[e['member']]['density_kg_m3']*e['section']['area_m2']*length
        receipts.append(dict(member=e['member'],endpoints_m=xyz[ids].tolist(),span_fit_error=error,
                             axial_rows=sum(s[0]=='beam' for s in laws),angular_rows=sum(s[0]=='bar' for s in laws)))
    return frame|{'matrix':projected},dict(stations=len(stations),point_coordinates=len(stations)*len(STATION_OFFSETS),
        represented_tube_mass_kg=physical_mass,necessary_point_mass_kg=native_mass_lower_bound(point.tocsc()),
        exact_axial_target_mass_floor_kg=axial_mass_floor(elements,axial_scale),
        max_span_fit_error=max(e['span_fit_error'] for e in receipts),spans=receipts)


def score(setup, results, reference):
    tests={t['id']:t for t in setup['test_cases']}
    rack=tests['rack_lateral']['sites']
    pivots=sorted({n for key,t in tests.items() if not key.startswith('rack_') for n in t['sites']})
    scores={}
    for stage in setup['levels']:
        label=stage['id']
        if label not in results:
            continue
        test=tests[label.rsplit('_',1)[0]]
        predicted=relative(results[label],test,rack,pivots)
        cad=relative(reference[label],test,rack,pivots)
        work=work_displacement(results[label],stage['forces'])
        cad_work=work_displacement(reference[label],stage['forces'])
        error=float(np.linalg.norm(predicted-cad))
        tolerance=max(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*np.linalg.norm(cad))
        fraction=abs(work-cad_work)/cad_work
        scores[label]=dict(relative_error_mm=error,tolerance_mm=float(tolerance),
             force_weighted_error_fraction=fraction,cad_force_weighted_mm=cad_work,
             fitted_force_weighted_mm=work,pass_screen=bool(error<=tolerance and fraction<=.10))
    return scores


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','audit','calibration','output'):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    setups={k:json.loads((p/'reference.json').read_bytes()) for k,p in (('original',a.original),('alternate',a.alternate))}
    if any(setups['original'][k]!=setups['alternate'][k] for k in ('archive_sha256','manifest_sha256','welded_components')):
        raise ValueError('Fixtures use different sealed source inputs')
    frame=cad_frame(a.audit,a.calibration,setups['original']['welded_components'])
    material=load_snapshot(a.calibration/'material-snapshot.json')
    reference={k:frame_prediction(frame,setup,True) for k,setup in setups.items()}
    trials={}
    for name,end_y in (('front_transition',1.16),('front_and_main_rails',1.89)):
        elements=spans_in_lower_rails(frame,end_y)
        variants=[]
        for width in (1.,3.):
            for axial in AXIAL_RATES:
                model,fit=fit_spans(frame,elements,material,axial,width)
                original=score(setups['original'],frame_prediction(model,setups['original'],True),reference['original'])
                check=score(setups['alternate'],frame_prediction(model,setups['alternate'],True),reference['alternate'])
                variants.append(dict(width_scale=width,axial_scale=axial,fit=fit,original=original,alternate=check))
        trials[name]=variants
    a.output.write_text(json.dumps(dict(archive_sha256=setups['original']['archive_sha256'],
        cad_audit_sha256=checksum(a.audit), materials_sha256=checksum(a.calibration/'material-snapshot.json'),
        step_s=DT,step_limit=STEP_LIMIT,force_weighted_error_limit_fraction=.10,results=trials),
        indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
