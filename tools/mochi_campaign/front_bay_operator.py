"""Screen an ideal CAD-shaped frame tangent at the new point masses."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigh
from scipy.optimize import minimize
from scipy.sparse import coo_matrix, csc_matrix

from distributed_rail_fit import archive_part, damping_control, fixtures, largest, read_cad_scores
from frame_harness.build import node_table
from frame_port_compare import cad_frame, frame_prediction, relative
from rail_cross_sections import assemble
from rail_span_screen import DT, PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, STEP_LIMIT, score
from rail_step_bound import fixed_step, frame_budget
from run import checksum


class FixtureResponse:
    def __init__(self, upper, modes, spec, names):
        free,F,relative_rows,stages=fixtures(spec,names)
        self.names=names
        self.stages=stages
        self.free=free
        self.F=F[free]
        self.relative_rows=relative_rows[free]
        factor=cho_factor(upper[np.ix_(free,free)])
        self.displacements=cho_solve(factor,self.F)
        self.Z=cho_solve(factor,modes[free])
        self.port_displacements=modes[free].T@self.displacements
        self.condensed=modes[free].T@self.Z

    def displace(self, softness):
        # K = upper - modes*softness*modes.T. The rank-seven update
        # retains the exact support constraints through the pinned inverse.
        shape=np.eye(len(softness))-softness[:,None]*self.condensed
        coeff=np.linalg.solve(shape,softness[:,None]*self.port_displacements)
        return self.displacements+self.Z@coeff

    def responses(self, softness):
        U=np.zeros((3*len(self.names),len(self.stages)))
        U[self.free]=self.displace(softness)
        return {case['id']:dict(zip(self.names,1000*U[:,i].reshape(-1,3)))
                for i,case in enumerate(self.stages)}


def exact_modes(upper, xyz):
    weighted=upper@xyz
    g=xyz.T@weighted
    rates,directions=eigh(.5*(g+g.T))
    keep=rates>1.e-10*rates[-1]
    modes=weighted@(directions[:,keep]/np.sqrt(rates[keep]))
    # Columns are orthonormal in the inverse elastic metric. Subtracting a
    # component with factor below one preserves positive elastic stiffness.
    if np.linalg.eigvalsh(upper-modes@modes.T)[0]<-1.e-5:
        raise ValueError('CAD mode basis exceeds the maximal allowed stiffness')
    return modes


def tune(model, original, target, modes, kinetic_floor):
    test={s['id']:s for s in original['test_cases']}
    rack=test['rack_lateral']['sites']
    pivots=sorted({n for k,s in test.items() if not k.startswith('rack_') for n in s['sites']})
    shape=np.array([relative(target[c['id']],test[c['id'].rsplit('_',1)[0]],rack,pivots) for c in model.stages])
    limit=np.maximum(PORT_ERROR_FLOOR_MM,PORT_ERROR_FRACTION*np.linalg.norm(shape,axis=1))
    work=np.array([sum(np.dot(f,target[c['id']][n]) for n,f in c['forces'].items())/1000 for c in model.stages])

    def loss(softness, regularization):
        U=model.displace(softness)
        result=1000*np.einsum('dca,dc->ca',model.relative_rows,U)
        response=(result-shape)/limit[:,None]
        work_error=np.log(np.sum(U*model.F,axis=0)/work)/.10
        return .5*(np.sum(response**2)+np.sum(work_error**2)+regularization*np.sum(softness**2))

    variants={}
    initial=np.zeros(modes.shape[1])
    for name,regularization in (('minimum_compliance',None),('original_shape',0.),
                                ('minimum_change',1.)):
        if regularization is None:
            descriptor,softness=None,initial
        else:
            fit=minimize(loss,initial,args=(regularization,),method='L-BFGS-B',
                         bounds=[(0.,1.-kinetic_floor)]*len(initial),options={'ftol':1.e-12,'maxiter':500})
            softness=fit.x
            descriptor=dict(converged=bool(fit.success),loss=float(fit.fun))
        variants[name]=dict(softness=softness.tolist(),fit=descriptor)
    return variants


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','alternate','archive','audit','calibration','mass_prior','output'):
        cli.add_argument(field,type=Path)
    a=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    source=checksum(a.archive)
    original=load(a.original/'reference.json')
    mass=load(a.mass_prior)
    if not original['archive_sha256']==mass['archive_sha256']==source:
        raise ValueError('Operator inputs do not match the sealed frame')
    welded=load(a.original/'fixture.jbeam')['cad_welded_mochi']
    nodes=node_table(welded)
    native=archive_part(a.archive,'mochi_pickup_test')
    controlled,_=damping_control(native)
    full=assemble(controlled,{}, {},mass['mass_changes_kg'],{},1.)
    upper,names,fixed,frame_rows=frame_budget(full,set(nodes))
    upper*=.9999
    cad=cad_frame(a.audit,a.calibration,original['welded_components'])
    training=[c for c in original['levels'] if c['id'].endswith('+1')]
    extended={n:nodes[n]['position'] for n in names}|original['rest']
    spec=original|{'levels':training}
    field=frame_prediction(cad,spec|{'rest':extended},True)
    displacements=np.column_stack([np.concatenate([field[s['id']][n] for n in names])/1000 for s in training])
    modes=exact_modes(upper,displacements)
    original_target=read_cad_scores(a.original,original,a.audit,a.calibration)
    variants=tune(FixtureResponse(upper,modes,spec,names),original,original_target,modes,.005)
    rest,all_nodes,_=fixed_step(full,set(nodes))
    index={n:i for i,n in enumerate(all_nodes)}
    rows=np.array([3*index[n]+axis for n in names for axis in range(3)])
    weights=np.repeat([DT/np.sqrt(all_nodes[n]['options']['nodeWeight']) for n in names],3)
    place=coo_matrix((weights,(rows,np.arange(len(rows)))),shape=(rest.shape[0],len(rows))).tocsc()
    for entry in variants.values():
        K=upper-(modes*np.array(entry['softness']))@modes.T
        entry['assembled_step']=float(largest(rest+place@csc_matrix(K)@place.T)[0][-1])
    result=dict(archive_sha256=source,prior_sha256=checksum(a.mass_prior),maximum_step=STEP_LIMIT,
                static_frame_damping=0.,fixed_part_step=fixed,replaced_frame_rows=frame_rows,
                native_realizable=False,assembly_node_count=len(node_table(full)),variants=variants)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    for key,folder in (('original',a.original),('alternate',a.alternate)):
        setup=load(folder/'reference.json')
        if setup['archive_sha256']!=source:
            raise ValueError('Verification fixture differs from the sealed operator')
        target=read_cad_scores(folder,setup,a.audit,a.calibration)
        check=FixtureResponse(upper,modes,setup,names)
        for entry in variants.values():
            entry[key]=score(setup,check.responses(np.array(entry['softness'])),target)
    result['archive_unchanged']=checksum(a.archive)==source
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
