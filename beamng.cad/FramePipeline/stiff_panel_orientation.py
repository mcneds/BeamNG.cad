"""Signed native angle restraints for formed collision sheets."""
import itertools
import math

import numpy as np


def _arms(points, quads, minimum):
    a,b,c,d = np.moveaxis(points[quads],1,0)
    axis = c-b
    length = np.linalg.norm(axis,axis=1)
    axis = axis/np.maximum(length[:,None],1e-12)
    left,right = a-b,d-c
    first = np.sum(left*axis,axis=1)
    last = np.sum(right*axis,axis=1)
    u = left-axis*first[:,None]
    v = right-axis*last[:,None]
    lu,lv = np.linalg.norm(u,axis=1),np.linalg.norm(v,axis=1)
    # Keep appreciable perpendicular lever arms and a long pivot axis during
    # both the CAD configuration and passage through a flattened sheet.
    valid = ((length>=minimum)&(lu>=minimum)&(lv>=minimum)&
             (lu>=.75*np.linalg.norm(left,axis=1))&(lv>=.75*np.linalg.norm(right,axis=1)))
    return valid,axis,length,first,last,u,v,lu,lv


def restraints(points, masses, faces, tolerance):
    """Use real surface points. A reflected curved sheet must store angular energy."""
    surface = np.unique(faces)
    xyz = np.asarray(points)[surface]
    center = xyz.mean(axis=0)
    normal = np.linalg.svd(xyz-center,full_matrices=False)[2][-1]
    height = (xyz-center)@normal
    span = float(np.max(np.linalg.norm(xyz[:,None]-xyz,axis=2)))
    if len(xyz)<4 or np.ptp(height)<=max(2*tolerance,span*1e-5):
        return []

    # Bound the search on a large sheet while retaining its most prominent
    # positive and negative folds and the outline between them.
    if len(surface)>18:
        keep = [int(np.argmax(height)),int(np.argmin(height))]
        distance = np.minimum(*(np.linalg.norm(xyz-xyz[i],axis=1) for i in keep))
        while len(keep)<18:
            i = int(np.argmax(distance))
            keep.append(i)
            distance = np.minimum(distance,np.linalg.norm(xyz-xyz[i],axis=1))
        surface,xyz,height = surface[keep],xyz[keep],height[keep]
    quads = np.array([(a,b,c,d) for a,b,c,d in itertools.permutations(range(len(xyz)),4) if b<c],int)
    minimum = max(2*tolerance,.10*span)
    valid,axis,length,first,last,u,v,lu,lv = _arms(xyz,quads,minimum)
    valid &= _arms(xyz-height[:,None]*normal,quads,minimum)[0]
    angle = np.arctan2(np.sum(axis*np.cross(u,v),axis=1),np.sum(u*v,axis=1))
    separation = np.abs(np.arcsin(np.sin(angle)))
    valid &= separation>1e-5
    if not np.any(valid):
        raise ValueError('Formed panel has no well-conditioned signed angle across its CAD collision surface')
    ids = quads[valid]
    axis,u,v = axis[valid],u[valid],v[valid]
    ga = -np.cross(axis,u)/lu[valid,None]**2
    gd = np.cross(axis,v)/lv[valid,None]**2
    gc = -(first[valid]/length[valid])[:,None]*ga-(1+last[valid]/length[valid])[:,None]*gd
    gb = -ga-gc-gd
    vectors = np.zeros((len(ids),len(surface),3))
    vectors[np.arange(len(ids))[:,None],ids] = np.stack([ga,gb,gc,gd],axis=1)
    columns = (vectors/np.sqrt(masses[surface])[None,:,None]).reshape(len(ids),-1)
    cost = np.linalg.norm(columns,axis=1)
    columns /= cost[:,None]
    # For a given native frequency budget, this maximizes work to reach the
    # nearer coplanar state. Independent directions avoid duplicating bars.
    scores = (separation[valid]/cost)**2
    remaining = np.ones(len(ids))
    selected = []
    for _ in range(min(6,len(ids))):
        pick = int(np.argmax(scores*remaining))
        if remaining[pick]<.10:
            break
        spring = (2*math.pi*210/cost[pick])**2
        selected.append(dict(nodes=surface[ids[pick]].tolist(),spring=float(spring),
                             damp=float(spring*.00004),cad_angle_rad=float(angle[valid][pick])))
        alignment = np.abs(columns@columns[pick])
        remaining *= np.maximum(0.,1-alignment**2)
        remaining[pick] = 0
    return selected
