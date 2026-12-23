"""Aspect repair for generated interior samples of a planar collision mesh."""
from collections import Counter

import numpy as np
from scipy.spatial import Delaunay,QhullError


def _edge_counts(faces):
    return Counter(tuple(sorted((face[i],face[(i+1)%3]))) for face in faces for i in range(3))


def _quality(points, faces):
    p=points[np.asarray(faces)]
    lengths=np.linalg.norm(p-np.roll(p,1,axis=1),axis=2)
    u=p[:,1]-p[:,0];v=p[:,2]-p[:,0]
    area2=np.abs(u[:,0]*v[:,1]-u[:,1]*v[:,0])
    altitude=area2/lengths.max(axis=1)
    sine=area2[:,None]/(lengths*np.roll(lengths,1,axis=1))
    angle=np.degrees(np.arcsin(sine.clip(0.,1.))).min(axis=1)
    return float(altitude.min()),float(angle.min())


def improve(points, faces, protected, covered_triangle):
    """Leave retained domain edges and anchors alone while improving poor vertex stars."""
    faces=np.asarray(faces,dtype=int)
    original=faces
    boundary={e for e,count in _edge_counts(faces).items() if count==1}
    blocked=set(protected)|{node for edge in boundary for node in edge}
    removed=[]
    start=_quality(points,faces)
    # Most grids need no changes. A handful of targeted removals handles narrow
    # CAD edges without turning the generator into a general mesh optimizer.
    for _ in range(min(len(points)//5,8)):
        best=None
        for node in sorted(set(faces.ravel())-blocked-set(removed)):
            incident=np.any(faces==node,axis=1)
            star=faces[incident]
            altitude,angle=_quality(points,star)
            if angle>=5.:continue
            neighbors=sorted(set(star.ravel())-{node})
            xyz=points[neighbors]
            try:
                patches=Delaunay(xyz).simplices
            except QhullError:
                continue
            previous=points[star]
            patches=np.asarray([p for p in patches if covered_triangle(xyz[p],previous)],dtype=int)
            if not len(patches):continue
            replacement=np.asarray(neighbors)[patches]
            old_edges={e for e,count in _edge_counts(star).items() if count==1}
            new_edges={e for e,count in _edge_counts(replacement).items() if count==1}
            if old_edges!=new_edges or not all(covered_triangle(t,points[replacement]) for t in previous):continue
            new_altitude,new_angle=_quality(points,replacement)
            if new_altitude<altitude or new_angle<angle*1.25:continue
            gain=new_angle/angle
            if best is None or gain>best[0]:
                best=gain,node,np.vstack((faces[~incident],replacement))
        if best is None:break
        _,node,faces=best
        removed.append(node)
    if not removed:return points,original,{}
    after={e for e,count in _edge_counts(faces).items() if count==1}
    if after!=boundary:raise ValueError('Panel aspect repair changed a retained boundary edge')
    finish=_quality(points,faces)
    keep=~np.isin(np.arange(len(points)),removed)
    remap=np.cumsum(keep)-1
    return points[keep],remap[faces],dict(
        removed_interior_samples=len(removed),
        original_min_altitude_m=start[0],final_min_altitude_m=finish[0],
        original_min_angle_degrees=start[1],final_min_angle_degrees=finish[1],
        retained_boundary_edges=len(boundary))
