"""Explicit fastener ownership and failure groups, shared by both build routes."""
from __future__ import annotations
import hashlib
import math
import numpy as np


def release_group(connection, child):
    if connection.get('Template') == 'fixed':
        if connection.get('ReleaseSet'):raise ValueError('A non-breaking attachment cannot belong to a release set')
        return ''
    if connection.get('Template') != 'breakable_fastener':raise ValueError('Unsupported attachment failure behavior')
    key=connection.get('ReleaseSet') or connection['Id']
    # Sets are scoped to a child. Two panels using the same friendly name cannot
    # release each other. Persistent IDs, never list indices, define membership.
    return 'fastener_'+hashlib.sha256((child+'|'+key).encode()).hexdigest()[:24]


def settings(connection, child):
    spring=float(connection.get('Spring') or 0);damping=float(connection.get('Damping') or 0)
    strength=float(connection.get('Strength',4000));length=float(connection.get('AttachmentLength') or .006)
    if not all(math.isfinite(v) and v>=0 for v in (spring,damping,strength)) or strength<=0:
        raise ValueError('Fastener needs finite non-negative spring/damping and positive per-beam strength')
    if not math.isfinite(length) or not .001<=length<=.05:raise ValueError('Fastener connector length must be between 1 and 50 mm')
    result=dict(group=release_group(connection,child),spring=spring,damping=damping,strength=strength,length=length)
    basis=connection.get('StrengthBasis') or 'per_beam'
    if basis not in ('per_beam','whole_fastener'):raise ValueError('Unknown fastener strength basis: '+str(basis))
    if basis=='whole_fastener':
        if not result['group'] or spring or damping:
            raise ValueError('Whole-fastener strength needs a breakable bolt with automatic connector settings')
        result['strength_basis']=basis
    if connection.get('ReleaseExtension') is not None:
        extension=connection['ReleaseExtension']
        if type(extension) not in (int,float) or not math.isfinite(extension) or extension<=0:
            raise ValueError('Fastener release extension must be a positive finite distance')
        if not result['group'] or basis!='per_beam':
            raise ValueError('Release extension is available only on breakable short connectors')
        result['release_extension_m']=extension
    return result


def short_link_release_options(mount,span):
    extension=mount.get('release_extension_m')
    if extension is None:return {}
    if (not mount.get('group') or mount.get('strength_basis')=='whole_fastener' or
            not math.isfinite(extension) or extension<=0 or not math.isfinite(span) or span<=0):
        raise ValueError('Release extension needs a positive distance and a breakable short link')
    # Native anisotropic beams can break at a length independently of force.
    # With expansion coefficients omitted they inherit the final, conditioned
    # spring/damping in both directions when BeamNG initializes the beam.
    ratio=extension/span
    if not math.isfinite(ratio) or ratio>np.finfo(np.float32).max:
        raise ValueError('Release extension exceeds the native solver range')
    return {'beamType':'|ANISOTROPIC','beamLongBound':ratio}


def point_coupler(nodes, parent, child, mount):
    """Bind exactly two independent CAD points. Native strength is a force difference.

    BeamNG 0.40.6 measures both endpoint loads: equal/opposite 4000 N
    forces give a native 8000 N differential. The physical rating refers to
    this balanced load. Dynamic release also depends on endpoint inertia.
    """
    endpoints=[nodes[parent],nodes[child]]
    if not np.allclose(endpoints[0]['position'],endpoints[1]['position'],atol=1e-7,rtol=0):
        raise ValueError(mount['name']+': point fastener needs coincident parent and child CAD nodes')
    for node in endpoints:
        opts=node['options']
        if opts.get('fixed') or opts.get('nodeWeight',0)<=0:
            raise ValueError(mount['name']+': both fastener nodes need finite moving mass and structural supports')
        if opts.get('tag') or opts.get('couplerTag') or opts.get('breakGroup'):
            raise ValueError(mount['name']+': each point fastener needs a dedicated node on each owner')
    tag='cad_bolt_'+hashlib.sha256((mount['child']+'|'+mount['id']).encode()).hexdigest()[:24]
    native=2*mount['strength']
    if not math.isfinite(native):raise ValueError('Whole-fastener strength exceeds the native solver range')
    endpoints[0]['options'].update(tag=tag,breakGroup=mount['group'],breakGroupType=0)
    endpoints[1]['options'].update(couplerTag=tag,couplerWeld=True,couplerStartRadius=.0005,
        couplerLockRadius=.0001,couplerStrength=native,breakGroup=mount['group'],breakGroupType=0)
    return dict(id=mount['id'],name=mount['name'],parent=mount['parent'],child=mount['child'],group=mount['group'],
                edges=[],representation='point_coupler',coupler_nodes=[parent,child],coupler_tag=tag,
                bolt_strength_n=mount['strength'],native_coupler_strength_n=native,
                release_scope='linked' if mount.get('release_set') else 'independent')


def resolve(project):
    from frame_attachments import active_points, validate
    from auto_connect import panel_component, validate_saved_connection
    validate(project)
    points, connections = active_points(project)
    anchors={a['Id']:a for a in points}
    owners={c['Id']:c for c in project.get('Components',[])}
    result=[];seen=set();geometry_hashes={}
    for connection in connections:
        if connection['Id'] in seen:raise ValueError('Duplicate fastener identity')
        seen.add(connection['Id'])
        try:a,b=anchors[connection['AnchorA']],anchors[connection['AnchorB']]
        except KeyError as error:raise ValueError('Fastener references a missing mounting point') from error
        if a['ComponentId']==b['ComponentId']:raise ValueError('Fastener must connect two different physical components')
        for anchor in (a,b):
            if anchor['ComponentId'] not in owners:raise ValueError('Fastener owner no longer exists')
            p=np.asarray(anchor.get('Position'),float)
            if anchor.get('Status')!='resolved' or p.shape!=(3,) or not np.isfinite(p).all():raise ValueError('Repair mounting point '+anchor['Name'])
            owner=owners[anchor['ComponentId']]
            if owner.get('Representation')=='visual_only':
                raise ValueError(connection['Name']+': '+owner.get('Name',anchor['ComponentId'])+
                                 ' is Visual only. Choose Physical component in Components or Materials, or remove this fastener in Joints.')
        validate_saved_connection(connection,a,b,owners,geometry_hashes)
        # Editor endpoint order is the parent/child contract. Never silently swap
        # it based on which generated node happens to exist.
        parent,child=a['ComponentId'],b['ComponentId']
        if owners[child].get('Template')=='calibrated_frame' or owners[child].get('MvpRole')=='frame':
            raise ValueError(connection['Name']+': choose the calibrated frame as the parent')
        config=settings(connection,child)
        if config.get('strength_basis')=='whole_fastener' and not panel_component(owners[child]):
            raise ValueError(connection['Name']+': whole-fastener strength requires a physical panel as child')
        if np.linalg.norm(np.array(a['Position'])-b['Position'])>.001:
            raise ValueError(connection['Name']+': mate mounting sites within 1 mm; a fastener is not a long structural link')
        result.append(dict(id=connection['Id'],name=connection['Name'],parent=parent,child=child,
                           position=b['Position'],parent_position=a['Position'],support_position=connection.get('SupportPosition'),normal=connection.get('Normal'),release_set=connection.get('ReleaseSet') or '',**config))
    return result


def audit_release(part,mounts,node_owners,mesh_bindings=None):
    """Fail closed when a nominally detachable boundary contains hidden ties.

    Contact triangles stay within their component. Other mechanical constraints
    crossing a release boundary must be declared fastener edges; deleting only
    normal beams is not sufficient when torsion bars or hydros still join it.
    """
    from components import expand
    from frame_harness.build import node_table
    detachable={m['child'] for m in mounts if m.get('group')}
    declared={frozenset(edge):m for m in mounts for edge in m['edges']}
    nodes=node_table(part);active={};targets={}
    for name,node in nodes.items():
        options=node['options']
        if options.get('couplerTag'):active.setdefault(options['couplerTag'],[]).append(name)
        if options.get('tag'):targets.setdefault(options['tag'],[]).append(name)
    declared_pairs=set();point_loads={}
    travel_edges=set()
    short_limits={mount['id']:{'extension_m':mount['release_extension_m'],'elastic_tensions_at_extension_n':[],
                                'intact_link_energy_bound_j':0.} for mount in mounts if mount.get('release_extension_m') is not None}
    for mount in mounts:
        if mount.get('representation')!='point_coupler':continue
        pair=mount.get('coupler_nodes') or []
        tag=mount.get('coupler_tag')
        if (len(pair)!=2 or mount['edges'] or not mount.get('group') or not tag or
            targets.get(tag)!=[pair[0]] or active.get(tag)!=[pair[1]] or
            node_owners[pair[0]]!=mount['parent'] or node_owners[pair[1]]!=mount['child'] or tuple(pair) in declared_pairs):
            raise ValueError('Point fastener has an ambiguous or missing CAD node pair: '+mount['id'])
        parent,child=(nodes[n] for n in pair)
        native=mount.get('native_coupler_strength_n')
        if (not np.allclose(parent['position'],child['position'],atol=1e-7,rtol=0) or
            not native or native!=2*mount.get('bolt_strength_n',0) or child['options'].get('couplerStrength')!=native or
            parent['options'].get('couplerStrength',native)<native or child['options'].get('couplerWeld') is not True or
            child['options'].get('couplerStartRadius',0)<=0 or
            any(n['options'].get('fixed') or n['options'].get('breakGroup')!=mount['group'] or
                n['options'].get('breakGroupType',0)!=0 for n in (parent,child))):
            raise ValueError('Point fastener strength, placement or release group differs from manifest: '+mount['id'])
        declared_pairs.add(tuple(pair))
        masses=[n['options'].get('nodeWeight',0.) for n in (parent,child)]
        if any(not math.isfinite(mass) or mass<=0 for mass in masses):
            raise ValueError('Point fastener endpoint needs positive finite mass: '+mount['id'])
        force=mount['bolt_strength_n'];step=.0005
        point_loads[mount['id']]=dict(parent_mass_kg=masses[0],child_mass_kg=masses[1],
            balanced_bolt_strength_n=force,step_s=step,
            parent_unopposed_velocity_change_m_s=force*step/masses[0],
            child_unopposed_velocity_change_m_s=force*step/masses[1])
    for tag,children in active.items():
        for child in children:
            for parent in targets.get(tag,[]):
                if (node_owners[parent]!=node_owners[child] and {node_owners[child],node_owners[parent]}&detachable
                        and (parent,child) not in declared_pairs):
                    raise ValueError('Undeclared point coupler across detachable boundary: '+parent+'/'+child)
    for row,options in expand(part['beams']):
        a,b=row[:2];oa,ob=node_owners[a],node_owners[b]
        if oa==ob or not ({oa,ob}&detachable):continue
        edge=frozenset((a,b))
        if edge not in declared:raise ValueError('Undeclared structural tether across detachable boundary: '+a+'/'+b)
        mount=declared[edge]
        if options.get('breakGroup','')!=mount['group']:raise ValueError('Fastener release membership differs from manifest')
        if mount['id'] in short_limits:
            limit=short_limits[mount['id']]
            if edge in travel_edges:raise ValueError('Duplicate travel-limited short link: '+mount['name'])
            travel_edges.add(edge)
            length=float(np.linalg.norm(np.asarray(nodes[a]['position'])-nodes[b]['position']))
            extension=limit['extension_m'];expected=short_link_release_options(mount,length)
            spring=options['beamSpring'];damp=options['beamDamp']
            if (mount.get('representation')!='short_connector' or options.get('beamType')!=expected['beamType'] or
                    not math.isclose(options.get('beamLongBound',-1),expected['beamLongBound'],rel_tol=1e-7,abs_tol=1e-12) or
                    options.get('beamLongExtent') is not None or options.get('beamPrecompression',1)!=1 or
                    options.get('springExpansion',spring)!=spring or options.get('dampExpansion',damp)!=damp or
                    options.get('beamStrength')!=mount['per_beam_strength_n']):
                raise ValueError('Short connector release travel or force differs from the manifest: '+mount['name'])
            limit['elastic_tensions_at_extension_n'].append(spring*extension)
            limit['intact_link_energy_bound_j']+=.5*spring*max(length,extension)**2
    for section,count in [('hydros',2),('torsionbars',4),('triangles',3)]:
        for row in part.get(section,[])[1:]:
            if not isinstance(row,list):continue
            owners={node_owners[n] for n in row[:count] if n in node_owners}
            if len(owners)>1 and owners&detachable:raise ValueError('Cross-component '+section+' prevents independent panel release')
    rails=part.get('rails',{})
    for row,options in expand(part.get('slidenodes',[['id:','railName']])):
        name,rail=row[:2];links=rails.get(rail,{}).get('links:',[])
        owners={node_owners[n] for n in [name,*links] if n in node_owners}
        if len(owners)>1 and owners&detachable:raise ValueError('Cross-component slidenodes prevent independent panel release')
    for child in detachable:
        names={n for n,owner in node_owners.items() if owner==child}
        if not names:raise ValueError('Detachable component has no independent physical nodes')
        if mesh_bindings is not None:
            groups=set(mesh_bindings.get(child,[]))
            if not groups or any(groups&set(v.get('options',{}).get('group',[])) for n,v in node_table(part).items() if n not in names):
                raise ValueError('Detachable mesh is bound to nodes outside its component')
    report=dict(status='passed',detachable_components=sorted(detachable),fasteners=len(mounts))
    if short_limits:
        if any(len(v['elastic_tensions_at_extension_n'])!=3 for v in short_limits.values()):
            raise ValueError('Travel-limited fastener needs three compiled short links')
        report['short_link_release_limits']=short_limits
    if point_loads:
        report.update(point_fastener_loads=point_loads,point_fastener_load_scope=
            'Balanced per-bolt load multiplied by one physics step and divided by each endpoint mass. '
            'Reactions and surrounding panel dynamics determine the actual motion. Native overloads use the endpoint force difference.')
    return report


def prepare_points(fixed,mounts,frame):
    locators={}
    # Verify that each mounted component reaches the frame. Retaining a cycle
    # of floating brackets is not equivalent to mounting them to ground.
    attached={frame}
    while True:
        expanded=attached|{m['child'] for m in mounts if m['parent'] in attached}
        if expanded==attached:break
        attached=expanded
    if set(fixed)-attached:raise ValueError('Mount parent chain does not reach the frame: '+', '.join(sorted(set(fixed)-attached)))
    for owner,points in fixed.items():
        xyz=np.asarray(points,float)
        if len(xyz)<3 or np.linalg.matrix_rank(xyz-xyz[0],tol=1e-8)<2:
            raise ValueError(owner+': use at least three separated non-collinear fastener sites for a fixed mounted component')
    for m in mounts:
        if m['parent']==frame:continue
        if m['parent'] not in fixed:raise ValueError('Parent needs an explicit supported physical mount representation: '+m['parent'])
        offsets=(np.zeros((1,3)) if m.get('strength_basis')=='whole_fastener' else
                 np.array([[np.sqrt(.75),.5,0],[-np.sqrt(.75),.5,0],[0,0,1]])*m['length'])
        points=fixed[m['parent']];start=len(points)
        points.extend((np.array(m['position'])+offsets).tolist())
        locators[m['id']]=[m['parent']+'_mount_'+str(start+i) for i in range(len(offsets))]
    return locators


def connect(graph,mounts,parent_locators):
    for m in mounts:
        child=m['child']+'_mount_'+str(m['index'])
        if child not in graph.nodes:raise ValueError('Fastener child has no independent physical mass: '+m['name'])
        direct=m['parent']==graph.frame_owner and not m['group']
        point=m.get('strength_basis')=='whole_fastener'
        if point and m.get('release_extension_m') is not None:
            raise ValueError(m['name']+': release extension needs short connector beams')
        if m['parent']==graph.frame_owner:
            patch=graph.part.get('cadMountPatches',{}).get('fastener_'+m['id'])
            if not patch or patch['mode']!=('point' if point else 'direct' if direct else 'short') or not np.allclose(patch['position'],m['position'],atol=1e-7,rtol=0):
                raise ValueError('Regenerate/calibrate the frame with the reviewed fastener plan: '+m['name'])
            if not direct and not point and abs(patch.get('attachment_length_m',.006)-m['length'])>1e-9:raise ValueError('Fastener length changed after calibration')
            # Permanent restraints distribute their reaction through the
            # existing frame supports. Extra tiny frame cages are required only
            # for the deliberately short, separate breakaway connectors.
            parents=patch['frame_supports'] if direct else patch['parents']
        else:parents=parent_locators[m['id']]
        if point:
            if len(parents)!=1:raise ValueError(m['name']+': point fastener needs one calibrated parent node')
            graph.mounts.append(point_coupler(graph.nodes,parents[0],child,m))
            continue
        edges=[]
        for parent in parents:
            ma=graph.nodes[parent]['options']['nodeWeight'];mb=graph.nodes[child]['options']['nodeWeight'];reduced=ma*mb/(ma+mb)
            spring=m['spring'] or (2000000. if direct else min(180000.,min(ma,mb)*(2*math.pi*120)**2/6))
            damping=m['damping'] or (120. if direct else 1.2*math.sqrt(spring*reduced))
            release_options=short_link_release_options(m,float(np.linalg.norm(graph.point(parent)-graph.point(child)))) if m.get('release_extension_m') is not None else {}
            graph.beam(parent,child,beamSpring=spring,beamDamp=damping,beamStrength=m['strength'] if m['group'] else 1e30,
                       beamDeform=1e30,breakGroup=m['group'],breakGroupType=0,disableMeshBreaking=True,disableTriangleBreaking=True,**release_options)
            edges.append([parent,child])
        graph.mounts.append(dict(id=m['id'],name=m['name'],group=m['group'],parent=m['parent'],child=m['child'],edges=edges,
                                 attachment_length_m=None if direct else m['length'],representation='permanent_frame_restraint' if direct else 'short_connector',
                                 per_beam_strength_n=m['strength'],release_scope='independent' if not m.get('release_set') else 'linked'))
        if m.get('release_extension_m') is not None:graph.mounts[-1]['release_extension_m']=m['release_extension_m']
        if direct:
            graph.joints.append(dict(id=m['id'],kind='spherical',parent=m['parent'],child=m['child'],nodes=[*parents,child]))
        # These are releasable point restraints, deliberately absent from the
        # permanent-joint telemetry contract once their fastener has failed.
