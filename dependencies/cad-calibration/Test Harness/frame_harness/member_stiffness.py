"""Fit an independent positive JBeam tangent to each measured CAD tube span."""
from itertools import combinations

import numpy as np
from scipy.linalg import block_diag
from scipy.optimize import nnls

from .reference import solve_frame


# A shared weld station has one central sample and four surface samples. The
# fit projects their translations onto the three translations and three
# rotations of the CAD cross-section. Finite station rigidity is a separate test.
STATION_OFFSETS = np.array([[0,0,0],[1,1,1],[1,-1,-1],[-1,1,-1],[-1,-1,1]], float) / np.sqrt(3)
POINTS = len(STATION_OFFSETS)
PAIRS = np.array([(i,j) for i in range(POINTS) for j in range(POINTS,2*POINTS)])
TORSIONS = np.array([
    (a,b,c,d) for b,c in combinations(range(2*POINTS),2)
    for a,d in combinations([i for i in range(2*POINTS) if i not in (b,c)],2)
    if min(a,b,c,d) < POINTS <= max(a,b,c,d)
])


def rigid_map(offsets):
    mapping = np.zeros((len(offsets),3,6))
    mapping[:,:,:3] = np.eye(3)
    for i, offset in enumerate(offsets):
        mapping[i,:,3:] = np.cross(np.eye(3),offset).T
    return mapping.reshape(-1,6)


def _gradients(points):
    delta = points[PAIRS[:,1]] - points[PAIRS[:,0]]
    lengths = np.linalg.norm(delta,axis=1)
    keep = lengths > 1e-6
    edges = PAIRS[keep]
    direction = delta[keep] / lengths[keep,None]
    axial = np.zeros((len(edges),2*POINTS,3))
    index = np.arange(len(edges))
    axial[index,edges[:,0]] = -direction
    axial[index,edges[:,1]] = direction

    a,b,c,d = points[TORSIONS].transpose(1,0,2)
    axis_length = np.linalg.norm(c-b,axis=1)[:,None]
    axis = (c-b) / np.maximum(axis_length,1e-20)
    pa = np.sum((a-b)*axis,axis=1,keepdims=True)
    pd = np.sum((d-b)*axis,axis=1,keepdims=True)
    left, right = a-b-pa*axis, d-b-pd*axis
    larm, rarm = np.linalg.norm(left,axis=1), np.linalg.norm(right,axis=1)
    keep = ((axis_length[:,0] > 1e-5) & (np.minimum(larm,rarm) > 1e-5)
            & (larm > .25*np.linalg.norm(a-b,axis=1)) & (rarm > .25*np.linalg.norm(d-c,axis=1)))
    bars = TORSIONS[keep]
    ga = -np.cross(axis[keep],left[keep]) / larm[keep,None]**2
    gd = np.cross(axis[keep],right[keep]) / rarm[keep,None]**2
    gc = -(pa[keep]*ga + pd[keep]*gd) / axis_length[keep]
    angular = np.zeros((len(bars),2*POINTS,3))
    for i, gradient in enumerate((ga,-ga-gc-gd,gc,gd)):
        angular[np.arange(len(bars)),bars[:,i]] = gradient
    return np.concatenate((axial,angular)).reshape(-1,6*POINTS),edges,bars


def fit_member_span(endpoints,radii,target):
    """Return the Cartesian point tangent, its generating native rows and relative energy residual."""
    if (np.shape(endpoints)!=(2,3) or np.shape(radii)!=(2,) or np.shape(target)!=(12,12)
            or np.any(np.asarray(radii)<=0) or not all(np.all(np.isfinite(v)) for v in (endpoints,radii,target))):
        raise ValueError('Invalid CAD span coordinates, radii or stiffness matrix')
    if np.linalg.norm(np.subtract(*endpoints)) < 1e-6:
        raise ValueError("CAD span endpoints coincide")
    offsets = [STATION_OFFSETS*r for r in radii]
    points = np.concatenate([p+o for p,o in zip(endpoints,offsets)])
    rows, edges, bars = _gradients(points)
    # All primitives annihilate a common rigid motion. Fixing one end leaves
    # six independent strains, including both transverse shears and twist.
    end_gradient = rows[:,3*POINTS:] @ rigid_map(offsets[1])
    eigenvalues, basis = np.linalg.eigh(target[6:,6:])
    if eigenvalues.min() <= 0:
        raise ValueError('CAD span has a nonpositive end stiffness')
    white = end_gradient @ (basis / np.sqrt(eigenvalues))
    i,j = np.triu_indices(6)
    weight = np.where(i==j,1.,np.sqrt(2.))
    design = (white[:,i]*white[:,j]).T*weight[:,None]
    norm = np.linalg.norm(design,axis=0)
    active = norm > 1e-22
    coef, residual = nnls(np.asfortranarray(design[:,active]/norm[active]),np.eye(6)[i,j]*weight,maxiter=500)
    take = np.flatnonzero(active)[coef>1e-9]
    springs = coef[coef>1e-9] / norm[take]
    tangent = rows[take].T @ (springs[:,None]*rows[take])
    laws = [('beam',edges[n].tolist(),float(k)) if n<len(edges) else
            ('bar',bars[n-len(edges)].tolist(),float(k)) for n,k in zip(take,springs)]
    return tangent,laws,float(residual/np.sqrt(6))


def study_member_cuts(frame,node_positions,cuts,scenarios,strengths):
    """Predict specified fixture cuts from span-local fits. Keep the original panel tangent."""
    xyz = frame['positions']
    radii = np.zeros(len(xyz))
    elements = frame['elements']
    for e in elements:
        ids = [e['a'],e['b']]
        radii[ids] = np.maximum(radii[ids],e['section']['radius_m'])
    fitted = frame['matrix'].copy()
    spans = []
    for e in elements:
        ids = [e['a'],e['b']]
        target = e['transform'].T @ e['local'] @ e['transform']
        k,laws,error = fit_member_span(xyz[ids],radii[ids],target)
        projection = block_diag(*(rigid_map(STATION_OFFSETS*radii[n]) for n in ids))
        projected = projection.T @ k @ projection
        fitted[np.ix_(e['dofs'],e['dofs'])] += projected-target
        spans.append((projected,len(laws),error))

    intact_frame = {k:v for k,v in frame.items() if k!='_constraint_solutions'} | {'matrix':fitted}
    intact = {name:solve_frame(intact_frame,node_positions,scenario,strengths)['compliance_m_n']
              for name,scenario in scenarios.items()}
    output = {}
    for name,cut in cuts.items():
        # The CAD cut has already been validated by cut_member_span. Match its
        # body and both stations; a body can contain many distinct spans.
        endpoints = np.asarray(cut['endpoints_m'])
        indices = [i for i,e in enumerate(elements) if e['member']==cut['body_id'] and any(
            np.allclose(xyz[[e['a'],e['b']]],order,atol=1e-6,rtol=0) for order in (endpoints,endpoints[::-1]))]
        if len(indices)!=1:
            raise ValueError('Member study needs one matching physical span: '+name)
        index = indices[0]
        e = elements[index]
        damaged = {k:v for k,v in intact_frame.items() if k!='_constraint_solutions'}
        damaged['matrix'] = fitted.copy()
        damaged['matrix'][np.ix_(e['dofs'],e['dofs'])] -= spans[index][0]
        damaged['elements'] = [row for row in elements if row is not e]
        results = {}
        for fixture in cut['fixtures']:
            after = solve_frame(damaged,node_positions,scenarios[fixture],strengths)['compliance_m_n']
            before = intact[fixture]
            results[fixture] = dict(intact_compliance_m_n=before,cut_compliance_m_n=after,
                                    stiffness_loss_fraction=1-before/after)
        output[name] = dict(member=cut['body_id'],released_rows=spans[index][1],fixtures=results)
    return dict(stations=len(xyz),spans=len(spans),max_span_residual=max(row[2] for row in spans),
                station_model='rigid cross sections; offline small-displacement response',cuts=output)
