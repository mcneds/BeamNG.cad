"""Package captured coilover parts and seat-fitted springs on the existing graph."""
from __future__ import annotations
import copy
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from frame_harness.build import node_table
from capture_bindings import external_file

KINDS=('housing','shaft','spring')
RIGID_KINDS=('housing','shaft','separator')
PROP_HEADER=['func','mesh','idRef:','idX:','idY:','baseRotation','rotation','translation','min','max','offset','multiplier']


def active(component):
    appearance=component.get('AppearanceCoilover') or {}
    legacy=[p['Kind'] for p in appearance.get('Pieces') or [] if p.get('Kind') in KINDS]
    return procedural(appearance) or sorted(legacy)==sorted(KINDS)


def procedural(appearance):
    return (appearance.get('Procedure') or {}).get('Enabled') is True


def _vector(value, name):
    if (not isinstance(value,list) or len(value)!=3
            or not all(type(v) in (int,float) and math.isfinite(v) for v in value)):
        raise ValueError('Spring fit requires an assembly-space '+name)
    return value


def _positive(value, name):
    if type(value) not in (int,float) or not math.isfinite(value) or value<=0:
        raise ValueError('Spring fit requires a positive '+name)
    return value


def _read_fit(directory):
    path=Path(directory)/'spring-fit.json'
    if not path.is_file():
        raise ValueError('Export the saved spring fit before packaging')
    raw=path.read_bytes()
    value=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(value,dict) or value.get('mode') not in ('single','dual'):
        raise ValueError('Spring fit requires single or dual mode')
    mode=value['mode']
    fit=dict(mode=mode)
    faces=['housing_seat','shaft_seat','housing_seat_normal','shaft_seat_normal']
    if mode=='dual':
        faces+=['separator_housing_seat','separator_shaft_seat','housing_datum','separator_datum']
        if value.get('tender_side') not in ('housing','shaft'):
            raise ValueError('Spring fit requires the tender spring side')
        fit['tender_side']=value['tender_side']
    for field in faces:
        fit[field]=_vector(value.get(field),field)
    if mode=='dual' or any(value.get(field) is not None for field in ('axis_point','axis_direction')):
        for field in ('axis_point','axis_direction'):
            fit[field]=_vector(value.get(field),field)
    source=dict(fit,sha256=hashlib.sha256(raw).hexdigest())
    for kind in ('main','tender') if mode=='dual' else ('main',):
        specification=value.get(kind)
        if not isinstance(specification,dict):
            raise ValueError('Spring fit requires the '+kind+' spring dimensions')
        stage={name:_positive(specification.get(name),kind+' '+name)
               for name in ('mean_diameter_m','wire_diameter_m','turns')}
        if stage['mean_diameter_m']<=stage['wire_diameter_m']:
            raise ValueError('Spring mean diameter must exceed its wire diameter')
        if not 1<=stage['turns']<=100:
            raise ValueError('Spring fit supports 1–100 turns per spring')
        if specification.get('winding') not in ('right','left'):
            raise ValueError('Choose right or left winding for the '+kind+' spring')
        stage['winding']=specification['winding']
        recorded=dict(stage)
        appearance=specification.get('appearance')
        if appearance is not None:
            if not isinstance(appearance,dict):
                raise ValueError('Invalid spring donor appearance')
            finish={key:appearance[key] for key in ('BaseColor','Roughness','Metallic') if key in appearance}
            stage['appearance']=dict(finish)
            texture=appearance.get('TextureFile')
            if texture:
                if not isinstance(texture,str):
                    raise ValueError('Invalid spring donor texture')
                finish['texture_sha256']=hashlib.sha256(external_file(texture).read_bytes()).hexdigest()
                stage['appearance']['TextureFile']=texture
            recorded['appearance']=finish
        fit[kind]=stage
        source[kind]=recorded
    return fit,source


def inputs(component):
    from vehicle_revisions import appearance_alignment,appearance_meshes
    value=component.get('AppearanceCoilover') or {}
    pieces=value.get('Pieces') or []
    if not component.get('MvpRole','').endswith('_spring_damper'):
        raise ValueError('Split coilover visuals require a spring/damper role')
    fit_directory=value.get('FitGeometryDirectory') if procedural(value) else None
    provenance={}
    if fit_directory:
        provenance['alignment']=appearance_alignment(component).tolist()
    else:
        mount=value.get('HousingMount','top')
        if mount not in ('top','bottom'):raise ValueError('Choose the coilover housing mount: top or bottom')
        provenance['housing_mount']=mount
    fit=None;fit_source=None
    if procedural(value):
        if not fit_directory:
            housing=[p for p in pieces if p.get('Kind')=='housing']
            if len(housing)!=1 or not housing[0].get('GeometryDirectory'):
                raise ValueError('Export the saved spring fit before packaging')
        fit,fit_source=_read_fit(fit_directory or housing[0]['GeometryDirectory'])
        expected_mode='dual' if (component.get('CoiloverSpring') or {}).get('Mode')=='dual_rate' else 'single'
        if fit['mode']!=expected_mode:
            raise ValueError('Export the spring fit again for the current spring mode')
        distance=(value.get('Procedure') or {}).get('SeparatorDatumDistanceM')
        if fit['mode']=='dual' and distance is not None:
            fit['separator_datum_distance_m']=_positive(distance,'visual separator spacing')
            fit_source['separator_datum_distance_m']=fit['separator_datum_distance_m']
        kinds=('housing','shaft','separator') if fit['mode']=='dual' else ('housing','shaft')
        pieces=[p for p in pieces if p.get('Kind') in (kinds+('body',) if fit_directory else kinds)]
        present=[p['Kind'] for p in pieces]
        if fit_directory:
            if len(present)!=len(set(present)):
                raise ValueError('Spring fit exported more than one assignment for the same hardware role')
            if fit['mode']=='dual' and 'separator' not in present:
                raise ValueError('Capture a separator body and export the two-stage spring fit')
        elif sorted(present)!=sorted(kinds):
            raise ValueError('Assign the spring fit pieces: '+', '.join(kinds))
    else:
        pieces=[p for p in pieces if p.get('Kind') in KINDS]
        if sorted(p.get('Kind') for p in pieces)!=sorted(KINDS):
            raise ValueError('Assign all three coilover pieces: housing, shaft and spring')
    result={};sources={};seen=set()
    for piece in pieces:
        if not piece.get('GeometryDirectory'):raise ValueError('Export saved coilover pieces before packaging')
        meshes,source=appearance_meshes(dict(GeometryDirectory=piece['GeometryDirectory'],AppearanceTransform=component.get('AppearanceTransform')))
        ids={item['Id'] for item,_ in meshes}
        if len(ids)!=len(meshes) or ids & seen:raise ValueError('Coilover bodies cannot be assigned to more than one moving piece')
        if piece.get('BodyIds') and ids!=set(piece['BodyIds']):raise ValueError('Coilover body ownership changed; reassign '+piece['Kind'])
        if fit is not None:
            # Portable evidence of the texture bytes, without local donor paths.
            source['files']={('texture_sha256:'+value if key.startswith('texture:') else Path(key).name):value
                             for key,value in source['files'].items()}
        seen.update(ids);result[piece['Kind']]=meshes;sources[piece['Kind']]=source
    provenance['pieces']=sources
    if fit is not None:provenance['spring_fit']=fit_source
    return result,provenance,fit


def contract(component,part,manifest,groups,requires_roll=True):
    """Resolve mounts from reviewed hardpoints, never a world-Z guess."""
    owner=component['Id'];corner=component.get('MvpRole','')[:2].upper()
    points=manifest.get('template_definition',{}).get('hardpoints',{}).get(corner)
    nodes=node_table(part)
    if not points:raise ValueError('Coilover animation requires a packaged vehicle with reviewed shock hardpoints')
    allocated=manifest.get('mass_allocations',{}).get(owner,{})
    ends={}
    for end in ('top','bottom'):
        matches=[n for n in allocated if n in nodes and np.allclose(nodes[n]['position'],points['shock_'+end],atol=1e-7,rtol=0)]
        if len(matches)!=1:raise ValueError('Cannot uniquely resolve coilover '+end+' mount in the packaged physics')
        ends[end]=matches[0]
    a=np.array(nodes[ends['top']]['position']);b=np.array(nodes[ends['bottom']]['position']);axis=b-a
    length=np.linalg.norm(axis)
    if length<.001:raise ValueError('Coilover mounting points must be distinct')
    axis/=length
    result=dict(top=ends['top'],bottom=ends['bottom'],rest_length_m=float(length),spring_groups=list(groups))
    if requires_roll:
        candidates=[]
        for name,node in nodes.items():
            ng=node['options'].get('group',[]);ng=[ng] if isinstance(ng,str) else ng
            if not set(groups)&set(ng) or name in ends.values():continue
            offset=np.asarray(node['position'])-a
            perpendicular=np.linalg.norm(np.cross(offset,axis))
            if perpendicular>.001:candidates.append((perpendicular/max(np.linalg.norm(offset),.001),name))
        if not candidates:raise ValueError('Coilover needs a non-collinear suspension node to orient its rigid meshes')
        # This node only defines roll. It adds no mass, constraints or hardpoints.
        result['roll']=max(candidates)[1]
    return result


def _sweep(axis, start, span, specification):
    """Build a circular sweep whose outermost wire vertices meet both seats."""
    radius=specification['mean_diameter_m']/2
    wire=specification['wire_diameter_m']
    turns=specification['turns']
    if not math.isfinite(span) or span<=wire:
        raise ValueError('Spring seat spacing must exceed the wire diameter')
    angle=math.tau*turns
    low=0.;high=span
    for _ in range(64):
        rise=(low+high)/2
        cos_tilt=radius/math.hypot(radius,rise/angle)
        if rise+wire*cos_tilt<span:
            low=rise
        else:
            high=rise
    rise=(low+high)/2
    tangent_rise=rise/angle
    tangent_length=math.hypot(radius,tangent_rise)
    cos_tilt=radius/tangent_length
    if rise/turns*cos_tilt<=wire:
        raise ValueError('Spring turns overlap at the supplied seat spacing')

    seed=np.eye(3)[np.argmin(np.abs(axis))]
    radial=np.cross(axis,seed)
    radial/=np.linalg.norm(radial)
    transverse=np.cross(axis,radial)
    sign=1 if specification['winding']=='right' else -1
    phase=np.linspace(0,sign*angle,max(2,math.ceil(turns*48))+1)
    cosine=np.cos(phase)[:,None];sine=np.sin(phase)[:,None]
    outward=radial*cosine+transverse*sine
    tangent=-radial*sine+transverse*cosine
    normal=cos_tilt*axis-sign*tangent_rise/tangent_length*tangent
    centers=(start+np.linspace(wire*cos_tilt/2,span-wire*cos_tilt/2,len(phase))[:,None]*axis
             +radius*outward)
    profile=np.linspace(0,math.tau,12,endpoint=False)
    rings=centers[:,None,:]+wire/2*(outward[:,None,:]*np.cos(profile)[None,:,None]
                                     +normal[:,None,:]*np.sin(profile)[None,:,None])
    next_vertex=np.roll(rings,-1,axis=1)
    near=rings[:-1];far=rings[1:];near_next=next_vertex[:-1];far_next=next_vertex[1:]
    side=np.concatenate((np.stack((near,far,near_next),axis=2),
                         np.stack((near_next,far,far_next),axis=2))).reshape(-1,3,3)
    first=np.stack((np.broadcast_to(centers[0],rings[0].shape),rings[0],next_vertex[0]),axis=1)
    last=np.stack((np.broadcast_to(centers[-1],rings[-1].shape),next_vertex[-1],rings[-1]),axis=1)
    triangles=np.concatenate((side,first,last))
    if not np.isfinite(triangles).all():
        raise ValueError('Spring fit generated nonfinite geometry')
    return triangles if sign>0 else triangles[:,::-1]


def _fitted(component, pieces, transform, housing_mount, fit, binding, nodes, manifest):
    rotation=transform[:3,:3]
    position=transform[:3,3]
    h=housing_mount
    s='bottom' if h=='top' else 'top'

    def align(points):
        return points@rotation.T+position

    if 'axis_point' in fit:
        origin=np.asarray(fit['axis_point'],dtype=float)
        axis=np.asarray(fit['axis_direction'],dtype=float)
    else:
        housing_eye=np.asarray(nodes[binding[h]]['position'])
        shaft_eye=np.asarray(nodes[binding[s]]['position'])
        origin=np.linalg.solve(rotation,housing_eye-position)
        axis=np.linalg.solve(rotation,shaft_eye-housing_eye)
    norm=np.linalg.norm(axis)
    if not math.isfinite(norm) or norm<=1e-12:
        raise ValueError('Spring fit requires a nonzero shock axis')
    axis/=norm
    if fit['mode']=='dual' and np.dot(np.subtract(fit['shaft_seat'],fit['housing_seat']),axis)<0:
        axis=-axis
    aligned_axis=rotation@axis
    aligned_length=np.linalg.norm(aligned_axis)
    if not math.isfinite(aligned_length) or aligned_length<=1e-12:
        raise ValueError('Spring alignment produced an invalid shock axis')
    aligned_axis/=aligned_length
    for name in ('housing_seat_normal','shaft_seat_normal'):
        normal=np.linalg.solve(rotation.T,np.asarray(fit[name],dtype=float))
        length=np.linalg.norm(normal)
        if not math.isfinite(length) or length<=1e-12 or np.linalg.norm(np.cross(normal/length,aligned_axis))>1e-4:
            raise ValueError('Spring seat faces must be perpendicular to the shock axis')

    def station(name):
        return float((np.asarray(fit[name])-origin)@axis)

    housing=station('housing_seat');shaft=station('shaft_seat')
    stages={'main':(housing,shaft)}
    result=dict(mode=fit['mode'])
    law=((manifest.get('wheels') or {}).get(component['MvpRole'][:2].upper()) or {}).get('coilover_spring') or {}
    if fit['mode']=='single' and law:
        raise ValueError('Spring mode changed since the physical package. Regenerate physics before packaging this spring fit')
    if fit['mode']=='dual':
        settings=component.get('CoiloverSpring') or {}
        crossover=_positive(settings.get('CrossoverCompressionM'),'crossover compression')
        packaged=law.get('crossover_compression_m')
        if type(packaged) not in (int,float) or not math.isclose(packaged,crossover,rel_tol=0,abs_tol=1e-9):
            raise ValueError('Crossover changed or is missing in the packaged physics. Regenerate physics before packaging this spring fit')
        spacing=fit.get('separator_datum_distance_m',crossover)
        shift=spacing-(station('separator_datum')-station('housing_datum'))
        inner_h=station('separator_housing_seat')+shift
        inner_s=station('separator_shaft_seat')+shift
        if inner_h>inner_s:
            raise ValueError('Separator spring seats are reversed along the shock axis')
        sides={'housing':(housing,inner_h),'shaft':(inner_s,shaft)}
        tender=fit['tender_side']
        stages=dict(main=sides['shaft' if tender=='housing' else 'housing'],tender=sides[tender])
        delta=rotation@axis*shift
        pieces['separator']=[(item,triangles+delta) for item,triangles in pieces['separator']]
        result.update(tender_side=tender,crossover_m=crossover,separator_datum_distance_m=spacing,separator_shift_m=shift)

    contacts={}
    reverse=np.linalg.det(rotation)<0
    for kind,(first,last) in stages.items():
        start=origin+first*axis
        span=last-first
        try:
            triangles=align(_sweep(axis,start,span,fit[kind]))
        except ValueError as error:
            raise ValueError(kind.capitalize()+' spring: '+str(error)) from error
        if reverse:
            triangles=triangles[:,::-1]
        if not np.isfinite(triangles).all():
            raise ValueError('Spring alignment generated nonfinite geometry')
        name=kind+'_spring'
        finish=fit[kind].get('appearance')
        record=dict(Id=name)
        if finish:
            record['AppearanceGroups']=[dict(StartTriangle=0,TriangleCount=len(triangles),Appearance=finish)]
        pieces[name]=[(record,triangles)]
        contacts[name]=dict(start=align(start).tolist(),end=align(start+span*axis).tolist())
    result['contacts']=contacts
    return result


def render(component,part,manifest,groups,prefix):
    pieces,source,fit=inputs(component)
    binding=contract(component,part,manifest,groups,requires_roll=any(kind in pieces for kind in RIGID_KINDS))
    nodes=node_table(part);meshes=[];names=[];props=[];flex=[];by_kind={}
    housing=source.get('housing_mount')
    kinds=KINDS
    if fit is not None:
        if housing is None:
            transform=np.asarray(source['alignment'])
            eye_line=np.subtract(nodes[binding['bottom']]['position'],nodes[binding['top']]['position'])
            seat_line=transform[:3,:3]@np.subtract(fit['shaft_seat'],fit['housing_seat'])
            projection=float(seat_line@eye_line/np.linalg.norm(eye_line))
            if not math.isfinite(projection) or abs(projection)<=1e-9:
                raise ValueError('The spring seats must be separated along the shock eye line')
            housing='top' if projection>0 else 'bottom'
        else:
            transform=np.asarray(source['pieces']['housing']['alignment'])
        binding['spring_fit']=_fitted(component,pieces,transform,housing,fit,binding,nodes,manifest)
        kinds=tuple(kind for kind in ('housing','shaft','body') if kind in pieces)+('main_spring',)
        if fit['mode']=='dual':
            kinds+=('separator','tender_spring')
    ends={'housing':housing,'shaft':'bottom' if housing=='top' else 'top','separator':housing}
    zero=dict(x=0,y=0,z=0)
    for kind in kinds:
        by_kind[kind]=[]
        for index,(item,triangles) in enumerate(pieces[kind]):
            name=prefix+'_'+kind+'_'+str(index);names.append(name);by_kind[kind].append(name)
            record=copy.deepcopy(item);record['Id']=name
            if kind not in ends:
                flex.append([name,groups,[]]);mesh=np.asarray(triangles)
            else:
                end=ends[kind];ref=binding[end];other=binding['bottom' if end=='top' else 'top']
                origin=np.asarray(nodes[ref]['position'])
                mesh=np.asarray(triangles)-origin
                options=dict(baseTranslation=zero.copy(),baseRotationGlobal=zero.copy(),optional=False)
                props.append(['constant',name,ref,other,binding['roll'],zero.copy(),zero.copy(),zero.copy(),0,0,0,1,options])
            meshes.append((record,mesh))
    return meshes,names,props,flex,source,binding|dict(meshes=by_kind,housing_mount=housing)


def replace_rows(part,owned,props,flex):
    """Replace both native mesh sections; repeated packaging must not duplicate props."""
    owned=set(owned or [])
    for section,column,new,header in [('props',1,props,PROP_HEADER),('flexbodies',0,flex,['mesh','[group]:','nonFlexMaterials'])]:
        current=part.get(section,[header]);actual=current[0]
        if new and actual!=header:raise ValueError('Unsupported '+section+' header in coilover baseline')
        kept=[r for r in current[1:] if not isinstance(r,list) or len(r)<=column or r[column] not in owned]
        if new or section in part:part[section]=[actual]+kept+new
