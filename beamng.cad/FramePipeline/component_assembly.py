"""Mixed axial/angular frequency audit for component-only diagnostic packaging."""
import math

import numpy as np
from scipy.linalg import cholesky, eigh, eigvalsh, solve_triangular

from frame_harness.build import beam_table
from frame_harness.projection import axial_columns
from frame_harness.torsion import columns as angular_columns, table as angular_table


def _largest(matrix):
    return float(eigvalsh(matrix,subset_by_index=(len(matrix)-1,len(matrix)-1),check_finite=False)[0])


def _panel_projection(weighted, springs, variable, owner_indices):
    # For fixed K0, changing a positive angle spring k with column u is safe
    # exactly when k*u'*(limit I-K0)^-1*u <= 1. Evaluate this compliance in
    # the actual assembled mass metric, then bound each body and their sum.
    fixed=~variable
    fixed_stiffness=(weighted[:,fixed]*springs[fixed])@weighted[:,fixed].T
    fixed_hz=math.sqrt(max(0.,_largest(fixed_stiffness)))/(2*math.pi)
    # Archived 350 Hz calibrated frames can pick up a few millihertz from
    # the mounts alone. Use the existing 0.01 Hz audit tolerance consistently
    # and retain every protected coefficient in the packaged frame.
    target_hz=min(350.01-1e-7,max(350.,fixed_hz+.001))
    limit=(2*math.pi*target_hz)**2
    spare=limit*np.eye(len(fixed_stiffness))-fixed_stiffness
    try:factor=cholesky(spare,lower=True,check_finite=False)
    except np.linalg.LinAlgError:
        raise ValueError(f'Frame and authored mounts reach {fixed_hz:.4f} Hz before stiff-panel bracing. The component assembly limit is 350 Hz; reduce the mounting stiffness or revise the layout.') from None
    active=solve_triangular(factor,weighted[:,variable]*np.sqrt(springs[variable]),lower=True,check_finite=False)
    column_norm=np.einsum('ij,ij->j',active,active)
    scales=1/np.maximum(1.,column_norm)
    # Preserve independent owners' stiffness. A severe limit on one panel
    # must not soften every unrelated panel by the same initial factor.
    for ids in owner_indices.values():
        local=active[:,ids]*np.sqrt(scales[ids]);gram=local.T@local if local.shape[1]<local.shape[0] else local@local.T
        scales[ids]/=max(1.,_largest(gram))
    local=active*np.sqrt(scales)
    gram=local.T@local if local.shape[1]<local.shape[0] else local@local.T
    scales/=max(1.,_largest(gram))
    return scales*(1.-1e-10),fixed_hz


def _truss_modes(part, indices, xyz):
    """Represent a prestressed internal tangent by positive mode columns for projection."""
    from components import expand
    names=[r[0] for r,_ in expand(part['nodes'])]
    local={n:i for i,n in enumerate(names)}
    rows=[(r,o) for r,o in expand(part['beams']) if all(n in local for n in r) and not o.get('breakGroup')]
    if not any(abs(o.get('beamPrecompression',1.)-1.)>1e-10 for _,o in rows):
        return None
    ids=np.array([indices[n] for n in names])
    pairs=np.array([[local[a],local[b]] for (a,b),_ in rows])
    springs=np.array([o['beamSpring'] for _,o in rows])
    ratio=np.array([o.get('beamPrecompression',1.) for _,o in rows])
    weight=springs*(1-ratio)
    stress=np.zeros((len(ids),len(ids)));a,b=pairs.T
    np.add.at(stress,(a,b),-weight);np.add.at(stress,(b,a),-weight)
    np.fill_diagonal(stress,-stress.sum(axis=1))
    axial=axial_columns(xyz[ids],pairs)[0]
    tangent=(axial*(springs*ratio))@axial.T+np.kron(stress,np.eye(3))
    values,vectors=eigh(tangent)
    tol=max(values[-1]*1e-10,1e-8)
    if values[0]<-tol:
        raise ValueError('Stiff-panel axial truss has an unstable internal tangent')
    keep=values>tol
    columns=np.zeros((3*len(xyz),np.sum(keep)))
    columns[(3*ids[:,None]+np.arange(3)).ravel()]=vectors[:,keep]
    return {frozenset(r) for r,_ in rows},columns,values[keep]


def screen(parts, nodes, project_assembly, stiff_panel_owners):
    from components import expand
    names=list(nodes);indices={n:i for i,n in enumerate(names)}
    xyz=np.array([nodes[n]['position'] for n in names]);mass=np.array([nodes[n]['options']['nodeWeight'] for n in names])
    trusses={owner:result for owner in parts if owner in stiff_panel_owners
             for result in [_truss_modes(parts[owner],indices,xyz)] if result is not None}
    beams=[row for owner,part in parts.items() for row in beam_table(part)
           if owner not in trusses or frozenset((row['a'],row['b'])) not in trusses[owner][0]]
    bars=[(owner,row) for owner,part in parts.items() for row in angular_table(part)]
    axial=axial_columns(xyz,[[indices[b['a']],indices[b['b']]] for b in beams])[0]
    columns=axial
    if bars:
        ids=[[indices[n] for n in row['nodes']] for _,row in bars]
        columns=np.column_stack((axial,angular_columns(xyz,ids)))
    springs=np.array([b['spring'] for b in beams]+[row['options']['spring'] for _,row in bars],dtype=float)
    mode_owners=[owner for owner,(_,_,values) in trusses.items() for _ in values]
    if trusses:
        columns=np.column_stack((columns,*[v[1] for v in trusses.values()]))
        springs=np.concatenate((springs,*[v[2] for v in trusses.values()]))
    if not np.isfinite(springs).all() or np.any(springs<0) or not np.isfinite(mass).all() or np.any(mass<=0):
        raise ValueError('Assembly requires positive finite node masses and nonnegative finite spring coefficients')
    positive=columns[:,springs>0]
    rank=int(np.linalg.matrix_rank(positive/np.linalg.norm(positive,axis=0),tol=1e-7))
    expected=3*len(xyz)-6
    if rank!=expected:raise ValueError('Mounted assembly has unconstrained motion; use separated mounting points')
    weighted=columns/np.sqrt(np.repeat(mass,3))[:,None]
    def max_hz(values):return math.sqrt(max(0.,_largest((weighted*values)@weighted.T)))/(2*math.pi)
    before=max_hz(springs);after=before;uniform=1.;projections={};truss_projections={}
    if before>350.01:
        if not project_assembly:
            raise ValueError(f'Mounts exceed the 350 Hz numerical limit ({before:.1f} Hz); reduce connection stiffness or revise the layout')
        if stiff_panel_owners:
            owners=np.array([owner for owner,_ in bars]+mode_owners,dtype=object)
            variable=np.r_[np.zeros(len(beams),dtype=bool),np.isin(owners,list(stiff_panel_owners))]
            if not variable.any():raise ValueError(f'Assembly reaches {before:.2f} Hz with no stiff-panel angular springs to project; reduce mounting stiffness or revise layout')
            selected=owners[variable[len(beams):]]
            owner_indices={owner:np.flatnonzero(selected==owner) for owner in set(selected)}
            scales,fixed_hz=_panel_projection(weighted,springs,variable,owner_indices)
            for owner in trusses:
                ids=owner_indices[owner]
                # One factor preserves every force-balance equation and the
                # CAD rest shape. Independent modal scaling has no equivalent
                # set of native axial springs on the original panel graph.
                scales[ids]=min(scales[ids])
            springs[variable]*=scales
            after=max_hz(springs)
            if after>350.01:raise ValueError(f'Stiff-panel assembled frequency projection failed ({after:.3f} Hz)')
            for owner,local in owner_indices.items():
                factors=scales[local];part=parts[owner]
                if owner in trusses:
                    factor=float(factors[0])
                    rows=[]
                    for ids,options in expand(part['beams']):
                        if frozenset(ids) in trusses[owner][0]:
                            options=options|dict(beamSpring=options['beamSpring']*factor,
                                                 beamDamp=options.get('beamDamp',0.)*factor)
                        rows.append([*ids,options])
                    part['beams']=[part['beams'][0],*rows]
                    if part.get('torsionbars'):
                        angles=[]
                        for ids,options in expand(part['torsionbars']):
                            angles.append([*ids,options|dict(spring=options['spring']*factor,
                                                             damp=options.get('damp',0.)*factor)])
                        part['torsionbars']=[part['torsionbars'][0],*angles]
                    truss_projections[owner]=dict(scale=factor,fixed_terms_frequency_hz=fixed_hz)
                    continue
                rows=[];details=[]
                for (ids,options),factor in zip(expand(part['torsionbars']),factors):
                    # This constitutive design uses c=k*dt/8. Keep that ratio
                    # when assigning its angular coefficients for this package.
                    actual=options|dict(spring=float(options['spring']*factor),damp=float(options['damp']*factor))
                    rows.append([*ids,actual]);details.append(dict(nodes=list(ids),spring_scale=float(factor)))
                part['torsionbars']=[part['torsionbars'][0],*rows]
                projections[owner]=dict(minimum_scale=float(min(factors)),median_scale=float(np.median(factors)),
                    maximum_scale=float(max(factors)),fixed_terms_frequency_hz=fixed_hz,angular_terms=details)
        else:
            # Legacy diagnostic packages allow an explicitly reported <=1%
            # projection of the assembled copy, never the source on disk.
            uniform=(350/before)**2
            if uniform<.99:raise ValueError(f'Mounts exceed the 350 Hz numerical limit ({before:.1f} Hz); reduce connection stiffness or revise the layout')
            for part in parts.values():
                for section,spring,damp in [('beams','beamSpring','beamDamp'),('torsionbars','spring','damp')]:
                    if section not in part:continue
                    rows=[[ *ids,options|{spring:options[spring]*uniform,damp:options.get(damp,0.)*math.sqrt(uniform)}]
                          for ids,options in expand(part[section])]
                    part[section]=[part[section][0],*rows]
            after=max_hz(springs*uniform)
    return dict(rank=rank,expected_rank=expected,requested_maximum_frequency_hz=before,maximum_frequency_hz=after,
                angular_constraints=len(bars),assembly_spring_scale=uniform,stiff_panel_angular_projection=projections,
                stiff_panel_truss_projection=truss_projections,
                qualification='diagnostic assembly; source frame calibration does not qualify attached components')
