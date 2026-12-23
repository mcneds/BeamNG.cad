"""Linear plane-stress sheet contribution to the tubular-frame reference."""
from collections import defaultdict

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu


def stiffness(uv, triangles, young, poisson, thickness):
    """Constant-strain triangle assembly with two translations per sheet node."""
    uv, triangles = np.asarray(uv), np.asarray(triangles)
    p, q, r = np.moveaxis(uv[triangles], 1, 0)
    twice_area = (q[:, 0]-p[:, 0])*(r[:, 1]-p[:, 1])-(q[:, 1]-p[:, 1])*(r[:, 0]-p[:, 0])
    if np.any(abs(twice_area) <= 1e-14):
        raise ValueError('Degenerate membrane triangle')
    dx = np.column_stack((q[:, 1]-r[:, 1], r[:, 1]-p[:, 1], p[:, 1]-q[:, 1])) / twice_area[:, None]
    dy = np.column_stack((r[:, 0]-q[:, 0], p[:, 0]-r[:, 0], q[:, 0]-p[:, 0])) / twice_area[:, None]
    strain = np.zeros((len(triangles), 3, 6))
    strain[:, 0, ::2] = strain[:, 2, 1::2] = dx
    strain[:, 1, 1::2] = strain[:, 2, ::2] = dy
    elastic = young/(1-poisson**2)*np.array([[1, poisson, 0], [poisson, 1, 0], [0, 0, (1-poisson)/2]])
    local = (strain.transpose(0, 2, 1) @ elastic @ strain)*(abs(twice_area)*thickness/2)[:, None, None]
    dofs = np.stack((2*triangles, 2*triangles+1), axis=2).reshape(-1, 6)
    return coo_matrix((local.ravel(), (np.repeat(dofs, 6, axis=1).ravel(), np.tile(dofs, (1, 6)).ravel())),
                      shape=(2*len(uv), 2*len(uv))).tocsc()


def tube_mapping(point, elements, positions, axes, return_station=False):
    def station(element):
        a, b = positions[[element['a'], element['b']]]
        delta = b-a
        fraction = np.clip((point-a) @ delta/(delta @ delta), 0, 1)
        offset = point-(a+fraction*delta)
        return offset @ offset, fraction, offset

    element = min(elements, key=lambda e: station(e)[0])
    _, fraction, offset = station(element)
    # Cross-section translations include the rigid offset from the tube axis
    # to the sheet midplane. This preserves a common rigid-body motion.
    twist = np.cross(np.eye(3), offset).T
    section = axes @ np.column_stack((np.eye(3), twist))
    dofs, mapping = element['dofs'], np.column_stack(((1-fraction)*section, fraction*section))
    return (dofs, mapping, fraction) if return_station else (dofs, mapping)


def add_panels(frame, panels, materials, observe_panel=None):
    by_member = defaultdict(list)
    for element in frame['elements']:
        by_member[element['member']].append(element)
    for panel in panels:
        contacts = defaultdict(set)
        for a, b, member in panel['spans']:
            if member not in by_member:
                raise ValueError(panel['name']+': contacted frame body has no supported tube reference')
            contacts[a].add(member)
            contacts[b].add(member)
        points = np.asarray(panel['xyz'])
        material = materials[panel['body']]
        properties = material['young_pa'], material['poisson'], panel['thickness_m']
        if panel.get('reference_model') == 'mitc3plus_faceted':
            from . import shell
            k = shell.stiffness(points, panel['faces'], *properties)
            mapping_at = shell.tube_mapping
            stride = 6
        else:
            k = stiffness(panel['uv'], panel['faces'], *properties)
            axes = np.asarray(panel['axes'])
            def mapping_at(point, elements, positions):
                return tube_mapping(point, elements, positions, axes)
            stride = 2
        mappings = [mapping_at(points[i], [e for member in sorted(contacts[i]) for e in by_member[member]], frame['positions'])
                    for i in sorted(contacts)]
        tube_dofs = np.unique(np.concatenate([dofs for dofs, _ in mappings]))
        ties = np.zeros((stride*len(mappings), len(tube_dofs)))
        for i, (dofs, mapping) in enumerate(mappings):
            for j, dof in enumerate(dofs):
                ties[stride*i:stride*(i+1), np.searchsorted(tube_dofs, dof)] += mapping[:, j]
        tied = np.array([stride*i+j for i in sorted(contacts) for j in range(stride)])
        free = np.setdiff1d(np.arange(k.shape[0]), tied)
        condensed = ties.T @ (k[tied, :][:, tied] @ ties)
        solution = None
        if len(free):
            coupling = k[free, :][:, tied] @ ties
            try:
                solution = splu(k[free, :][:, free]).solve(coupling)
            except RuntimeError as error:
                raise ValueError(panel['name']+': sheet contains a region without structural weld support') from error
            condensed -= coupling.T @ solution
        frame['matrix'][np.ix_(tube_dofs, tube_dofs)] += (condensed+condensed.T)/2
        if observe_panel is not None:
            observe_panel(panel, properties, k, stride, tube_dofs, tied, ties, free, solution)
    frame['welded_panels'] = len(panels)
