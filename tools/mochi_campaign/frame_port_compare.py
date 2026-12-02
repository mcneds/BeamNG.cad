"""Compare matched welded-frame load ports with the independent CAD tube and sheet model."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.sparse import bmat, csc_matrix
from scipy.sparse.linalg import splu

from run import checksum
from frame_harness.materials import load_snapshot
from frame_harness.membrane import add_panels, tube_mapping
from frame_harness.reference import build_frame, transfer


SETTLED_RANGE_MM = .10
RELEASE_RESIDUAL_MM = .05
RELAXATION_FORCE_N = 2.5
PORT_ERROR_FLOOR_MM = .10
PORT_ERROR_FRACTION = .25


def cad_port_maps(frame, positions, span_mapping):
    xyz=frame['positions']
    ports={}
    for name,point in positions.items():
        if span_mapping:
            dofs, block=tube_mapping(np.array(point),frame['elements'],xyz,np.eye(3))
            value=np.zeros((3,frame['matrix'].shape[0]))
            value[:,dofs]=block
        else:
            value=transfer(point,xyz)
        ports[name]=value
    return ports


def frame_prediction(frame, setup, span_mapping):
    matrix=csc_matrix(frame['matrix'])
    ports=cad_port_maps(frame,setup['rest'],span_mapping)
    pins=csc_matrix(np.vstack([ports[n] for n in setup['supports']]))
    if np.linalg.matrix_rank(pins.toarray())!=pins.shape[0]:
        raise ValueError('CAD port fixture has redundant supports')
    system=splu(bmat([[matrix,pins.T],[pins,None]],format='csc'))
    output={}
    for stage in setup['levels']:
        if not stage['forces']:continue
        rhs=sum(ports[n].T@v for n,v in stage['forces'].items())
        sol=system.solve(np.r_[rhs,np.zeros(pins.shape[0])])
        u=sol[:matrix.shape[0]]
        if np.linalg.norm(matrix@u+pins.T@sol[matrix.shape[0]:]-rhs)>1e-3:
            raise ValueError('CAD equilibrium residual exceeds 1 mN')
        output[stage['id']]={n:(1000*block@u) for n,block in ports.items()}
    return output


def native_displacements(folder, setup):
    raw=json.loads((folder/'frame-load.json').read_bytes())
    job=json.loads((folder/'setup.json').read_bytes())
    session=json.loads((folder/'session.json').read_bytes())
    end=json.loads((folder/'completion.json').read_bytes())
    basis=np.array(raw['basis'])
    if (end['status']!='completed' or end['job_id']!=job['id'] or end['session_id']!=session['session_id']
        or job['levels']!=setup['levels'] or not np.allclose(basis@basis.T,np.eye(3),atol=1e-5)
        or np.linalg.det(basis)<.999 or any(row['broken'] for row in raw['rows'])):
        raise ValueError('Invalid frame load run')
    if any(job.get(key) != setup.get(key) for key in ('block_seconds','rise_seconds','relaxation_rate')):
        raise ValueError('Frame load timing differs from the declared fixture')
    # BeamNG reports these nodes relative to a moving vehicle origin. Use the
    # fixed supports as the translation datum and verify their relative coordinates.
    pins=np.array([[r['p'][n] for n in setup['supports']] for r in raw['rows']])@basis.T
    centered_pins=pins-pins.mean(axis=1,keepdims=True)
    rest_pins=np.array([setup['rest'][n] for n in setup['supports']])
    pin_deviation_mm=1000*float(np.max(abs(centered_pins-(rest_pins-rest_pins.mean(axis=0)))))
    if pin_deviation_mm>.005:
        raise ValueError(f'Native frame supports departed from the CAD fixture by {pin_deviation_mm:.4f} mm')
    output={};drift=0.;unloaded_residual=0.
    for i, stage in enumerate(setup['levels'],1):
        indices=[j for j,r in enumerate(raw['rows']) if r['stage']==i]
        if len(indices)<8:raise ValueError(f'Incomplete frame plateau {i}')
        origin=pins[indices].mean(axis=1)
        points={n:np.array([raw['rows'][j]['p'][n] for j in indices])@basis.T-origin for n in setup['rest']}
        drift=max(drift,max(np.max(np.ptp(v,axis=0))*1000 for v in points.values()))
        mean={n:np.mean(p,axis=0) for n,p in points.items()}
        if not stage['forces']:
            if i==1:initial=mean
            unloaded_residual=max(unloaded_residual,max(np.linalg.norm(mean[n]-initial[n])*1000 for n in points))
            base=mean
            continue
        output[stage['id']]={n:1000*(mean[n]-base[n]) for n in points}
    return output,drift,unloaded_residual,pin_deviation_mm


def relative(values, test, rack, pivots):
    a=np.mean([values[n] for n in test['sites']],axis=0)
    counterpart=pivots if test['id'].startswith('rack_') else rack
    return a-np.mean([values[n] for n in counterpart],axis=0)


def cad_frame(audit_path, calibration, welded_components, panel_observer=None):
    audit=json.loads(audit_path.read_bytes())
    materials=load_snapshot(calibration/'material-snapshot.json')
    panels=json.loads((calibration/'welded-panels.json').read_bytes())['panels']
    if {p['id'] for p in panels}!=set(welded_components):
        raise ValueError('Welded panel scope differs between CAD and the native frame specimen')
    frame=build_frame(audit['sections'],materials=materials)
    observe = None if panel_observer is None else panel_observer(frame)
    add_panels(frame,panels,materials,observe_panel=observe)
    return frame


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('recordings','audit','calibration','output'):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    setup=json.loads((args.recordings/'reference.json').read_bytes())
    panel_file=args.calibration/'welded-panels.json'
    frame=cad_frame(args.audit,args.calibration,setup['welded_components'])
    cad=frame_prediction(frame,setup,True)
    endpoint=frame_prediction(frame,setup,False)
    native=[native_displacements(args.recordings/str(i),setup) for i in (1,2)]
    damping=setup.get('relaxation_rate',0.)
    peak_relaxation_force=max(r.get('relaxation_force_N',0.) for i in (1,2)
        for r in json.loads((args.recordings/str(i)/'frame-load.json').read_bytes())['rows'])
    peak_drift=max(r[1] for r in native)
    peak_residual=max(r[2] for r in native)
    settled=peak_drift<=SETTLED_RANGE_MM and peak_residual<=RELEASE_RESIDUAL_MM and peak_relaxation_force<=RELAXATION_FORCE_N
    rack=setup['test_cases'][0]['sites']
    pivots=sorted({n for t in setup['test_cases'] if not t['id'].startswith('rack_') for n in t['sites']})
    output=[]
    for test in setup['test_cases']:
        load_axis=test['axis']
        for sign in (-1,1):
            label=f"{test['id']}_{sign:+d}"
            values=[relative(v[label],test,rack,pivots) for v in (cad,endpoint,*[n[0] for n in native])]
            tolerance=max(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*max(np.linalg.norm(v) for v in values[:2]))
            errors=[min(np.linalg.norm(v-prediction) for prediction in values[:2]) for v in values[2:]]
            all_ports={n:{'cad_span_mm':cad[label][n].tolist(),'cad_endpoint_mm':endpoint[label][n].tolist(),
                          'native_mm':[r[0][label][n].tolist() for r in native]} for n in setup['rest']}
            output.append(dict(case=label,force_N=250*sign,axis=load_axis,
                               relative_CAD_span_mm=values[0].tolist(),relative_CAD_endpoint_mm=values[1].tolist(),
                               native_relative_mm=[v.tolist() for v in values[2:]],ports=all_ports,
                               error_to_closer_CAD_mapping_mm=errors,tolerance_mm=tolerance,
                               passes=bool(max(errors)<=tolerance) if settled else None))
    args.output.write_text(json.dumps(dict(archive_sha256=setup['archive_sha256'],
        manifest_sha256=setup['manifest_sha256'], tests=output,static_quality_pass=settled,
        peak_final_second_range_mm=peak_drift,peak_residual_after_release_mm=peak_residual,
        relaxation_rate_per_s=damping,peak_summed_relaxation_force_N=peak_relaxation_force,
        static_quality_limits=dict(final_second_mm=SETTLED_RANGE_MM,release_residual_mm=RELEASE_RESIDUAL_MM,
                                   summed_relaxation_force_N=RELAXATION_FORCE_N),
        peak_support_relative_deviation_mm=max(r[3] for r in native),
        source_sha256={file.name:checksum(file) for file in (args.audit,panel_file,args.calibration/'material-snapshot.json',
                       args.recordings/'reference.json')}),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
