"""Retain the full CAD elastic spectrum subject to the assembled timestep operator."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigh, null_space
from scipy.optimize import minimize, minimize_scalar
from scipy.sparse import coo_matrix, csc_matrix
from scipy.sparse.linalg import splu

from distributed_rail_fit import archive_part, damping_control, fixtures, largest, read_cad_scores
from frame_harness.build import node_table
from frame_harness.member_stiffness import rigid_map
from frame_port_compare import cad_frame, cad_port_maps, relative
from front_bay_operator import FixtureResponse
from rail_cross_sections import assemble
from rail_span_screen import DT, PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, STEP_LIMIT, score
from rail_step_bound import fixed_step, frame_budget
from run import checksum


def cad_spectrum(upper, points, frame):
    values,modes=eigh(upper)
    keep=values>values[-1]*1.e-10
    if keep.sum()!=len(values)-6:
        raise ValueError('Generalized frame requires six rigid modes')
    root=modes[:,keep]*np.sqrt(values[keep])
    port_map=cad_port_maps(frame,points,True)
    transfer=np.vstack(list(port_map.values()))
    balanced=transfer.T@root
    xyz=frame['positions']
    rigid=np.zeros((len(xyz),6,6))
    rigid[:,:3]=rigid_map(xyz-xyz.mean(axis=0)).reshape(-1,3,6)
    rigid[:,3:,3:]=np.eye(3)
    if np.max(abs(rigid.reshape(-1,6).T@balanced))>1.e-5:
        raise ValueError('Assembly-scaled source loads fail rigid equilibrium')
    A=csc_matrix(frame['matrix'])
    u=splu(A[6:,6:]).solve(balanced[6:])
    G=balanced[6:].T@u
    if np.max(abs(G-G.T))>1.e-7*np.max(abs(G)):
        raise ValueError('Source compliance lost reciprocity')
    compliance,Q=eigh(.5*(G+G.T))
    if compliance[0]<-1.e-7:
        raise ValueError('Source compliance has a negative elastic mode')
    dual=(modes[:,keep]/np.sqrt(values[keep]))@Q
    if np.max(abs((root@Q).T@dual-np.eye(len(compliance))))>1.e-7:
        raise ValueError('CAD spectrum bases do not preserve virtual work')
    return compliance,root@Q,dual


def attachment_shapes(path, setup, names, points, compliance, dual):
    if checksum(path)!=setup['manifest_sha256']:
        raise ValueError('Modal attachment manifest differs from the original fixture')
    manifest=json.loads(path.read_bytes())
    contract=manifest['fixed_attachment_contract'][manifest['steering_contract']['component']]
    rack={n.replace(manifest['model']+'__','mochi_pickup_test__',1)
          for row in contract['constraints'] for n in row['selected_parents']}
    groups=[sorted(rack)]
    groups.extend(t['sites'] for t in setup['test_cases']
                  if t['id'].startswith(('FL_lower','FR_lower')))
    result=[]
    for group in groups:
        xyz=np.array([points[n] for n in group])
        use=null_space(rigid_map(xyz-xyz.mean(axis=0)).T)
        indices=[3*names.index(n)+d for n in group for d in range(3)]
        force=dual[indices].T@use
        response=dual@(compliance[:,None]*force)
        G=force.T@(compliance[:,None]*force)
        w,V=eigh(.5*(G+G.T))
        if w[0]<=0.:
            raise ValueError('CAD attachment loads require positive elastic work')
        result.append(response@(V/np.sqrt(w)))
    return np.column_stack(result)


def fit_bands(values, modes, names, spec, target, seed, count):
    log=np.log(np.maximum(values,1.e-9))
    knots=np.quantile(log[values>1.],np.linspace(0.,1.,count))
    shape=np.column_stack([np.interp(log,knots,weight) for weight in np.eye(count)])
    free,F,W,stages=fixtures(spec,names)
    W,F=W[free],F[free]
    rows=modes[free]
    tests={t['id']:t for t in spec['test_cases']}
    rack=tests['rack_lateral']['sites']
    pivots=sorted({n for k,s in tests.items() if not k.startswith('rack_') for n in s['sites']})
    measured=np.array([relative(target[s['id']],tests[s['id'].rsplit('_',1)[0]],rack,pivots) for s in stages])
    goal=np.array([sum(np.dot(f,target[s['id']][n]) for n,f in s['forces'].items())/1000 for s in stages])
    tolerance=np.maximum(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*np.linalg.norm(measured,axis=1))
    nominal=np.full(count,np.log(seed))

    def loss(parameters):
        compliance=values*np.exp(shape@parameters)
        stiffness=1/np.maximum(1.,compliance)
        elasticity=cho_factor((rows*stiffness)@rows.T)
        U=cho_solve(elasticity,F)
        work=np.sum(F*U,axis=0)
        innovation=(1000*np.einsum('dca,dc->ca',W,U)-measured)/tolerance[:,None]
        work_error=np.log(work/goal)/.10
        strain=rows.T@U
        adjoint=cho_solve(elasticity,1000*np.einsum('dca,ca->dc',W,innovation/tolerance[:,None]))
        gradient=-np.sum(strain**2*(work_error/(.10*work))[None,:]+(rows.T@adjoint)*strain,axis=1)
        # Smooth neighbouring log-compliance scales. The remaining freedom
        # preserves distinct responses across the CAD spectrum.
        penalty=parameters-nominal
        value=.5*(np.sum(innovation**2)+np.sum(work_error**2)+.10*(penalty@penalty))
        return value,shape.T@(-gradient*stiffness*(compliance>1.))+.10*penalty

    fit=minimize(loss,nominal,jac=True,method='L-BFGS-B',bounds=[(-3.,2.)]*count,
                 options={'maxiter':90,'ftol':1.e-9})
    return np.exp(shape@fit.x),dict(converged=bool(fit.success),original_loss=float(fit.fun),
                                  compliance_knots=np.exp(knots).tolist(),scales=np.exp(fit.x).tolist())


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','alternate','archive','audit','calibration','mass_prior','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--bands',type=int,default=0,help='Fit this many CAD compliance bands on the original fixture')
    cli.add_argument('--modal-output',type=Path,help='Export native-coordinate displacements for the resolved CAD modes')
    cli.add_argument('--modal-count',type=int,default=36)
    cli.add_argument('--attachment-manifest',type=Path,help='Include independent modes of the declared attachment points')
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    original=load(a.original/'reference.json')
    receipt=load(a.mass_prior)
    source=checksum(a.archive)
    if not source==original['archive_sha256']==receipt['archive_sha256']:
        raise ValueError('CAD spectrum inputs use different baseline archives')
    assembled,_=damping_control(archive_part(a.archive,'mochi_pickup_test'))
    full=assemble(assembled,{}, {},receipt['mass_changes_kg'],{},1.)
    piece=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    nodes=node_table(piece)
    upper,names,fixed,nrows=frame_budget(full,set(nodes))
    upper*=.9999
    cad=cad_frame(a.audit,a.calibration,original['welded_components'])
    values,modes,dual=cad_spectrum(upper,{n:nodes[n]['position'] for n in names},cad)
    reference=read_cad_scores(a.original,original,a.audit,a.calibration)
    positive=original|{'levels':[s for s in original['levels'] if s['id'].endswith('+1')]}
    empty=np.empty((upper.shape[0],0))
    no_softness=np.empty(0)

    def stiffness(multiplier):
        return (modes/np.maximum(1.,multiplier*values))@modes.T

    def train_loss(log_scale):
        K=stiffness(np.exp(log_scale))
        model=FixtureResponse(K,empty,positive,names)
        rows=score(positive,model.responses(no_softness),reference)
        return .5*sum((x['relative_error_mm']/x['tolerance_mm'])**2+100*np.log(
            x['fitted_force_weighted_mm']/x['cad_force_weighted_mm'])**2 for x in rows.values())

    search=minimize_scalar(train_loss,bounds=(-2.,2.),method='bounded',options={'xatol':1.e-5})
    variants={key:dict(compliance_multiplier=scale) for key,scale in (
        ('from_cad',1.),('train_multiplier',float(np.exp(search.x))))}
    modifier={}
    if a.bands>=2:
        modifier['train_bands'],fit=fit_bands(values,modes,names,positive,reference,np.exp(search.x),a.bands)
        variants['train_bands']=dict(compliance_multiplier=None,band_fit=fit)
    operators={}
    nonframe,all_nodes,_=fixed_step(full,set(nodes))
    index={n:i for i,n in enumerate(all_nodes)}
    rows=np.array([3*index[n]+axis for n in names for axis in range(3)])
    weights=np.repeat([DT/np.sqrt(all_nodes[n]['options']['nodeWeight']) for n in names],3)
    place=coo_matrix((weights,(rows,np.arange(len(rows)))),shape=(nonframe.shape[0],len(rows))).tocsc()
    for key,v in variants.items():
        scale=modifier[key] if key in modifier else v['compliance_multiplier']
        K=stiffness(scale)
        operators[key]=K
        v['clipped_mode_count']=int(np.count_nonzero(scale*values<1.))
        v['assembled_step']=float(largest(nonframe+place@csc_matrix(K)@place.T)[0][-1])
    if a.modal_output:
        # Sample the elastic modes that stay softer than the explicit ceiling.
        # Their coordinates come from the full CAD source. Only the compliance
        # scale is calibrated on the original load cases.
        mult=modifier.get('train_bands',np.exp(search.x))
        compliance=np.maximum(1.,values*mult)
        active=np.flatnonzero(compliance>1.)
        selection=active[np.unique(np.round(np.linspace(0,len(active)-1,min(a.modal_count,len(active)))).astype(int))]
        shape=dual[:,selection]*np.sqrt(compliance[selection])
        source_operator=stiffness(mult)
        if a.attachment_manifest:
            local=attachment_shapes(a.attachment_manifest,original,names,
                                    {n:nodes[n]['position'] for n in names},compliance,dual)
            shape=np.column_stack((shape,local))
            gram=shape.T@source_operator@shape
            w,V=eigh(.5*(gram+gram.T))
            keep=w>1.e-8*w[-1]
            shape=shape@(V[:,keep]/np.sqrt(w[keep]))
        if np.max(abs(shape.T@source_operator@shape-np.eye(shape.shape[1])))>1.e-7:
            raise ValueError('Modal displacements do not yield unit target work')
        np.savez_compressed(a.modal_output,names=names,displacements=shape,archive_sha256=source,
                            mass_prior_sha256=checksum(a.mass_prior),audit_sha256=checksum(a.audit),
                            source_values=values[selection],compliance=compliance[selection],
                            attachment_manifest_sha256=checksum(a.attachment_manifest) if a.attachment_manifest else '',
                            original_setup_sha256=checksum(a.original/'reference.json'))
    result=dict(archive_sha256=source,mass_prior_sha256=checksum(a.mass_prior),
                cad_audit_sha256=checksum(a.audit),spectrum_modes=len(values),assembled_step_limit=STEP_LIMIT,
                fixed_part_step=fixed,removed_internal_frame_rows=nrows,native_realizable=False,
                fit_success=bool(search.success),variants=variants)
    # Candidate matrices are fixed before opening or scoring the moved layout.
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    for key,folder in (('original',a.original),('alternate',a.alternate)):
        spec=load(folder/'reference.json')
        if spec['archive_sha256']!=source:
            raise ValueError('Scored fixture differs from the sealed baseline')
        target=read_cad_scores(folder,spec,a.audit,a.calibration)
        for label,K in operators.items():
            model=FixtureResponse(K,empty,spec,names)
            variants[label][key]=score(spec,model.responses(no_softness),target)
    result['archive_unchanged']=checksum(a.archive)==source
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
