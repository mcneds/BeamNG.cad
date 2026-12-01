"""Test a CAD port stiffness reduction within the sealed point-mass timestep."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh, null_space, svd
from scipy.sparse import bmat, csc_matrix
from scipy.sparse.linalg import splu

from frame_port_compare import cad_frame, cad_port_maps, frame_prediction
from rail_span_screen import DT, STEP_LIMIT, score
from frame_harness.member_stiffness import rigid_map
from run import checksum


def merge_ports(setups):
    positions={}
    for setup in setups.values():
        for name,position in setup['rest'].items():
            if name in positions and positions[name]!=position:
                raise ValueError('Fixture port moved in the sealed reference')
            positions[name]=position
    return dict(sorted(positions.items()))


def condensed_modes(frame, positions, mass):
    ports=cad_port_maps(frame,positions,True)
    transfer=np.vstack(list(ports.values()))
    measure,singular,directions=svd(transfer,full_matrices=False)
    active=singular>1e-10
    basis=directions[active]
    mapping=measure[:,active]*singular[active]
    if not np.allclose(mapping@basis,transfer,atol=1e-9):
        raise ValueError('Independent port displacements do not span the measured coordinates')
    # Form the elastic port compliance before inverting its eigenvalues.
    # An orthogonal rigid-motion complement keeps almost coincident shell
    # stations from corrupting the weak modes through the stiff inverse.
    weights=np.repeat(np.sqrt([mass[n] for n in positions]),3)
    _,ms,mv=svd(weights[:,None]*mapping,full_matrices=False)
    root=(mv.T*ms)@mv
    xyz=frame['positions']
    rigid=np.zeros((len(xyz),6,6))
    rigid[:,:3]=rigid_map(xyz-xyz.mean(axis=0)).reshape(-1,3,6)
    rigid[:,3:,3:]=np.eye(3)
    rigid=rigid.reshape(-1,6)
    distribute=root@basis
    elastic=null_space((distribute@rigid).T)
    if elastic.shape[1]!=len(ms)-6:
        raise ValueError('Condensed ports must retain the six frame rigid motions')
    loads=distribute.T@elastic
    if np.max(abs(rigid.T@loads))>1e-7:
        raise ValueError('Port compliance loads are not balanced')
    K=csc_matrix(frame['matrix'])
    u=splu(K[6:,6:]).solve(loads[6:])
    C=loads[6:].T@u
    if np.max(abs(C-C.T))>1e-7*np.max(abs(C)):
        raise ValueError('Condensed CAD compliance does not satisfy reciprocity')
    values,vectors=eigh(.5*(C+C.T))
    if np.min(values)<=0:
        raise ValueError('Condensed elastic port compliance is not positive')
    ports=dict(zip(positions,np.split(mapping,len(positions))))
    return 1/values,root@elastic@vectors,ports


def port_response(matrix, ports, setup):
    pin=np.vstack([ports[n] for n in setup['supports']])
    stages=[l for l in setup['levels'] if l['forces']]
    loads=np.column_stack([sum(ports[n].T@v for n,v in l['forces'].items()) for l in stages])
    factor=splu(bmat([[csc_matrix(matrix),csc_matrix(pin.T)],[csc_matrix(pin),None]],format='csc'))
    u=factor.solve(np.vstack([loads,np.zeros((len(pin),len(stages)))]))[:len(matrix)]
    if np.max(abs(pin@u))>1e-8:
        raise ValueError('Condensed CAD supports moved')
    return {stage['id']:{n:1000*block@u[:,i] for n,block in ports.items()} for i,stage in enumerate(stages)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','audit','calibration','output'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--stations',type=int,default=0,
                        help='Also retain this many existing chassis shell stations in descending order of mass')
    a=parser.parse_args()
    if a.stations<0:
        parser.error('Station count must be nonnegative')
    setups={k:json.loads((p/'reference.json').read_bytes()) for k,p in (('original',a.original),('alternate',a.alternate))}
    if any(setups['original'][k]!=setups['alternate'][k] for k in ('archive_sha256','manifest_sha256','welded_components')):
        raise ValueError('Fixtures use different sealed source inputs')
    frame=cad_frame(a.audit,a.calibration,setups['original']['welded_components'])
    part=json.loads((a.alternate/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    mass={row[0]:row[-1]['nodeWeight'] for row in part['nodes'][1:]}
    positions=merge_ports(setups)
    shell={row[0]:row[1:4] for row in part['nodes'][1:] if '__sh' in row[0] and row[0] not in positions}
    extra=sorted(shell,key=lambda n:(-mass[n],n))[:a.stations]
    if len(extra)!=a.stations:
        parser.error(f'Only {len(shell)} more shell stations are available')
    positions.update({n:shell[n] for n in extra})
    rate,weight,ports=condensed_modes(frame,positions,mass)
    reference={k:frame_prediction(frame,s,True) for k,s in setups.items()}
    results={}
    base=DT**2*np.max(rate)
    largest_allowed=(weight * (STEP_LIMIT/DT**2))@weight.T
    minimum_work={}
    for label,setup in setups.items():
        responses=port_response(largest_allowed,ports,setup)
        rows=score(setup,responses,reference[label])
        minimum_work[label]={name:dict(
            displacement_floor_mm=row['fitted_force_weighted_mm'],
            cad_mm=row['cad_force_weighted_mm'],
            ratio_to_cad=row['fitted_force_weighted_mm']/row['cad_force_weighted_mm'])
            for name,row in rows.items()}
    # Report the exact condensed control and the approximate positive
    # operators with the baseline port masses and increasingly relaxed caps.
    for scale in (1.,2.,4.,8.,16.,None):
        cap=STEP_LIMIT*scale/DT**2 if scale is not None else float('inf')
        clipped=np.minimum(rate,cap)
        fitted=(weight*clipped)@weight.T
        ratings={}
        for label,setup in setups.items():
            observed=port_response(fitted,ports,setup)
            ratings[label]=score(setup,observed,reference[label])
        tag='exact' if scale is None else str(scale)
        largest=np.max(clipped)*DT**2
        results[tag]=dict(port_mass_multiplier=scale,step_eigenvalue_at_sealed_port_masses=float(largest),
                          modes_clipped=int(np.count_nonzero(rate>cap)),**ratings)
    a.output.write_text(json.dumps(dict(archive_sha256=setups['original']['archive_sha256'],
        audit_sha256=checksum(a.audit),number_of_ports=len(ports),independent_coordinates=weight.shape[0],
        additional_shell_stations=extra,
        total_sealed_port_mass_kg=sum(mass[n] for n in ports),exact_step_eigenvalue=float(base),
        step_limit=STEP_LIMIT,force_weighted_error_limit_fraction=.10,
        work_floor_with_sealed_port_masses=minimum_work,results=results),
        indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
