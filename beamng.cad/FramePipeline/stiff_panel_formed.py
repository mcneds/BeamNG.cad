"""Preserve individual formed CAD sheets, their holes and exact authored bolt locations."""
import numpy as np

from frame_harness.calibration import fit_masses
from stiff_panel_mass import support
from stiff_panel_surface import Surface, boundary, reduce, rim_covers


def _insert(points, faces, xyz, tolerance=1e-7):
    """Embed one point in its containing triangle or both faces of a shared edge."""
    distances=np.linalg.norm(points-xyz,axis=1)
    nearest=int(np.argmin(distances))
    if distances[nearest]<=tolerance:
        return points,faces,nearest
    original=Surface(points,faces)
    face,p,squared=original.nearest(xyz)
    if squared>tolerance**2:
        return points,faces,None
    idx=len(points)
    edges=[tuple(edge) for edge in zip(faces[face],np.roll(faces[face],-1))]
    for a,b in edges:
        line=points[b]-points[a]
        t=np.clip((p-points[a])@line/(line@line),0,1)
        if np.linalg.norm(p-(points[a]+t*line))<=tolerance:
            made=[]
            for f in faces:
                if a in f and b in f:
                    start=int(np.flatnonzero(f==a)[0]);start=start if f[(start+1)%3]==b else (start+2)%3
                    i,j,k=np.roll(f,-start);made.extend(((i,idx,k),(idx,j,k)))
                else:made.append(f)
            return np.vstack((points,xyz)),np.asarray(made),idx
    a,b,c=faces[face]
    other=np.delete(faces,face,axis=0)
    return np.vstack((points,xyz)),np.vstack((other,[(a,b,idx),(b,c,idx),(c,a,idx)])),idx


def surface(meshes, anchors, moments, tolerance, thickness, compact=False):
    raw=[np.asarray(t,float) for _,t in meshes]
    anchor_pts=np.array([a['Position'] if isinstance(a,dict) else a for a in anchors],dtype=float).reshape(-1,3)
    patches=[];reports=[]
    seen=set();shared=set()
    for triangles in raw:
        keys=set(map(tuple,np.round(triangles.reshape(-1,3),10)))
        shared.update(seen & keys);seen.update(keys)
    for (record,_),triangles in zip(meshes,raw):
        vertices,ids=np.unique(triangles.reshape(-1,3),axis=0,return_inverse=True)
        faces=ids.reshape(-1,3)
        p,f,signature=reduce(vertices,faces,tolerance)
        original=Surface(vertices,faces)
        # Use an exact fastener as a nearby collision vertex when its body
        # still passes the same surface and boundary checks. Shared fold lines
        # retain their CAD vertices on both adjoining sheets.
        trial=p.copy();used=set()
        for xyz in anchor_pts if compact else ():
            if original.nearest(xyz)[2]>1e-14:continue
            distances=np.linalg.norm(p-xyz,axis=1);i=int(distances.argmin())
            if distances[i]<=tolerance and i not in used and tuple(np.round(p[i],10)) not in shared:
                trial[i]=xyz;used.add(i)
        if used:
            before=p[f];after=trial[f]
            normals=lambda t:np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
            if np.all(np.sum(normals(before)*normals(after),axis=1)>0):
                sig,rim=boundary(vertices,faces);trial_sig,trial_rim=boundary(trial,f)
                candidate=Surface(trial,f)
                if (sig==trial_sig and rim_covers(rim,trial_rim,tolerance) and rim_covers(trial_rim,rim,tolerance)
                    and original.covers(candidate,tolerance) and candidate.covers(original,tolerance)):
                    p=trial
        if not compact:
            weights=np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]),axis=1)
            _,centroid,_=Surface(p,f).nearest(np.average(triangles.mean(axis=1),axis=0,weights=weights))
            p,f,_=_insert(p,f,centroid)
        for xyz in anchor_pts:
            p,f,_=_insert(p,f,xyz)
        collider=Surface(p,f)
        def observed(source,target):
            tris=source.points[source.faces]
            samples=np.unique(np.concatenate((source.points,tris.mean(axis=1),((tris+np.roll(tris,1,axis=1))/2).reshape(-1,3))),axis=0)
            d=np.sqrt([target.nearest(v)[2] for v in samples]);return dict(max_m=float(max(d)),p95_m=float(np.percentile(d,95)))
        reports.append(dict(body=record['Id'],cad_faces=len(faces),collision_faces=len(f),
                            sampled_cad_to_collider=observed(original,collider),sampled_collider_to_cad=observed(collider,original),
                            boundary_loops=sum(s[1] for s in signature),topology=signature,bidirectional_bound_m=tolerance))
        patches.append((p,f))
    # Stitch exact geometric contacts only. Disjoint body patches continue to
    # collide independently; their common owner carries the internal bracing.
    points=np.concatenate([p for p,_ in patches]);faces=[];start=0
    for p,f in patches:
        faces.extend(f+start);start+=len(p)
    faces=np.array(faces)
    _,first,mapping=np.unique(np.round(points,10),axis=0,return_index=True,return_inverse=True)
    points=points[first];faces=mapping.ravel()[faces]
    mount_indices=[]
    for xyz in anchor_pts:
        dist=np.linalg.norm(points-xyz,axis=1);j=int(np.argmin(dist))
        if dist[j]<=1e-7:points[j]=xyz
        else:j=len(points);points=np.vstack((points,xyz))
        if j in mount_indices:raise ValueError('Two stiff-panel mounting references occupy the same point')
        mount_indices.append(j)
    masses,fit=fit_masses(points,*moments)
    collider_count=len(np.unique(faces))
    if not fit['accepted'] or fit['inertia_relative_error']>1e-6 or min(masses)<moments[0]/len(masses)*.1:
        points,masses,fit=support(points,moments,raw,thickness)
    review=dict(model='formed CAD midsurfaces',bodies=reports,collision_nodes=collider_count,
                collision_triangles=len(faces),mass_or_anchor_nodes=len(points)-collider_count,
                max_surface_tolerance_m=tolerance)
    return points,faces,mount_indices,masses,fit,review
