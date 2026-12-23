"""Provisional thin-plate bending across neighboring collision triangles."""
import math
import numpy as np
from scipy.linalg import eigh
from frame_harness.projection import axial_columns
from rigid_bracing import gradient


def hinges(points,faces,masses,rigidity,damping_ratio=.15):
    adjacent={}
    for face in faces:
        a,b,c=map(int,face)
        for opposite,edge in ((a,(b,c)),(b,(c,a)),(c,(a,b))):
            adjacent.setdefault(tuple(sorted(edge)),[]).append(opposite)
    result=[]
    for (b,c),opposite in sorted(adjacent.items()):
        if len(opposite)>2:raise ValueError('Panel has a nonmanifold bending edge')
        if len(opposite)!=2:continue
        a,d=opposite;ids=[a,b,c,d];xyz=points[ids];edge=xyz[2]-xyz[1];length=np.linalg.norm(edge)
        heights=[np.linalg.norm(np.cross(xyz[i]-xyz[1],edge))/length for i in (0,3)]
        if min(heights)<1e-8:raise ValueError('Degenerate panel bending triangle')
        spring=rigidity*length/(sum(heights)/3)
        g=gradient(xyz);inverse_inertia=float(np.sum(g*g/np.asarray(masses)[ids,None]))
        damping=2*damping_ratio*math.sqrt(spring/inverse_inertia)
        result.append((ids,dict(spring=float(spring),damp=float(damping),deform=1e30,strength=1e30)))
    return result


def _largest(matrix, metric=None):
    last=len(matrix)-1
    return float(eigh(matrix,b=metric,subset_by_index=(last,last),eigvals_only=True,check_finite=False)[0])


def screen(points,masses,edges,springs,damping,torsions,limit=2.5):
    columns,_,_=axial_columns(points,edges)
    extra=np.zeros((3*len(points),len(torsions)))
    for col,(ids,_) in enumerate(torsions):
        for index,g in zip(ids,gradient(points[ids])):extra[index*3:index*3+3,col]=g
    root_mass=np.sqrt(np.repeat(masses,3))[:,None]
    axial=columns/root_mass
    angular=extra/root_mass
    angular_springs=np.array([options['spring'] for _,options in torsions])
    angular_damping=np.array([options['damp'] for _,options in torsions])
    dt=.0005
    axial_stiffness=(axial*(dt*dt*springs))@axial.T
    axial_damping=(axial*(2*dt*damping))@axial.T
    axial_step=axial_stiffness+axial_damping
    angular_weights=dt*dt*angular_springs+2*dt*angular_damping
    angular_step=(angular*angular_weights)@angular.T
    requested=_largest(axial_step+angular_step)
    axial_largest=_largest(axial_step)
    axial_scale=damping_scale=1.
    angular_scales=np.ones(len(torsions))
    isolated=angular_weights*np.sum(angular*angular,axis=0)
    final=requested
    if requested>limit:
        # Leave roundoff margin at the numeric limit. The half-budget reserves
        # room for bending only when the panel actually has angular terms.
        ceiling=limit*(1.-32*np.finfo(float).eps)
        has_bending=np.any(isolated>0.)
        axial_limit=ceiling/2 if has_bending else ceiling
        stiffness_step=_largest(axial_stiffness)
        axial_scale=min(1.,axial_limit/max(stiffness_step,axial_limit))
        damping_budget=max(0.,axial_limit-stiffness_step*axial_scale)
        damping_step=_largest(axial_damping)
        damping_scale=min(1.,damping_budget/damping_step) if damping_step else 1.
        axial_step=axial_stiffness*axial_scale+axial_damping*damping_scale

        # A single near-collinear hinge must not set an entire plate's axial
        # stiffness. First bound each angular row, then its coupled tangent.
        np.divide(ceiling,isolated,out=angular_scales,where=isolated>ceiling)
        angular_step=(angular*(angular_weights*angular_scales))@angular.T
        if has_bending:
            spare=ceiling*np.eye(len(axial_step))-axial_step
            factor=1./max(1.,_largest(angular_step,spare))
            angular_scales*=factor
            angular_step*=factor
        final=_largest(axial_step+angular_step)
        for (_,options),scale in zip(torsions,angular_scales):
            options['spring']*=float(scale)
            options['damp']*=float(scale)
    stiffness=(axial*(springs*axial_scale))@axial.T+(angular*(angular_springs*angular_scales))@angular.T
    min_retention=float(np.min(angular_scales,initial=1.))
    return springs*axial_scale,damping*damping_scale,dict(
        step_seconds=dt,requested_step_eigenvalue=requested,final_step_eigenvalue=final,
        retention=min(axial_scale,damping_scale,min_retention),axial_retention=axial_scale,
        axial_damping_retention=damping_scale,axial_step_eigenvalue=axial_largest,
        minimum_hinge_retention=min_retention,median_hinge_retention=float(np.median(angular_scales)) if torsions else 1.,
        isolated_hinge_caps=int(np.count_nonzero(isolated>limit)),
        highest_linear_frequency_hz=float(np.sqrt(_largest(stiffness))/(2*np.pi)))
