"""Measure the rack attachment's self-balanced compliance modes without fixture supports."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh, null_space
from scipy.sparse import bmat, csc_matrix
from scipy.sparse.linalg import splu

from distributed_rail_fit import archive_part
from fit_cross_section_vehicle import axial_rates
from frame_harness.build import node_table
from frame_harness.member_stiffness import rigid_map
from frame_port_compare import cad_frame, cad_port_maps
from rail_cross_sections import assemble, matrix
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def balanced_response(stiffness, rigid, forces):
    if np.max(abs(rigid.T@forces))>1.e-7:
        raise ValueError('Rack attachment loads do not balance force and moment')
    system=bmat([[csc_matrix(stiffness),csc_matrix(rigid)],[csc_matrix(rigid.T),None]],format='csc')
    rhs=np.vstack((forces,np.zeros((rigid.shape[1],forces.shape[1]))))
    sol=splu(system).solve(rhs)
    if np.max(abs((system@sol-rhs)))>1.e-5:
        raise ValueError('Free-frame attachment solve did not satisfy equilibrium')
    compliance=forces.T@sol[:stiffness.shape[0]]
    return .5*(compliance+compliance.T)


def cad_compliance(frame, sites, forces):
    maps=cad_port_maps(frame,sites,True)
    projected=np.vstack(list(maps.values())).T@forces
    xyz=frame['positions']
    rigid=np.zeros((len(xyz),6,6))
    rigid[:,:3]=rigid_map(xyz-xyz.mean(axis=0)).reshape(-1,3,6)
    rigid[:,3:,3:]=np.eye(3)
    return balanced_response(frame['matrix'],rigid.reshape(-1,6),projected)


def native_compliance(part, sites, forces):
    K,names=matrix(part)
    nodes=node_table(part)
    xyz=np.array([nodes[n]['position'] for n in names])
    port=[3*names.index(n)+axis for n in sites for axis in range(3)]
    loads=np.zeros((len(names)*3,forces.shape[1]))
    loads[port]=forces
    C=balanced_response(K,rigid_map(xyz-xyz.mean(axis=0)),loads)
    m=np.repeat([nodes[n]['options']['nodeWeight'] for n in sites],3)
    scalar_floor=DT**2/STEP_LIMIT*(forces.T/m[None,:])@forces
    return C,scalar_floor


def describe(cad, native, minimum, forces, sites):
    values,basis=eigh(cad)
    active=values>values[-1]*1.e-9
    transform=basis[:,active]/np.sqrt(values[active])
    ratio,modes=eigh(transform.T@native@transform)
    encoded=forces@transform@modes[:,-1]
    mode=encoded.reshape(-1,3)
    mode/=np.max(np.linalg.norm(mode,axis=1))
    return dict(finite_cad_modes=int(active.sum()),cad_null_modes=int((~active).sum()),
                compliance_ratios=ratio.tolist(),
                timestep_only_minimum_ratios=eigh(transform.T@minimum@transform,eigvals_only=True).tolist(),
                peak_native_null_compliance_m_N=float(eigh(basis[:,~active].T@native@basis[:,~active],
                                                           eigvals_only=True)[-1]) if (~active).any() else None,
                worst_mode_unit_force=dict(zip(sites,mode.tolist())))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ('original','archive','manifest','audit','calibration','prototype','fitted','output'):
        cli.add_argument(field,type=Path)
    args=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    original=load(args.original/'reference.json')
    source=checksum(args.archive)
    proposal,fitted=load(args.prototype),load(args.fitted)
    if (not original['archive_sha256']==proposal['archive_sha256']==fitted['archive_sha256']==source
            or checksum(args.manifest)!=original['manifest_sha256']
            or checksum(args.prototype)!=fitted['prototype_sha256']):
        raise ValueError('Rack modal inputs differ from the frozen vehicle')
    model='mochi_pickup_test'
    manifest=load(args.manifest)
    contract=manifest['fixed_attachment_contract'][manifest['steering_contract']['component']]
    parents={n.replace(manifest['model']+'__',model+'__',1)
             for item in contract['constraints'] for n in item['selected_parents']}
    fixture=load(args.original/'fixture.jbeam')['cad_welded_mochi']
    full=archive_part(args.archive,model)
    base=node_table(fixture)
    archive_nodes=node_table(full)
    sites={n:np.array(base[n]['position']) for n in sorted(parents)}
    if any(not np.array_equal(p,archive_nodes[n]['position']) for n,p in sites.items()):
        raise ValueError('Rack parent position drifted from the sealed fixture')
    xyz=np.array(list(sites.values()))
    forces=null_space(rigid_map(xyz-xyz.mean(axis=0)).T)
    frame=cad_frame(args.audit,args.calibration,original['welded_components'])
    target=cad_compliance(frame,sites,forces)
    new={(r['kind'],tuple(r['nodes'])):r['reference_rate'] for r in proposal['new_rows']}
    points={n:np.array(v) for n,v in proposal['points'].items()}
    candidate=assemble(fixture,points,proposal['added_mass_kg'],proposal['mass_changes_kg'],new,1.)
    axial=axial_rates(candidate,set(node_table(candidate)))
    bars={tuple(row[:4]):row[-1] for row in candidate['torsionbars'][1:] if isinstance(row,list)}
    for row in fitted['rates']:
        kind,ids=row['kind'],tuple(row['nodes'])
        if kind=='axial':
            axial[kind,ids]['beamSpring']=row['rate']
        else:
            bars[ids]['spring']=row['rate']
    out={}
    matrices={}
    for tag,part in (('sealed',fixture),('candidate',candidate)):
        native,floor=native_compliance(part,sites,forces)
        out[tag]=describe(target,native,floor,forces,sites)
        matrices[tag]=native
    ratio,vectors=eigh(matrices['candidate'],matrices['sealed'])
    v=vectors[:,-1]
    total_force=np.linalg.norm((forces@v).reshape(-1,3),axis=1).sum()
    normalized=v/total_force
    comparison=dict(candidate_over_sealed=float(ratio[-1]),
                    force_weighted_displacement_250N_mm={
                        tag:float(250000.*normalized@A@normalized) for tag,A in (matrices|{'CAD':target}).items()
                    })
    result=dict(archive_sha256=source,manifest_sha256=checksum(args.manifest),candidate_sha256=checksum(args.fitted),
                rack_parents={n:p.tolist() for n,p in sites.items()},results=out,same_load_comparison=comparison)
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
