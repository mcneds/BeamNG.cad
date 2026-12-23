"""Reviewable panel fastener proposals. Never modifies the input project."""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
from collections import Counter,defaultdict
import numpy as np
import components as c
from component_representation import visual
from driveline import SHAFT_ROLE


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()


_TRIANGLE_HASH_PREFIX='triangles-v1:'
_SAVED_SITE_TOLERANCE_M = 1e-5


def sorted_facets(triangles, *, preserve_winding=False):
    points=np.array(triangles,dtype='<f4',copy=True)
    points[points==0]=0
    vertex_order=np.lexsort((points[:,:,2],points[:,:,1],points[:,:,0]),axis=1)
    if preserve_winding:
        vertex_order=(vertex_order[:,:1]+np.arange(3))%3
    facets=np.take_along_axis(points,vertex_order[:,:,None],axis=1).reshape(-1,9)
    return facets[np.lexsort(facets[:,::-1].T)]


def mount_geometry_hash(meshes):
    hashes={}
    for record,triangles in meshes:
        # CAD tessellation can change face order, vertex order and signed zero.
        hashes[record['Id']]=hashlib.sha256(sorted_facets(triangles).tobytes()).hexdigest()
    return _TRIANGLE_HASH_PREFIX+digest(hashes)


def geometry_hash(component,*,triangles=False):
    if triangles:
        return mount_geometry_hash(read_mount_meshes(component))
    root=Path(component['GeometryDirectory']);data=json.loads((root/'geometry.json').read_text(encoding='utf-8-sig'))
    hashes={}
    for name in ['geometry.json']+[m['File'] for m in data['Meshes']]:
        path=(root/name).resolve()
        if path.parent!=root.resolve():raise ValueError('Geometry path escapes component')
        hashes[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    return digest(hashes)


def read_mount_meshes(component):
    root=Path(component['GeometryDirectory']).resolve()
    data=json.loads((root/'geometry.json').read_text(encoding='utf-8-sig'))
    meshes=[]
    for record in data['Meshes']:
        path=(root/record['File']).resolve()
        if path.parent!=root:raise ValueError('Geometry path escapes component')
        meshes.append((record,np.asarray(c.read_stl(path,'X-ZY'))))
    if not meshes:raise ValueError('Component has no bodies')
    return meshes


def geometry_hash_matches(component,expected,cache):
    use_triangles=(expected or '').startswith(_TRIANGLE_HASH_PREFIX)
    key=(component['GeometryDirectory'],use_triangles)
    if key not in cache:cache[key]=geometry_hash(component,triangles=use_triangles)
    return expected==cache[key]


def saved_site_vector(value):
    try:
        point = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    return point if point.shape == (3,) and np.isfinite(point).all() else None


def saved_site_meshes(owner, cache):
    key = ('auto-connect-site-meshes', owner.get('GeometryDirectory'))
    if key not in cache:
        cache[key] = read_mount_meshes(owner)
    meshes = cache[key]
    assigned = owner.get('BodyIds')
    if assigned is not None and set(assigned) != {record['Id'] for record, _ in meshes}:
        raise ValueError('The export differs from the current body assignment.')
    return meshes


def panel_contact_bodies(meshes, point, tolerance):
    from frame_harness.cad import Body
    from frame_harness.calibration import surface_distances

    contacts = []
    for record, triangles in meshes:
        vertices = triangles.reshape(-1, 3)
        if not np.all((point >= vertices.min(axis=0)-tolerance) & (point <= vertices.max(axis=0)+tolerance)):
            continue
        body = Body(record['Id'], vertices, np.arange(len(vertices)).reshape(-1, 3))
        if surface_distances(point[None, :], body)[0] <= tolerance:
            contacts.append(' / '.join(filter(None, (record.get('Component'), record.get('Body')))) or body.name)
    return contacts


def validate_saved_connection(connection, parent_anchor, child_anchor, owners, cache):
    """Check the saved Auto-connect locations without regenerating a fastener."""
    parent, child = owners[parent_anchor['ComponentId']], owners[child_anchor['ComponentId']]
    endpoints = (('parent', parent, parent_anchor), ('panel', child, child_anchor))

    def reject(side, owner, reason):
        raise ValueError(f"{connection['Name']}: Auto-connect mounting geometry changed at the {side} "
                         f"({owner['Name']}). {reason} Review this fastener in Auto-connect.")

    changed = []
    for side, owner, anchor in endpoints:
        if anchor.get('GeneratedSource') != 'auto_connect':
            continue
        try:
            matches = geometry_hash_matches(owner, anchor.get('GeometryHash'), cache)
        except (OSError, ValueError, KeyError, TypeError) as error:
            reject(side, owner, f'Cannot read the current CAD export. {error}')
        if not matches:
            changed.append((side, owner))
    if not changed:
        return
    if connection.get('GeneratedSource') != 'auto_connect' or any(
            a.get('GeneratedSource') != 'auto_connect' or not (a.get('GeometryHash') or '').startswith(_TRIANGLE_HASH_PREFIX)
            for a in (parent_anchor, child_anchor)):
        reject(*changed[0], 'The saved fastener does not have a complete geometry record.')

    tolerance = _SAVED_SITE_TOLERANCE_M
    point = saved_site_vector(child_anchor.get('Position'))
    parent_point = saved_site_vector(parent_anchor.get('Position'))
    normal = saved_site_vector(connection.get('Normal'))
    if point is None or parent_point is None or np.linalg.norm(parent_point-point) > tolerance:
        reject('panel', child, 'The saved parent and panel points no longer coincide.')
    if normal is None or not np.isclose(np.linalg.norm(normal), 1., atol=1e-6, rtol=0.):
        reject('parent', parent, 'The saved direction toward the support is unavailable.')

    try:
        body_matches = panel_contact_bodies(saved_site_meshes(child, cache), point, tolerance)
    except (OSError, ValueError, KeyError, TypeError) as error:
        reject('panel', child, f'Cannot verify the saved panel point. {error}')
    if len(body_matches) != 1:
        reason = ('The saved point touches multiple assigned bodies: '+', '.join(body_matches)+'.' if body_matches else
                  'The saved point no longer touches an assigned panel body.')
        reject('panel', child, reason)

    reported_support = connection.get('SupportPosition')
    if reported_support is None:
        # An untouched generated row with no hit records the original explicit
        # approval to use offset frame locators. Never infer a hit for that row.
        intact = (connection.get('Template') == 'breakable_fastener' and not connection.get('UserEdited')
                  and connection.get('GeneratedHash') == connection_hash(connection))
        if intact and (parent.get('Template') == 'calibrated_frame' or parent.get('MvpRole') == 'frame'):
            return
        reject('parent', parent, 'The saved fastener has no verified CAD support or unchanged approval to use frame locators.')

    support = saved_site_vector(reported_support)
    direction = normal/np.linalg.norm(normal)
    if support is None:
        reject('parent', parent, 'The saved point on the support is unavailable.')
    delta = support-point
    distance = float(delta @ direction)
    if distance < -tolerance or np.linalg.norm(delta-distance*direction) > tolerance:
        reject('parent', parent, 'The saved support point no longer lies in the saved bolt direction.')
    try:
        key = ('auto-connect-site-triangles', parent.get('GeometryDirectory'))
        parent_meshes = saved_site_meshes(parent, cache)
        if key not in cache:
            cache[key] = np.concatenate([triangles for _, triangles in parent_meshes])
        hit = ray_hit(point, direction, cache[key], max(0., distance)+tolerance)
    except (OSError, ValueError, KeyError, TypeError) as error:
        reject('parent', parent, f'Cannot verify the saved support. {error}')
    if hit is None or np.linalg.norm(hit[1]-support) > tolerance:
        reject('parent', parent, 'The saved bolt no longer hits the same place on its support.')


def moving_role(role):
    return any(role.endswith(s) for s in ('wishbone','upright','trailing_arm','radius_rod','toe_link','tie_rod','wheel','halfshaft','spring_damper')) or role in ('front_propshaft','cvt_output_shaft',SHAFT_ROLE,'steering_rack','steering_wheel')


def panel_component(component):
    return component['Template']=='panel' or (component.get('MvpRole') or '').startswith('panel')


def structural_supports(project,frame,candidates,anchors):
    from attachment_contract import resolve
    mounts=defaultdict(list)
    for connection in project.get('Connections',[]):
        if connection.get('Template')!='fixed':continue
        parent=anchors.get(connection['AnchorA'],{}).get('ComponentId')
        child=anchors.get(connection['AnchorB'],{}).get('ComponentId')
        if child not in candidates or (parent!=frame and parent not in candidates):continue
        try:
            mount,=resolve(dict(project,Connections=[connection]))
        except (ValueError,OSError):continue
        mounts[child].append(mount)
    supported={frame}
    while True:
        added=set()
        for child in candidates-supported:
            points=np.array([m['position'] for m in mounts[child] if m['parent'] in supported])
            if len(points)>=3 and np.linalg.matrix_rank(points-points[0],tol=1e-8)>=2:
                added.add(child)
        if not added:return supported
        supported.update(added)


def merge_rounded_corners(boundary):
    """Replace tessellated circular runs with a single point on each bend."""
    size=len(boundary)
    if size<4:return boundary
    before=np.roll(boundary,1,axis=0)-boundary
    after=np.roll(boundary,-1,axis=0)-boundary
    a2=np.einsum('ij,ij->i',before,before);b2=np.einsum('ij,ij->i',after,after)
    det=before[:,0]*after[:,1]-before[:,1]*after[:,0]
    dot=np.einsum('ij,ij->i',before,after)
    turns=np.arctan2(-det,-dot)
    curved=(np.abs(turns)>=np.deg2rad(.5))&(np.abs(turns)<=np.deg2rad(60))&(np.abs(det)>1e-12)
    center_offset=np.zeros_like(boundary)
    center_offset[curved]=np.column_stack((a2*after[:,1]-b2*before[:,1],b2*before[:,0]-a2*after[:,0]))[curved]/(2*det[curved,None])
    center=boundary+center_offset
    radius=np.linalg.norm(center_offset,axis=1)
    # Matching circles on adjacent triples separate a radius from a long
    # tangent edge or a separate corner, even if both turns have the same sign.
    distance=np.linalg.norm(center-np.roll(center,-1,axis=0),axis=1)
    gradual=curved&(np.abs(turns)<=np.deg2rad(35))
    joined=gradual&np.roll(gradual,-1)&(turns*np.roll(turns,-1)>0)&(distance<=.08*np.minimum(radius,np.roll(radius,-1)))

    def sample(path,fractions):
        arc=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(path,axis=0),axis=1))]
        lengths=arc[-1]*np.asarray(fractions)
        return np.column_stack([np.interp(lengths,arc,axis) for axis in path.T])

    if joined.all():
        return sample(np.vstack((boundary,boundary[:1])),[0.,.25,.5,.75])
    omitted=set();midpoints={}
    for start in np.flatnonzero(joined&~np.roll(joined,1)):
        end=start+1
        while joined[end%size]:end+=1
        ids=np.arange(start-1,end+2)%size
        omitted.update(ids)
        midpoints[start]=sample(boundary[ids],[.5])[0]
    # With only two chords, accept a circle only if both straight edges
    # outside the triple meet it tangentially.
    for i in np.flatnonzero(curved&~joined&~np.roll(joined,1)):
        ids=[(i-1)%size,i,(i+1)%size]
        if omitted.intersection(ids):continue
        incoming=before[ids[0]];outgoing=after[ids[-1]]
        tangency=np.sin(np.deg2rad(5))*radius[i]
        if (abs((before[i]-center_offset[i])@incoming)<=tangency*np.linalg.norm(incoming) and
                abs((after[i]-center_offset[i])@outgoing)<=tangency*np.linalg.norm(outgoing)):
            omitted.update(ids)
            midpoints[i]=sample(boundary[ids],[.5])[0]
    return np.array([midpoints[i] if i in midpoints else p for i,p in enumerate(boundary) if i in midpoints or i not in omitted])


def panel_sites(triangles,inset=.01):
    """Outer projected boundary; duplicate front/back triangles and holes ignored."""
    t=np.asarray(triangles,float);points=t.reshape(-1,3);origin=points.mean(axis=0)
    _,_,basis=np.linalg.svd(np.unique(points,axis=0)-origin,full_matrices=False)
    # Closed thin solids have two differently tessellated skins. Project only
    # one oriented skin; counting both makes genuine outer edges disappear.
    _,native=np.unique(np.round(points,7),axis=0,return_inverse=True)
    edge_counts=Counter(tuple(sorted((int(f[i]),int(f[(i+1)%3])))) for f in native.reshape(-1,3) for i in range(3))
    if edge_counts and all(n==2 for n in edge_counts.values()):
        normals=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);side=normals@basis[2]
        t=t[side>1e-12];points=t.reshape(-1,3)
        if len(t)==0:raise ValueError('Closed panel has no usable outward skin')
    uv=(points-origin)@basis[:2].T;keys=np.round(uv,7)
    vertices,inverse=np.unique(keys,axis=0,return_inverse=True)
    faces=inverse.reshape(-1,3);faces=np.unique(np.sort(faces,axis=1),axis=0)
    # Explicit 2D determinant: NumPy 2.4 no longer accepts 2D np.cross inputs.
    def area2(f):
        a,b=vertices[f[1]]-vertices[f[0]],vertices[f[2]]-vertices[f[0]]
        return a[0]*b[1]-a[1]*b[0]
    faces=[f for f in faces if abs(area2(f))>1e-12]
    counts=Counter(tuple(sorted((int(f[i]),int(f[(i+1)%3])))) for f in faces for i in range(3))
    adjacency=defaultdict(list)
    for (a,b),n in counts.items():
        if n==1:adjacency[a].append(b);adjacency[b].append(a)
    if not adjacency or any(len(v)!=2 for v in adjacency.values()):raise ValueError('Panel boundary is ambiguous; use manual fasteners')
    remaining=set(adjacency);loops=[]
    while remaining:
        start=min(remaining);loop=[start];previous=None;current=start
        while True:
            following=next(v for v in adjacency[current] if v!=previous)
            if following==start:break
            if following in loop:raise ValueError('Self-intersecting panel boundary')
            loop.append(following);previous,current=current,following
        remaining.difference_update(loop);loops.append(vertices[loop])
    def area(poly):return abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(poly,np.roll(poly,-1,axis=0)))/2)
    boundary=merge_rounded_corners(max(loops,key=area))
    # Collapse collinear/tiny boundary details while preserving concave corners.
    tolerance=max(.001,np.linalg.norm(np.ptp(boundary,axis=0))*.003)
    while len(boundary)>3:
        errors=[]
        for i,p in enumerate(boundary):
            a,b=boundary[i-1],boundary[(i+1)%len(boundary)];d=b-a
            errors.append(np.linalg.norm(p-(a+np.clip((p-a)@d/max(d@d,1e-20),0,1)*d)))
        if min(errors)>tolerance:break
        boundary=np.delete(boundary,int(np.argmin(errors)),axis=0)
    if len(boundary)>12:
        # Rounded outlines: four perimeter extremes, not four box corners.
        ids={int(np.argmax(boundary@direction)) for direction in (np.array([1,0]),np.array([-1,0]),np.array([0,1]),np.array([0,-1]))}
        boundary=boundary[sorted(ids)]
    if len(boundary)<3:raise ValueError('At least three non-collinear bolt sites are required')
    sites=[]
    for corner in boundary:
        direction=uv.mean(axis=0)-corner;length=np.linalg.norm(direction)
        if length<=inset:raise ValueError('Panel too small for the selected corner inset')
        point=corner+direction/length*inset
        best=None
        # Recover each site's local surface position and normal, including bends.
        for face in t:
            local=(face-origin)@basis[:2].T;matrix=np.column_stack((local[1]-local[0],local[2]-local[0]))
            if abs(np.linalg.det(matrix))<1e-12:continue
            weights=np.linalg.solve(matrix,point-local[0])
            if min(weights)>=-1e-7 and sum(weights)<=1+1e-7:
                normal=np.cross(face[1]-face[0],face[2]-face[0]);normal/=np.linalg.norm(normal)
                location=face[0]+weights[0]*(face[1]-face[0])+weights[1]*(face[2]-face[0])
                best=(location,normal);break
        if best is None:raise ValueError('Corner inset falls outside panel material; reduce inset or add manual points')
        sites.append(best)
    if np.linalg.matrix_rank(np.array([p for p,n in sites])-sites[0][0],tol=1e-7)<2:raise ValueError('Bolt sites are collinear')
    return sorted(sites,key=lambda site:tuple(np.round(site[0],6)))


def ray_hit(point,direction,triangles,maximum):
    t=np.asarray(triangles);a=t[:,1]-t[:,0];b=t[:,2]-t[:,0]
    h=np.cross(np.broadcast_to(direction,b.shape),b);det=np.einsum('ij,ij->i',a,h)
    mask=np.abs(det)>1e-12;inv=np.divide(1.,det,out=np.zeros_like(det),where=mask)
    s=point-t[:,0];u=inv*np.einsum('ij,ij->i',s,h);q=np.cross(s,a);v=inv*(q@direction);distance=inv*np.einsum('ij,ij->i',b,q)
    valid=mask&(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)&(distance>=-1e-6)&(distance<=maximum)
    if not valid.any():return None
    distance=max(0.,float(distance[valid].min()));return distance,point+direction*distance


def connection_hash(connection):
    # Force interpretation is independent of an approved site. Keep the original
    # hash for signed legacy and no-support approvals when changing this option.
    value={k:v for k,v in connection.items() if k not in ('GeneratedHash','UserEdited','StrengthBasis','ReleaseExtension')}
    # DataContract JSON writes integral doubles as integers. Hash the semantic
    # values so a save/reload does not incorrectly label every bolt as edited.
    def number(v):return 0. if float(v)==0 else float(v)
    for key in ('Spring','Damping','Strength','AttachmentLength'):
        if key in value:value[key]=number(value[key])
    for key in ('SupportPosition','Normal'):
        if value.get(key) is not None:value[key]=[number(v) for v in value[key]]
    return digest(value)


def saved_fastener_options(existing, anchors, sites, owner, strength_basis, release_extension):
    points = {owner+'|'+body+'|'+str(index): point for body,index,point,_ in sites}
    default = {'StrengthBasis':'whole_fastener'} if strength_basis == 'whole_fastener' else {}
    if release_extension:
        default['ReleaseExtension'] = release_extension
    by_site = {key:default.copy() for key in points}
    reserved = {row['GeneratedKey'] for row in existing if row.get('GeneratedKey') in points}
    matched = set()
    for saved in existing:
        basis = saved.get('StrengthBasis')
        if strength_basis is None and basis not in (None, '', 'per_beam', 'whole_fastener'):
            raise ValueError('Unknown saved failure force setting on '+saved['Name'])
        keep_whole = strength_basis is None and basis == 'whole_fastener'
        stretch = saved.get('ReleaseExtension') if release_extension is None and strength_basis != 'whole_fastener' else None
        if stretch is not None and (basis == 'whole_fastener' or not isinstance(stretch,(int,float)) or
                                    isinstance(stretch,bool) or not np.isfinite(stretch) or stretch <= 0):
            raise ValueError('Review the saved release after stretch on '+saved['Name'])
        if not keep_whole and stretch is None:
            continue
        key = saved['GeneratedKey']
        if key not in points:
            # Companion copying can change the body ID while preserving the approved CAD point.
            position = saved_site_vector(anchors[saved['AnchorB']].get('Position'))
            matches = [k for k,p in points.items() if position is not None and
                       np.linalg.norm(p-position)<=_SAVED_SITE_TOLERANCE_M]
            if len(matches) != 1 or matches[0] in reserved:
                raise ValueError('Cannot match the saved fastener site '+saved['Name']+
                                 '. Review its position or select replacement settings for the proposals.')
            key = matches[0]
        if key in matched:
            raise ValueError('Multiple saved fasteners match the same proposed site. Review their positions.')
        matched.add(key)
        if keep_whole:
            by_site[key] = {'StrengthBasis':'whole_fastener'}
        else:
            by_site[key]['ReleaseExtension'] = stretch
    return by_site


def review_fastener_pattern(project, owner, review):
    """Edit membership and release sets without recreating surviving CAD anchors."""
    from frame_attachments import mode
    result = copy.deepcopy(project)
    component = next((c for c in result['Components'] if c['Id'] == owner), None)
    if not component or not panel_component(component) or visual(component) or mode(component):
        raise ValueError('Select a separately mounted physical panel')
    anchors = {a['Id']: a for a in result['Anchors']}
    owned = [c for c in result['Connections'] if anchors[c['AnchorB']]['ComponentId'] == owner]
    bolts = {c['Id']: c for c in owned if c['Template'] == 'breakable_fastener'}
    sites = review['Sites']
    if len(sites) != len(bolts) or {s['Id'] for s in sites} != set(bolts):
        raise ValueError('Saved fasteners changed. Open the pattern again.')
    if not bolts and not component.get('FastenerPatternReviewed'):
        raise ValueError('Add fasteners to the panel before reviewing its pattern')
    if type(review['Protected']) is not bool:
        raise ValueError('Choose whether Auto-connect should preserve this pattern')
    omitted = set()
    for site in sites:
        bolt = bolts[site['Id']]
        if type(site['Keep']) is not bool or not isinstance(site['ReleaseSet'], str):
            raise ValueError('Each site needs a keep choice and a release set or empty text')
        if not site['Keep']:
            omitted.add(bolt['Id'])
            continue
        group = site['ReleaseSet'].strip()
        if group != (bolt.get('ReleaseSet') or ''):
            intact = (bolt.get('GeneratedSource') == 'auto_connect' and not bolt.get('UserEdited')
                      and bolt.get('GeneratedHash') == connection_hash(bolt))
            bolt['ReleaseSet'] = group
            if intact:
                bolt['GeneratedHash'] = connection_hash(bolt)
    if omitted:
        points = [saved_site_vector(anchors[c['AnchorB']].get('Position')) for c in owned if c['Id'] not in omitted]
        if len(points) < 3 or any(p is None for p in points) or np.linalg.matrix_rank(np.asarray(points)-points[0], tol=1e-8) < 2:
            raise ValueError('Retain at least three resolved, non-collinear mounting sites on this panel')
    result['Connections'] = [c for c in result['Connections'] if c['Id'] not in omitted]
    component['FastenerPatternReviewed'] = review['Protected']
    return result


def proposals(project,inset=.01,search=.05,*,allow_missing_support=False,strength_basis=None,release_extension=None):
    from frame_attachments import mode
    if not .0<=inset<=.1 or not 0<search<=1:raise ValueError('Invalid corner inset or support search distance')
    if strength_basis not in (None,'per_beam','whole_fastener'):raise ValueError('Unknown auto-connect failure force setting')
    if strength_basis=='whole_fastener' and (project.get('JointWorkspace') or {}).get('Mode')!='authored':
        raise ValueError('Whole-fastener force requires native joint authoring')
    full_vehicle = (project.get('JointWorkspace') or {}).get('Mode')=='authored' or bool(project.get('TemplateDefinitionPath'))
    if release_extension is not None and (isinstance(release_extension,bool) or not isinstance(release_extension,(float,int)) or
                                          not np.isfinite(release_extension) or release_extension < 0):
        raise ValueError('Release after stretch must be a finite positive distance, or explicitly cleared')
    if release_extension and (not full_vehicle or strength_basis=='whole_fastener'):
        raise ValueError('Release after stretch requires short breakable links in a full vehicle')
    project=copy.deepcopy(project);rows=[];geometry={};hashes={};owners={x['Id']:x for x in project['Components']}
    frames=[x for x in project['Components'] if x.get('MvpRole')=='frame' or x['Template']=='calibrated_frame']
    if len(frames)!=1:raise ValueError('Assign exactly one physical frame before Auto-connect')
    frame=frames[0]['Id']
    anchors={a['Id']:a for a in project.get('Anchors',[])}
    visual_only={o for o,comp in owners.items() if visual(comp)}
    frame_attached={o for o,comp in owners.items() if mode(comp)}
    panels={o for o,comp in owners.items() if o!=frame and panel_component(comp) and o not in visual_only|frame_attached}
    reviewed={o for o in panels if owners[o].get('FastenerPatternReviewed')}
    rows.extend(dict(Id=o, ComponentId=o, Name=owners[o]['Name'], Status='reviewed',
                     Issue='Saved fastener pattern retained') for o in owners if o in reviewed)
    panels-=reviewed
    if not panels:return dict(Rows=rows,Project=project)
    placements=(project.get('JointWorkspace') or {}).get('Placements',[])
    fixed={o for o in owners if any(p['ComponentId']==o for p in placements) and all(p['Fixed'] for p in placements if p['ComponentId']==o)}
    moving={o for o,comp in owners.items() if moving_role(comp.get('MvpRole') or '')}
    structural=structural_supports(project,frame,fixed-panels-reviewed-moving-visual_only-frame_attached-{frame},anchors)
    if frame in visual_only or frame in moving:raise ValueError('Assign a physical frame before Auto-connect')
    support_errors=[]
    for owner,component in owners.items():
        if owner not in panels and owner not in structural:continue
        if owner in panels and owner in moving:
            rows.append(dict(Id=owner,ComponentId=owner,Name=component['Name'],Status='needs_input',Issue='Panel has a moving role; review its assignment before placing fasteners'))
            continue
        try:
            meshes=read_mount_meshes(component)
            geometry[owner]=meshes;hashes[owner]=mount_geometry_hash(meshes)
        except Exception as error:
            if owner==frame:raise ValueError('Frame mesh unavailable for Auto-connect: '+str(error)) from error
            if owner in panels:
                rows.append(dict(Id=owner,ComponentId=owner,Name=component['Name'],Status='needs_input',Issue=str(error)))
            else:
                support_errors.append(component['Name']+': '+str(error))
    points=np.concatenate([t.reshape(-1,3) for r,t in geometry[frame]])
    center=(points.min(axis=0)+points.max(axis=0))/2
    supports={o:np.concatenate([t for r,t in geometry[o]]) for o in owners if o in structural and o in geometry}
    for owner,component in owners.items():
        if owner not in panels or owner not in geometry:continue
        # Never supplement or replace manually authored mounts automatically.
        existing=[v for v in project.get('Connections',[]) if anchors.get(v['AnchorB'],{}).get('ComponentId')==owner]
        if any(not v.get('GeneratedSource') or v.get('UserEdited') or v.get('GeneratedHash')!=connection_hash(v) for v in existing):
            rows.append(dict(Id=owner,ComponentId=owner,Name=component['Name'],Status='manual',Issue='Existing manual or edited fasteners retained; add any further bolts manually'));continue
        try:
            sites=[(record['Id'],i,p,n) for record,triangles in geometry[owner] for i,(p,n) in enumerate(panel_sites(triangles,inset))]
            options=saved_fastener_options(existing,anchors,sites,owner,strength_basis,release_extension)
            if any(v.get('StrengthBasis') for v in options.values()) and (project.get('JointWorkspace') or {}).get('Mode')!='authored':
                raise ValueError('Saved whole-fastener force requires native joint authoring')
            if not full_vehicle and any(v.get('ReleaseExtension') for v in options.values()):
                raise ValueError('Saved release after stretch requires a full vehicle')
            connections=[];new_anchors=[];preview=[]
            for body,index,point,normal in sites:
                towards=center-point;projection=normal@towards
                if abs(projection)<1e-6 and not component.get('AutoConnectNormalFlip'):raise ValueError('Inward normal is ambiguous; choose manual points or flip the panel direction')
                normal=normal*(np.sign(projection) if abs(projection)>=1e-6 else 1)*(-1 if component.get('AutoConnectNormalFlip') else 1);hits=[]
                for parent,tri in supports.items():
                    hit=ray_hit(point,normal,tri,search)
                    if hit is not None:hits.append((hit[0],parent,hit[1]))
                hits.sort(key=lambda h:h[0])
                if not hits and not allow_missing_support:
                    issue='No inward structural support within '+str(round(search*1000))+' mm at corner '+str(index+1)
                    if support_errors:issue+='\nUnavailable support geometry: '+'; '.join(support_errors)
                    raise ValueError(issue)
                if len(hits)>1 and abs(hits[0][0]-hits[1][0])<.001:raise ValueError('Two supports overlap at a corner; choose the parent manually')
                _,parent,support=hits[0] if hits else (None,frame,None)
                key=owner+'|'+body+'|'+str(index);identity=digest(key)[:32];a=identity+'a';b=identity+'b'
                for aid,part in ((a,parent),(b,owner)):
                    new_anchors.append(dict(Id=aid,Name=component['Name']+' '+str(index+1),ComponentId=part,Kind='generated',References=[],BodyReferences=[],Position=point.tolist(),LocalPosition=[float(point[0]),float(point[2]),float(-point[1])],CoordinateSpace='assembly',Offset=[0,0,0],Status='resolved',GeneratedSource='auto_connect',GeometryHash=hashes[part]))
                connection=dict(Id=identity,Name=component['Name']+' bolt '+str(index+1),AnchorA=a,AnchorB=b,Template='breakable_fastener',Spring=0.,Damping=0.,Strength=4000.,ReleaseSet='',AttachmentLength=.006,GeneratedSource='auto_connect',GeneratedKey=key,UserEdited=False,Normal=normal.tolist())
                connection.update(options[key])
                if support is not None:connection['SupportPosition']=support.tolist()
                connection['GeneratedHash']=connection_hash(connection);connections.append(connection);preview.append(dict(position=point.tolist(),support=connection.get('SupportPosition'),normal=normal.tolist(),parent=parent))
            missing=sum(v['support'] is None for v in preview)
            issue=f'{missing} of {len(connections)} sites use the frame without a CAD support hit' if missing else ''
            rows.append(dict(Id=owner,ComponentId=owner,Name=component['Name'],Status='ready',Issue=issue,Anchors=new_anchors,Connections=connections,Preview=preview,GeometryHash=hashes[owner]))
        except ValueError as error:rows.append(dict(Id=owner,ComponentId=owner,Name=component['Name'],Status='needs_input',Issue=str(error)))
    return dict(Rows=rows,Project=project)


def apply(project,rows):
    from frame_attachments import mode
    result=copy.deepcopy(project)
    owners={c['Id']:c for c in result['Components']}
    for row in rows:
        if row['Status']!='ready':continue
        owner=row['ComponentId'];component=owners.get(owner)
        if component and component.get('FastenerPatternReviewed'):
            raise ValueError('Saved fastener pattern is protected. Preview again.')
        if not component or not panel_component(component) or visual(component) or mode(component) or moving_role(component.get('MvpRole') or '') or any(v['Template']!='breakable_fastener' for v in row['Connections']):
            raise ValueError('Auto-connect only creates breakable panel fasteners; preview again')
        ids={a['Id'] for a in result.get('Anchors',[]) if a['ComponentId']==owner}
        old=[v for v in result.get('Connections',[]) if v['AnchorB'] in ids]
        if any(v.get('GeneratedSource')!='auto_connect' or v.get('UserEdited') or v.get('GeneratedHash')!=connection_hash(v) for v in old):raise ValueError('Manual/edited mounts changed; preview again')
        remove={a for v in old for a in (v['AnchorA'],v['AnchorB'])}
        result['Connections']=[v for v in result.get('Connections',[]) if v not in old]+row['Connections']
        used={a for v in result['Connections'] for a in (v['AnchorA'],v['AnchorB'])}
        result['Anchors']=[a for a in result.get('Anchors',[]) if a['Id'] not in remove or a['Id'] in used]
        newids={a['Id'] for a in row['Anchors']};result['Anchors']=[a for a in result['Anchors'] if a['Id'] not in newids]+row['Anchors']
    return result
