"""Self-equilibrated axial bracing for a stiff detachable CAD sheet."""
import itertools
import math

import numpy as np
from scipy.linalg import eigvalsh

from frame_harness.projection import axial_columns


def _stress_block(points, mass):
    # Project out translations and every affine function of the CAD coordinates.
    # Multiplying this stress matrix by any rest coordinate gives zero force.
    g = np.sqrt(mass)
    centered = points - np.average(points, axis=0, weights=mass)
    _, singular, basis = np.linalg.svd(centered*g[:, None], full_matrices=False)
    affine = centered @ basis[singular > singular[0]*1e-7].T
    columns = np.column_stack((np.ones(len(mass)), affine))
    q = np.linalg.qr(g[:, None]*columns)[0]
    return g[:, None] * (np.eye(len(mass)) - q @ q.T) * g


def _separated_blocks(group, conflicts):
    """Cover both ends of sub-resolution pairs without a native beam between them."""
    if not any(conflicts[i].intersection(group) for i in group):
        return [group]
    pending = list(group)
    blocks = []
    while pending:
        selected = []
        for i in [*pending, *group]:
            if i not in selected and not conflicts[i].intersection(selected):
                selected.append(i)
        blocks.append(selected)
        pending = [i for i in pending if i not in selected]
    return blocks


def braced_edges(points, faces, masses, mounts, edges, tolerance, orientation=()):
    points, masses = np.asarray(points, float), np.asarray(masses, float)
    count = len(points)
    if count < 3 or masses.shape != (count,) or np.any(masses <= 0) or not np.all(np.isfinite(masses)):
        raise ValueError('Stiff panel needs positive masses for at least three CAD points')
    if points.shape != (count, 3) or not np.all(np.isfinite(points)):
        raise ValueError('Invalid stiff panel coordinates')
    boundary = {tuple(sorted(pair)) for face in faces for pair in itertools.combinations(face, 2)}
    mounts = set(mounts)
    base = {tuple(sorted(pair)) for pair in edges}
    conflicts = [set() for _ in points]
    excluded = []
    for a, b in itertools.combinations(range(count), 2):
        length = float(np.linalg.norm(points[a]-points[b]))
        if length <= 1e-9:
            raise ValueError('Two stiff-panel nodes occupy the same location')
        if length < tolerance/10 and (a, b) not in boundary and a not in mounts and b not in mounts:
            conflicts[a].add(b)
            conflicts[b].add(a)
            base.discard((a, b))
            excluded.append(dict(nodes=[a,b], length_m=length))

    # Small panels use one stress block. A repeatable set of overlapping blocks
    # bounds the number of additional beams on large collision surfaces.
    stress = np.zeros((count, count))
    batches = 1 if count <= 32 else math.ceil(count/16)
    repeats = 1 if batches == 1 else 3
    ordering = np.lexsort(points.T[::-1])
    rng = np.random.default_rng(2025)
    for _ in range(repeats):
        order = ordering if batches == 1 else rng.permutation(ordering)
        for group in np.array_split(order,batches):
            blocks = _separated_blocks(group.tolist(), conflicts)
            for block in blocks:
                stress[np.ix_(block,block)] += _stress_block(points[block],masses[block]) / (repeats*len(blocks))
    stress *= (2*math.pi*300)**2

    # For pair stress w, k(1 - Lrest/Lcad) = w. The resulting initial tangent is
    # stress tensor I plus the ordinary axial columns weighted by (k - w).
    pairs = sorted(base.union((a,b) for a,b in itertools.combinations(range(count),2)
                              if abs(stress[a,b]) > 1e-8))
    pairs = np.asarray(pairs, int)
    a,b = pairs.T
    weight = -stress[a,b]
    stiffness = np.maximum(weight/.9, -weight)
    degree = np.bincount(np.asarray(sorted(base),int).ravel(),minlength=count)
    for i in mounts:
        degree[i] += 3
    capacity = masses*(2*math.pi*260)**2 / np.maximum(degree,1)
    for i,(a0,b0) in enumerate(pairs):
        if (a0,b0) in base:
            stiffness[i] = max(stiffness[i],min(capacity[a0],capacity[b0]))
    rest_ratio = 1 - weight/stiffness
    damping = stiffness*.00004
    # Rebuild the operator from the emitted pairs, including discarded roundoff.
    stress.fill(0)
    stress[a,b] = stress[b,a] = -weight
    np.fill_diagonal(stress,-stress.sum(axis=1))
    axial = axial_columns(points,pairs)[0]
    scale = np.sqrt(np.repeat(masses,3))
    columns = axial/scale[:,None]
    prestress = np.kron(stress,np.eye(3)) / scale[:,None] / scale[None,:]
    tangent = (columns*(stiffness-weight)) @ columns.T + prestress
    spectrum = eigvalsh(tangent)
    eig_tol = max(1e-8, 1e-9*spectrum[-1])
    rank = int(np.sum(spectrum>eig_tol))
    if rank != 3*count-6 or spectrum[0] < -eig_tol:
        raise ValueError('Stiff-panel axial truss has an unconstrained or unstable mode')
    dt = .0005
    step_limit = 2.8
    step_matrix = dt**2*tangent + (columns*(2*dt*damping))@columns.T
    if orientation:
        from frame_harness.torsion import columns as torsion_columns
        angular = torsion_columns(points,[row['nodes'] for row in orientation])/scale[:,None]
        weights = np.array([dt**2*row['spring']+2*dt*row['damp'] for row in orientation])
        step_matrix += (angular*weights)@angular.T
    maximum = float(eigvalsh(step_matrix,subset_by_index=[3*count-1,3*count-1])[0])
    factor = min(1.,step_limit/maximum)
    residual = float(np.linalg.norm(stress @ (points-points.mean(axis=0)), axis=1).max()*factor)
    force_scale = float(np.max(stiffness*np.linalg.norm(points[a]-points[b],axis=1))*factor)
    if residual > max(1e-8,force_scale*1e-6):
        raise ValueError('Stiff-panel internal prestress is out of balance in the CAD shape')
    review = dict(model='self-equilibrated axial truss',rank=rank,beams=len(pairs),torsionbars=len(orientation),
                  step_seconds=dt,step_limit=step_limit,final_step_eigenvalue=maximum*factor,
                  rest_force_residual_n=residual,precompression_min=float(rest_ratio.min()),
                  precompression_max=float(rest_ratio.max()),synthetic_braces_excluded=excluded)
    if orientation:
        review['orientation_restraints'] = [row|dict(spring=row['spring']*factor,damp=row['damp']*factor)
                                            for row in orientation]
    return pairs,stiffness*factor,damping*factor,rest_ratio,review


def packaged_equilibrium(part, manifest, trusses):
    """Audit the emitted native beam coefficients against the emitted coordinates."""
    from components import expand
    allocations=manifest['mass_allocations']
    owners={n:owner for owner in trusses for n in allocations[owner]}
    xyz={r[0]:np.asarray(r[1:4],float) for r,_ in expand(part['nodes']) if r[0] in owners}
    if xyz.keys()!=owners.keys():
        raise ValueError('The packaged stiff-panel node inventory differs from the CAD owners')
    forces={n:np.zeros(3) for n in owners}
    pairs={owner:set() for owner in trusses}
    largest={owner:0. for owner in trusses}
    for (a,b),o in expand(part['beams']):
        owner=owners.get(a)
        if owner is None or owner!=owners.get(b):continue
        pair=frozenset((a,b))
        if pair in pairs[owner] or o.get('breakGroup') or o.get('beamType','|NORMAL')!='|NORMAL':
            raise ValueError('Unexpected internal beam in packaged stiff panel '+owner)
        pairs[owner].add(pair)
        spring=o['beamSpring'];ratio=o.get('beamPrecompression',1.)
        delta=xyz[b]-xyz[a];span=float(np.linalg.norm(delta))
        if not (math.isfinite(spring) and spring>0 and math.isfinite(ratio) and ratio>0 and span>1e-9 and math.isfinite(span)):
            raise ValueError('Invalid internal beam in packaged stiff panel '+owner)
        force=spring*(1-ratio)*delta
        forces[a]+=force;forces[b]-=force
        largest[owner]=max(largest[owner],spring*span)
    results={}
    for owner,report in trusses.items():
        if len(pairs[owner])!=report['beams']:
            raise ValueError('The packaged stiff-panel beam inventory changed: '+owner)
        worst=max(allocations[owner],key=lambda n:np.linalg.norm(forces[n]))
        residual=float(np.linalg.norm(forces[worst]))
        if residual>max(1e-8,largest[owner]*1e-6):
            raise ValueError(f'Packaged stiff-panel internal beams exert {residual:.6g} N at rest on {worst}')
        results[owner]=dict(beams=len(pairs[owner]),maximum_node_resultant_n=residual)
    from frame_harness.torsion import angle
    angular={owner:{} for owner in trusses}
    for ids,options in expand(part.get('torsionbars',[])):
        owner=owners.get(ids[0])
        if owner is None or any(owners.get(node)!=owner for node in ids):continue
        key=tuple(ids)
        if key in angular[owner]:raise ValueError('Duplicate internal torsionbar in packaged stiff panel '+owner)
        angular[owner][key]=options
    for owner,report in trusses.items():
        expected=report.get('orientation_restraints',[])
        if set(angular[owner])!={tuple(bar['nodes']) for bar in expected}:
            raise ValueError('Packaged stiff-panel orientation restraints differ from generation: '+owner)
        mirror_energy=0.
        for bar in expected:
            ids=bar['nodes'];options=angular[owner][tuple(ids)]
            current=angle(np.array([xyz[n] for n in ids]))
            delta=current-bar['cad_angle_rad']
            if (abs(math.atan2(math.sin(delta),math.cos(delta)))>1e-6 or options.get('precompressionAngle',0.)
                    or any(not math.isclose(options.get(k,0.),bar[k],rel_tol=1e-8) for k in ('spring','damp'))
                    or options.get('spring2',bar['spring'])!=bar['spring'] or options.get('damp2',bar['damp'])!=bar['damp']
                    or options.get('strength',1e30)<1e30 or options.get('deform',1e30)<1e30 or options.get('breakGroup')):
                raise ValueError('Packaged stiff-panel signed angle or stiffness differs from its CAD restraint: '+owner)
            mirror_delta=math.atan2(math.sin(2*current),math.cos(2*current))
            mirror_energy+=.5*bar['spring']*mirror_delta**2
        if expected:
            results[owner].update(orientation_restraints=len(expected),reflected_shape_angular_energy_j=mirror_energy)
    return results
