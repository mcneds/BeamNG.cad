"""Geometry checks for open, folded CAD collision surfaces."""
from functools import lru_cache

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import Delaunay, QhullError
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import reference, vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData, vtkStaticCellLocator
from vtkmodules.vtkFiltersCore import vtkDecimatePro


def triangulation(points, faces):
    xyz = vtkPoints()
    xyz.SetData(numpy_to_vtk(np.ascontiguousarray(points, dtype=float), deep=True))
    cells = vtkCellArray()
    cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0, 3*len(faces)+1, 3, dtype=np.int64),deep=True),
                  numpy_to_vtkIdTypeArray(np.ascontiguousarray(faces, dtype=np.int64).ravel(),deep=True))
    mesh = vtkPolyData()
    mesh.SetPoints(xyz)
    mesh.SetPolys(cells)
    return mesh


class Surface:
    def __init__(self, points, faces):
        self.points = np.asarray(points, dtype=float)
        self.faces = np.asarray(faces, dtype=int)
        self.mesh = triangulation(self.points, self.faces)
        self.locator = vtkStaticCellLocator()
        self.locator.SetDataSet(self.mesh)
        self.locator.BuildLocator()

    def nearest(self, p):
        closest = [0., 0., 0.]
        index, sub, squared = reference(0), reference(0), reference(0.)
        self.locator.FindClosestPoint(p, closest, index, sub, squared)
        return int(index), np.asarray(closest), float(squared)

    def covers(self, other, tolerance):
        # A triangle with all three corners within the convex tolerance tube
        # of one target triangle lies wholly in it. Subdivide to certify faces
        # spanning several target triangles. A budget overrun rejects the trial.
        limit = (tolerance*(1.-1e-8))**2
        nearest = lru_cache(maxsize=65536)(self.nearest)
        @lru_cache(maxsize=65536)
        def distance(cell, p):
            squared = reference(0.)
            self.mesh.GetCell(cell).EvaluatePosition(p, [0.]*3, reference(0), [0.]*3, squared, [0.]*3)
            return float(squared)
        stack = [(tuple(map(tuple, f)),0) for f in other.points[other.faces]]
        visits = 0
        while stack:
            tri, depth = stack.pop()
            visits += 1
            closest = [nearest(p) for p in tri]
            if any(d > limit for _,_,d in closest):
                return False
            if any(all(distance(cell,p) <= limit for p in tri) for cell in {i for i,_,_ in closest}):
                continue
            if depth >= 24 or visits > 150000:
                return False
            p = np.array(tri)
            i = int(np.argmax(np.linalg.norm(p - np.roll(p,-1,axis=0),axis=1)))
            a,b,c = tri[i],tri[(i+1)%3],tri[(i+2)%3]
            mid = tuple((np.array(a)+b)/2)
            stack.extend([((a,mid,c),depth+1),((mid,b,c),depth+1)])
        return True


def boundary(points, faces):
    edges = np.sort(faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
    edges, count = np.unique(edges,axis=0,return_counts=True)
    if np.any(count > 2):
        raise ValueError('CAD sheet contains a nonmanifold edge')
    rim = edges[count==1]
    if len(rim):
        nodes,degree = np.unique(rim,return_counts=True)
        if np.any(degree != 2):
            raise ValueError('CAD sheet boundary does not consist of closed loops')
    graph = coo_matrix((np.ones(len(edges)),edges.T),shape=(len(points),len(points)))
    _,cc = connected_components(graph,directed=False)
    signature = []
    for group in np.unique(cc):
        verts = np.flatnonzero(cc==group)
        component_edges = edges[cc[edges[:,0]]==group]
        component_faces = faces[cc[faces[:,0]]==group]
        r = rim[cc[rim[:,0]]==group]
        loops = 0
        if len(r):
            ids, inv = np.unique(r,return_inverse=True)
            loops = connected_components(coo_matrix((np.ones(len(r)),inv.reshape(-1,2).T),shape=(len(ids),len(ids))),directed=False,return_labels=False)
        signature.append((len(verts)-len(component_edges)+len(component_faces),int(loops)))
    return sorted(signature),points[rim]


def rim_covers(target, source, tolerance):
    """Continuous bound on the outline, independently from the surface bound."""
    if not len(target) or not len(source):
        return len(target)==len(source)
    delta=target[:,1]-target[:,0]
    squared=np.sum(delta**2,axis=1)
    limit=(tolerance*(1.-1e-8))**2
    @lru_cache(maxsize=8192)
    def near(p):
        u=np.clip(np.sum((p-target[:,0])*delta,axis=1)/squared,0.,1.)
        d=np.sum((target[:,0]+u[:,None]*delta-p)**2,axis=1)
        return set(np.flatnonzero(d<=limit))
    stack=[(tuple(a),tuple(b),0) for a,b in source]
    while stack:
        a,b,depth=stack.pop();first,last=near(a),near(b)
        if not first or not last:return False
        if first&last:continue
        if depth>=24:return False
        mid=tuple((np.asarray(a)+b)/2)
        stack.extend(((a,mid,depth+1),(mid,b,depth+1)))
    return True


def _in_loop(query, polygon):
    inside=np.zeros(len(query),dtype=bool)
    x,y=query.T
    for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
        if a[1]!=b[1]:
            inside ^= ((a[1]>y)!=(b[1]>y)) & (x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])
    return inside


def _height_surface(original, tolerance, max_edge=None):
    """Adaptively resample a CAD patch with a single-valued projection."""
    from stiff_panel_planar import _rings, _simplify
    points,faces=original.points,original.faces
    tris=points[faces];normals=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
    normals/=np.linalg.norm(normals,axis=1)[:,None]
    basis=np.linalg.svd(points-points.mean(axis=0),full_matrices=False)[2]
    candidates=np.vstack((basis,-basis,np.eye(3),-np.eye(3),normals.mean(axis=0)))
    candidates/=np.maximum(np.linalg.norm(candidates,axis=1)[:,None],1e-15)
    cosine=np.min(normals@candidates.T,axis=0);axis=candidates[np.argmax(cosine)]
    if max(cosine)<.15:return None
    e1=np.cross(axis,np.eye(3)[np.argmin(abs(axis))]);e1/=np.linalg.norm(e1)
    axes=np.array([e1,np.cross(axis,e1)])
    rings=[points[ring] for ring in _rings(faces)]
    selected=[];loops=[]
    for ring in rings:
        retained,_=_simplify(ring,tolerance*.35)
        # Retain all edges of tiny holes; the smallest hole in a CAD mesh can
        # be thinner than the chosen error bound and still matter to topology.
        if len(ring)<=6:retained=list(range(len(ring)))
        loops.append(list(range(len(selected),len(selected)+len(retained))))
        selected.extend(ring[retained])
    native=np.unique(np.concatenate((points,tris.mean(axis=1),((tris+np.roll(tris,1,axis=1))/2).reshape(-1,3))),axis=0)
    center=points.mean(axis=0)
    native_uv=(native-center)@axes.T
    sig,rim=boundary(points,faces)
    for iteration in range(min(180,len(points))):
        p=np.array(selected);uv=(p-center)@axes.T
        try:tri=Delaunay(uv)
        except QhullError:return None
        f=tri.simplices.copy();centroids=uv[f].mean(axis=1)
        inside=np.zeros(len(f),dtype=bool)
        for loop in loops:inside^=_in_loop(centroids,uv[loop])
        f=f[inside]
        edges={tuple(sorted(edge)) for face in f for edge in zip(face,np.roll(face,-1))}
        missing=next(((loop,i,a,b) for loop in loops for i,(a,b) in enumerate(zip(loop,np.roll(loop,-1))) if tuple(sorted((a,b))) not in edges),None)
        if missing:
            loop,i,a,b=missing
            if np.linalg.norm(p[a]-p[b])<tolerance*.02:return None
            loop.insert(i+1,len(selected));selected.append((p[a]+p[b])/2);continue
        if len(np.unique(f))!=len(p):return None
        try:trial_sig,trial_rim=boundary(p,f)
        except ValueError:return None
        if trial_sig!=sig:return None
        cells=tri.find_simplex(native_uv);ids=np.flatnonzero((cells>=0)&inside[np.maximum(cells,0)])
        local=tri.transform[cells[ids]]
        bary=np.einsum('nij,nj->ni',local[:,:2],native_uv[ids]-local[:,2]);weights=np.column_stack((bary,1-bary.sum(axis=1)))
        estimated=np.einsum('ij,ijk->ik',weights,p[tri.simplices[cells[ids]]]);errors=np.linalg.norm(estimated-native[ids],axis=1)
        if not len(errors):return None
        index=int(np.argmax(errors));worst=native[ids[index]];error=errors[index]
        forward=np.concatenate((p[f].mean(axis=1),((p[f]+np.roll(p[f],1,axis=1))/2).reshape(-1,3)))
        for v in forward:
            _,nearest,d2=original.nearest(v)
            if d2>error**2:error=np.sqrt(d2);worst=nearest
        if max_edge:
            length=np.linalg.norm(p[f]-np.roll(p[f],1,axis=1),axis=2);a,b=np.unravel_index(length.argmax(),length.shape)
            if length[a,b]>max_edge:
                _,worst,_=original.nearest((p[f[a,b]]+p[f[a,(b-1)%3]])/2);error=max(error,2*tolerance)
        if error<=tolerance*.85:
            candidate=Surface(p,f)
            if (rim_covers(rim,trial_rim,tolerance) and rim_covers(trial_rim,rim,tolerance)
                and original.covers(candidate,tolerance) and candidate.covers(original,tolerance)):
                return p,f,sig
        if np.min(np.linalg.norm(p-worst,axis=1))<1e-7:return None
        selected.append(worst)
    return None


def reduce(points, faces, tolerance, max_edge=None):
    original = Surface(points,faces)
    signature, rim = boundary(points,faces)
    if len(faces)>3:
        candidate=_height_surface(original,tolerance,max_edge)
        if candidate is not None and len(candidate[0])<len(points):return candidate
    # Each CAD body is certified separately, so an adjacent skin cannot hide
    # a missing edge, folded flange or opening on this body.
    for retain,keep_outline in ((r,k) for r in (.018,.035,.06,.1,.16,.25,.4,.65) for k in (False,True)):
        dec = vtkDecimatePro()
        dec.SetInputData(original.mesh)
        dec.PreserveTopologyOn()
        dec.SplittingOff()
        dec.SetBoundaryVertexDeletion(not keep_outline)
        dec.SetTargetReduction(1-retain)
        dec.Update()
        result=dec.GetOutput()
        if result.GetNumberOfPolys()<1 or result.GetNumberOfPoints()>=len(points):continue
        p=vtk_to_numpy(result.GetPoints().GetData()).copy()
        f=vtk_to_numpy(result.GetPolys().GetConnectivityArray()).copy().reshape(-1,3)
        try:trial_signature,trial_rim=boundary(p,f)
        except ValueError:continue
        if trial_signature!=signature:continue
        if max_edge and np.max(np.linalg.norm(p[f]-np.roll(p[f],1,axis=1),axis=2))>max_edge:continue
        if not rim_covers(rim,trial_rim,tolerance) or not rim_covers(trial_rim,rim,tolerance):continue
        candidate=Surface(p,f)
        if not original.covers(candidate,tolerance) or not candidate.covers(original,tolerance):continue
        return p,f,signature
    return points,faces,signature
