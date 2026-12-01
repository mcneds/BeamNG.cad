"""Test whether a bounded ideal operator can preserve the complete original CAD response."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigh, orth
from scipy.sparse import coo_matrix, csc_matrix

from distributed_rail_fit import archive_part, damping_control, fixtures, largest, read_cad_scores
from frame_harness.build import node_table
from frame_port_compare import cad_frame, frame_prediction
from front_bay_cad_spectrum import cad_spectrum
from front_bay_operator import FixtureResponse
from rail_cross_sections import assemble
from rail_span_screen import DT, STEP_LIMIT, score
from rail_step_bound import fixed_step, frame_budget
from run import checksum


def symmetric(A):
    return .5*(A+A.T)


def fixed_diagonal_gain(gain):
    """Reconcile source cross-compliance with the step floor, keeping each source work."""
    diagonal=np.diag(gain)
    if np.min(diagonal)<=0.:
        raise ValueError('A requested original work value is below the exact compliance floor')
    scale=np.sqrt(diagonal)
    matrix=gain/(scale[:,None]*scale[None,:])
    delta=np.zeros_like(matrix)
    for _ in range(200):
        w,V=eigh(symmetric(matrix-delta))
        positive=(V*np.maximum(w,.01))@V.T
        delta=positive-(matrix-delta)
        matrix=positive.copy()
        np.fill_diagonal(matrix,1.)
        if np.max(abs(matrix-positive))<1.e-9:
            return symmetric(matrix)*scale[:,None]*scale[None,:]
    raise ValueError('Could not preserve the original work diagonal under the timestep floor')


def response_update(upper, free, F, desired, preserve_diagonal=False, minimum_energy=False):
    """Apply a positive stiffness release that reproduces the trained field."""
    pinned=upper[np.ix_(free,free)]
    factor=cho_factor(pinned)
    floor_u=cho_solve(factor,F)
    C=symmetric(F.T@floor_u)
    gain=symmetric(F.T@desired-C)
    w,V=eigh(C)
    root=(V*np.sqrt(w))@V.T
    inv=(V/np.sqrt(w))@V.T
    value,U=eigh(symmetric(inv@gain@inv))
    # Incompatible superpositions are projected to a small positive margin
    # above the exact compliance floor before preserving the spatial shape.
    if preserve_diagonal:
        correction=fixed_diagonal_gain(gain)-gain
    else:
        clipped=np.maximum(value,1.e-5)
        correction=root@(U*(clipped-value))@U.T@root
    target=desired+floor_u@cho_solve(cho_factor(C),correction)
    if minimum_energy:
        target=floor_u@cho_solve(cho_factor(C),symmetric(F.T@target))
    mismatch=pinned@target-F
    transmitted=upper[:,free]@cho_solve(factor,mismatch)
    interaction=symmetric(target.T@mismatch)
    if eigh(interaction,eigvals_only=True)[0]<=0.:
        raise ValueError('Trained correction is not a passive stiffness release')
    adjusted=upper-transmitted@cho_solve(cho_factor(interaction),transmitted.T)
    residual=adjusted[np.ix_(free,free)]@target-F
    if np.max(abs(residual))>1.e-5:
        raise ValueError('Bounded response update fails trained equilibrium')
    field=np.zeros((len(upper),target.shape[1]))
    field[free]=target
    info=dict(normalized_work_gain_modes=value.tolist(),projected_mode_count=int(np.sum(value<1.e-5)),
              maximum_force_residual_N=float(np.max(abs(residual))),
              max_pattern_adjustment_mm=float(1000*np.max(abs(target-desired))),
              preserves_original_work_diagonal=preserve_diagonal,minimum_energy_field=minimum_energy)
    return symmetric(adjusted),field,info


def inherit_source(adjusted, field, source):
    """Retain the trained responses while inheriting CAD softness elsewhere."""
    values,V=eigh(adjusted)
    keep=values>values[-1]*1.e-11
    if keep.sum()!=len(values)-6:
        raise ValueError('Trained stiffness has additional null modes')
    root=V[:,keep]*np.sqrt(values[keep])
    inv=V[:,keep]/np.sqrt(values[keep])
    trained=orth(root.T@field)
    P=np.eye(len(values[keep]))-trained@trained.T
    residual=P@(np.eye(len(P))-inv.T@source@inv)@P
    val,Q=eigh(symmetric(residual))
    softness=(Q*np.clip(val,0.,.995))@Q.T
    update=root@P@softness@P@root.T
    if np.max(abs(update@field))>1.e-5:
        raise ValueError('Inherited CAD softness modifies a trained response')
    return symmetric(adjusted-update)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','alternate','archive','audit','calibration','mass_prior','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--match-work-diagonal',action='store_true',
                     help='Preserve each original force-weighted target while adjusting cross-compliance')
    cli.add_argument('--minimum-energy-field',action='store_true',
                     help='Use the least-strain field compatible with the requested original work')
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    setup=load(a.original/'reference.json')
    mass=load(a.mass_prior)
    source=checksum(a.archive)
    if not setup['archive_sha256']==mass['archive_sha256']==source:
        raise ValueError('Exact-response inputs do not match the sealed frame')
    part,_=damping_control(archive_part(a.archive,'mochi_pickup_test'))
    full=assemble(part,{},{},mass['mass_changes_kg'],{},1.)
    frame_nodes=node_table(load(a.original/'fixture.jbeam')['cad_welded_mochi'])
    upper,names,_,_=frame_budget(full,set(frame_nodes),retain_frame_damping=True)
    upper*=.9999
    xyz={n:frame_nodes[n]['position'] for n in names}
    cad=cad_frame(a.audit,a.calibration,setup['welded_components'])
    train=setup|{'levels':[s for s in setup['levels'] if s['id'].endswith('+1')]}
    free,F,_,stages=fixtures(train,names)
    field=frame_prediction(cad,train|{'rest':xyz|train['rest']},True)
    desired=np.column_stack([np.concatenate([field[s['id']][n] for n in names])/1000 for s in stages])
    adjusted,trained,info=response_update(upper,free,F[free],desired[free],
                                          preserve_diagonal=a.match_work_diagonal,
                                          minimum_energy=a.minimum_energy_field)
    values,modes,_=cad_spectrum(upper,xyz,cad)
    prior=(modes/np.maximum(1.,values))@modes.T
    combined=inherit_source(adjusted,trained,prior)
    matrices={'trained_response':adjusted,'trained_response_and_source':combined}
    reports={}
    rest,all_nodes,_=fixed_step(full,set(frame_nodes),retain_frame_damping=True)
    ids={n:i for i,n in enumerate(all_nodes)}
    rows=np.array([3*ids[n]+d for n in names for d in range(3)])
    weights=np.repeat([DT/np.sqrt(all_nodes[n]['options']['nodeWeight']) for n in names],3)
    place=coo_matrix((weights,(rows,np.arange(len(rows)))),shape=(rest.shape[0],len(rows))).tocsc()
    for tag,K in matrices.items():
        reports[tag]=dict(assembled_step=float(largest(rest+place@csc_matrix(K)@place.T)[0][-1]))
    result=dict(archive_sha256=source,audit_sha256=checksum(a.audit),mass_prior_sha256=checksum(a.mass_prior),
                original_setup_sha256=checksum(a.original/'reference.json'),native_realizable=False,
                retains_frame_damping=True,training=info,variants=reports)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    empty=np.empty((len(upper),0))
    for key,folder in (('original',a.original),('alternate',a.alternate)):
        spec=load(folder/'reference.json')
        if spec['archive_sha256']!=source:
            raise ValueError('Fixture source differs from the sealed exact-response operator')
        target=read_cad_scores(folder,spec,a.audit,a.calibration)
        for name,K in matrices.items():
            computed=FixtureResponse(K,empty,spec,names).responses(np.empty(0))
            reports[name][key]=score(spec,computed,target)
    result['archive_unchanged']=checksum(a.archive)==source
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
