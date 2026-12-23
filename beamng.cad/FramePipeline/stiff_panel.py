"""Explicit stiff, collision-bearing detachable sheet whose mass comes only from CAD."""
import math

import numpy as np

from rigid_visuals import render
from stiff_panel_braces import braced_edges
from stiff_panel_orientation import restraints


def structural_edges(points, masses, faces, mounts):
    """Surface edges plus mass-aware internal braces in independent directions."""
    edges={tuple(sorted(pair)) for f in faces for pair in zip(f,np.roll(f,-1))}
    neighbors=[set() for _ in points]
    for a,b in edges:
        neighbors[a].add(b);neighbors[b].add(a)
    delta=points[:,None]-points[None,:]
    length=np.linalg.norm(delta,axis=2);np.fill_diagonal(length,1.)
    if length.min()<=1e-9:raise ValueError('Two stiff-panel nodes occupy the same location')
    directions=delta/length[:,:,None]
    support=set(mounts)
    for _ in range(3):
        for i in sorted(range(len(points)),key=lambda n:(n in support,len(neighbors[n]),n)):
            known=sorted(neighbors[i])
            if i in support and len(known)>=7:continue
            u=directions[i,known];weight=np.sqrt(np.minimum(masses[i],masses[known])/masses[i])
            info=np.eye(3)*.05+(u.T*weight)@u
            scores=np.einsum('ni,ij,nj->n',directions[i],np.linalg.inv(info),directions[i])
            scores*=np.sqrt(np.minimum(masses[i],masses)/masses[i])
            for j in support:scores[j]*=1.4
            scores[i]=-1;scores[known]=-1;j=int(np.argmax(scores))
            if scores[j]<=0:continue
            edges.add(tuple(sorted((i,j))));neighbors[i].add(j);neighbors[j].add(i)
    return np.array(sorted(edges))


def generate(component, anchors, folder, meshes, moments, contributions):
    from components import write,write_off
    from prepare_frame import write_dae
    from stiff_panel_planar import surface as planar_surface
    owner=component['Id']
    if any(record.get('BodyKind')!='surface' for record,_ in meshes):
        raise ValueError('Stiff panel requires CAD surface bodies')
    anchors=sorted(anchors,key=lambda a:a['Id'])
    if any(a.get('Status')!='resolved' for a in anchors):raise ValueError('Stiff-panel mounting reference needs repair')
    triangles=np.concatenate([t for _,t in meshes])
    thickness=float(component.get('Thickness') or 0.)
    if not math.isfinite(thickness) or thickness<=0:
        raise ValueError('Stiff panel requires a positive physical thickness')
    vertices=np.unique(triangles.reshape(-1,3),axis=0)
    center=vertices.mean(axis=0);basis=np.linalg.svd(vertices-center,full_matrices=False)[2]
    span=np.linalg.norm(np.ptp(vertices,axis=0))
    # A stiff sheet keeps its full CAD skin. The independently colliding
    # outline can omit fillets within this distance; bolt coordinates stay exact.
    coarse_tolerance=min(.015,.03*span)
    flat=np.ptp((vertices-center)@basis[-1])<=1e-6
    result=None
    if flat:
        try:result=planar_surface(triangles,anchors,moments,max(min(.001,thickness/2),coarse_tolerance))
        except ValueError:
            # Off-plane bolts and disconnected outlines remain at their CAD
            # coordinates in the per-body construction below.
            pass
    if result is None:
        from stiff_panel_formed import surface as formed_surface
        tolerance=min(.003,max(.0001,thickness/2,.0035*span))
        result=formed_surface(meshes,anchors,moments,tolerance,thickness)
        if coarse_tolerance>tolerance:
            try:trial=formed_surface(meshes,anchors,moments,coarse_tolerance,thickness,compact=True)
            except (ValueError,np.linalg.LinAlgError) as error:
                result[5]['compact_trial_rejected']=str(error)
            else:
                if len(trial[0])<len(result[0]) and min(trial[3])>=min(result[3]):
                    trial[5]['fine_trial_nodes']=len(result[0]);result=trial
    points,faces,mounts,masses,fit,review=result
    edges=structural_edges(points,masses,faces,mounts)
    tolerance=review.get('max_surface_tolerance_m',review.get('max_outline_tolerance_m',0.))
    orientation=restraints(points,masses,faces,tolerance)
    edges,springs,damping,rest_ratios,mechanics=braced_edges(points,faces,masses,mounts,edges,tolerance,orientation)
    names=[owner+'_n'+str(i) for i in range(len(points))]
    for i,a in zip(mounts,anchors):names[i]=owner+'_mount_'+a['Id']
    group=owner+'_structure';collision=set(faces.ravel())
    part=dict(information=dict(name=component['Name'],authors='BeamNG CAD'),slotType=owner,
              nodes=[['id','posX','posY','posZ']],beams=[['id1:','id2:']],
              triangles=[['id1:','id2:','id3:']],torsionbars=[['id1:','id2:','id3:','id4:']])
    for i,(name,p,mass) in enumerate(zip(names,points,masses)):
        part['nodes'].append([name,*p.tolist(),dict(nodeWeight=float(mass),collision=i in collision,selfCollision=False,group=[group],nodeMaterial='|NM_METAL')])
    for (i,j),k,c,ratio in zip(edges,springs,damping,rest_ratios):
        part['beams'].append([names[i],names[j],dict(beamSpring=float(k),beamDamp=float(c),beamDeform=1e30,
                                                     beamStrength=1e30,beamPrecompression=float(ratio),beamPrecompressionTime=0,breakGroup='')])
    for bar in mechanics.get('orientation_restraints',[]):
        bar['nodes']=[names[i] for i in bar['nodes']]
        # BeamNG takes its rest angle from these four spawn positions. An
        # explicit precompressionAngle here would preload the reviewed shape.
        part['torsionbars'].append([*bar['nodes'],dict(spring=bar['spring'],damp=bar['damp'],deform=1e30,strength=1e30)])
    part['triangles'].extend([[names[i] for i in face] for face in faces])
    allocation={name:float(mass) for name,mass in zip(names,masses)}
    visuals,binding=render(owner,part,{owner:allocation},meshes,[record['Id'] for record,_ in meshes])
    write_dae(folder/'component.dae',visuals)
    write_off(folder/'preview.off',points,faces.tolist()+edges.tolist())
    report=dict(settings=dict(method='stiff_panel',collision=review),mass=fit,mass_contributions=contributions,
                nodes=len(points),beams=len(edges),rank=mechanics['rank'],collision_triangles=len(faces),
                bending=mechanics,render_as_rigid_prop=True,rigid_render=binding,qualification='provisional',
                contact_material=dict(nodeMaterial='|NM_METAL',source='Existing generic component contact class; independent of CAD material, density and appearance.'),
                limitations=['The CAD skin follows three panel nodes. Collision uses a separate numerically braced sheet. Stiffness and the generic contact class are provisional. Authored mount strengths determine release.'])
    write(folder/'component.jbeam',{owner:part});write(folder/'report.json',report)
    return part,report
