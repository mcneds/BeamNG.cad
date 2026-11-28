"""A CAD-owned rigid rack translating in a mounted housing.

Three rail locators constrain orientation; both tie rods retain fixed length.
Only rack translation is controlled, through two coupled opposed hydros.
Auxiliary locators are numerical supports,
not additional CAD material or inferred physical bolts.
"""
from __future__ import annotations
import math
import numpy as np
import components as c


def declaration(project,joints,points):
    racks=[v for v in project['Components'] if v.get('MvpRole')=='steering_rack']
    if not racks:raise ValueError('Assign a steering rack group')
    rack=racks[0]
    workspace=project['JointWorkspace']
    members=[m for m in workspace.get('Members',[]) if m['ComponentId']==rack['Id']]
    kinds={m['Kind']:m for m in members}
    if set(kinds)!={'housing','rack'} or len(members)!=2:raise ValueError('Classify the steering group into housing and rack members')
    motion=workspace.get('RackMotion')
    if motion is not None and not isinstance(motion,dict):raise ValueError('Invalid steering rack axis settings')
    source='native_mate' if motion is None else motion.get('AxisSource')
    if source in ('tie_rod_points','axis_points'):
        if len(racks)!=1 or rack.get('Representation')=='visual_only':
            raise ValueError('Assign one physical steering rack group for point-based motion')
        _validate_point_members(rack,members)
    native_joint=None
    if source=='native_mate':
        ids={m['Id'] for m in members}
        candidates=[j for j in joints if j['Kind']=='prismatic' and j['Status']=='approved' and not j.get('Issue')
                    and {j.get('ParentMember'),j.get('ChildMember')}==ids]
        if len(candidates)!=1:raise ValueError('Review one prismatic native mate arrangement between the rack and housing')
        native_joint=candidates[0]
        if native_joint.get('HasLimits'):
            raise ValueError('Native rack limit distances need a reviewed zero reference; remove the limit mate from physical inference and set rack half travel explicitly')
        direction=_vector(native_joint.get('Axis'),'Review the rack joint axis')
    elif source=='tie_rod_points':
        direction=_tie_rod_span(points)
    elif source=='axis_points':
        ids=(motion.get('AxisPointAId'),motion.get('AxisPointBId'))
        if any(not isinstance(anchor_id,str) or not anchor_id for anchor_id in ids) or ids[0]==ids[1]:
            raise ValueError('Capture two distinct steering rack axis points')
        anchors={a['Id']:a for a in project.get('Anchors',[])}
        axis_points=[]
        for label,anchor_id in zip(('A','B'),ids):
            anchor=anchors.get(anchor_id)
            if not anchor or anchor.get('Status')!='resolved' or anchor.get('ComponentId')!=rack['Id'] or anchor.get('GeneratedSource'):
                raise ValueError('Capture or repair steering rack axis point '+label+' on the steering rack group')
            axis_points.append(_vector(anchor.get('Position'),'Repair steering rack axis point '+label))
        direction=axis_points[1]-axis_points[0]
    elif source=='unconfigured':
        raise ValueError('Choose the steering rack axis source in Suspension Setup')
    else:
        raise ValueError('Invalid steering rack axis source; choose a source in Suspension Setup')
    length=np.linalg.norm(direction)
    if not np.isfinite(length) or length<1e-8:
        raise ValueError('Review the rack joint axis' if native_joint else 'The steering rack axis points must be distinct')
    u=direction/length
    if u[0]<0:u=-u
    if abs(u[0])<.5:raise ValueError('Rack axis is not predominantly lateral; review the selected CAD axis')
    if source=='axis_points' and abs(_tie_rod_span(points)@u)<1e-8:
        raise ValueError('The front inner tie-rod centres need separation along the steering rack axis')
    parameters=workspace.get('Parameters') or {}
    if isinstance(parameters,list):parameters={p['Key']:p['Value'] for p in parameters}
    travel=float(parameters.get('rack_half_travel_m',.04))
    if not math.isfinite(travel) or not .001<=travel<=.15:raise ValueError('Rack half travel must be between 1 and 150 mm')
    speed=travel_speed(parameters.get('rack_speed_m_s',.1))
    result=dict(kind='translating_rack',component=rack['Id'],housing_member=kinds['housing']['Id'],rack_member=kinds['rack']['Id'],
                axis=u.tolist(),axis_source=source,half_travel_m=travel,speed_m_s=speed)
    if native_joint:result['joint_id']=native_joint['Id']
    fixed_housing=(motion or {}).get('FixedHousingMemberId')
    if fixed_housing is not None:
        require_fixed_housing(project,rack,fixed_housing)
        result['fixed_housing_member']=fixed_housing
    return result


def _vector(value,message):
    try:
        vector=np.asarray(value,float)
    except (TypeError,ValueError) as error:
        raise ValueError(message) from error
    if vector.shape!=(3,) or not np.isfinite(vector).all():raise ValueError(message)
    return vector


def _validate_point_members(rack,members):
    member_ids=[m.get('Id') for m in members]
    member_bodies=[m.get('BodyIds') or [] for m in members]
    assigned=[body for bodies in member_bodies for body in bodies]
    rack_bodies=rack.get('BodyIds') or []
    if (not all(member_ids) or member_ids[0]==member_ids[1] or not all(member_bodies)
            or not all(isinstance(body,str) and body for body in rack_bodies+assigned)
            or len(set(assigned))!=len(assigned) or sorted(assigned)!=sorted(rack_bodies)):
        raise ValueError('Classify every steering rack body exactly once as housing or rack')


def require_fixed_housing(project, rack, member_id):
    workspace = project['JointWorkspace']
    if workspace.get('Mode') != 'authored' or (workspace.get('RackMotion') or {}).get('FixedHousingMemberId') != member_id:
        raise ValueError('Save Fixed CAD housing in Suspension Setup for the current steering rack')
    members = [m for m in workspace.get('Members', []) if m['ComponentId'] == rack['Id']]
    housing = [m for m in members if m.get('Kind') == 'housing' and m.get('Id') == member_id]
    if (not member_id or len(members) != 2 or len(housing) != 1 or
            sum(m.get('Kind') == 'rack' for m in members) != 1):
        raise ValueError('Review the housing and rack body classifications before fixing the housing to the chassis')
    _validate_point_members(rack, members)
    refs = {s.get('ComponentReference') for s in housing[0].get('Selections') or []}
    if not refs or not all(isinstance(ref, str) and ref for ref in refs):
        raise ValueError('Recapture the housing CAD bodies before using their fixed placement')
    if not workspace.get('ScanHash') or workspace.get('ScanConfiguration') != rack.get('Configuration'):
        raise ValueError('Refresh the native mate scan for the steering rack configuration in Joints')
    for ref in refs:
        placements = [p for p in workspace.get('Placements', [])
                      if p.get('ComponentId') == rack['Id'] and p.get('ComponentReference') == ref]
        if (len(placements) != 1 or placements[0].get('Fixed') is not True or
                placements[0].get('MemberId') not in (None, '', member_id)):
            raise ValueError('Fix the housing occurrence in SolidWorks and refresh the native mate scan in Joints')
    anchors = {a['Id'] for a in project.get('Anchors', []) if a.get('ComponentId') == rack['Id']}
    if any(anchors.intersection((c.get('AnchorA'), c.get('AnchorB'))) for c in project.get('Connections', [])):
        raise ValueError('Use the reviewed rack fasteners or remove those connections before using the fixed CAD housing')


def _tie_rod_span(points):
    left=_vector(points.get('FL.tie_inner'),'Capture or repair the left front inner tie-rod centre')
    right=_vector(points.get('FR.tie_inner'),'Capture or repair the right front inner tie-rod centre')
    return left-right


def travel_speed(value):
    value=float(value)
    if not math.isfinite(value) or not .005<=value<=.5:
        raise ValueError('Rack speed must be between 0.005 and 0.5 metres per second')
    return value


def member_component(project,owner,member_id):
    member=next(m for m in project['JointWorkspace']['Members'] if m['Id']==member_id)
    if not member.get('GeometryDirectory'):raise ValueError('Export moving-member CAD before generation: '+member['Name'])
    comp=next(v for v in project['Components'] if v['Id']==owner)
    result=comp|dict(Id=member_id,Name=member['Name'],Selections=member['Selections'],BodyIds=member['BodyIds'],GeometryDirectory=member['GeometryDirectory'],AppearanceDirectory=None,_VisualMass=member.get('_VisualMass',[]))
    if comp.get('MassPolicy')=='custom':
        from components import read_geometry
        whole=read_geometry(comp)[2]['custom_mass_measure'];portion=read_geometry(result)[2]['custom_mass_measure']
        result['CustomMassKg']=comp['CustomMassKg']*portion/whole
    return result


def control_direction(definition):
    """Positive BeamNG input steers right, independent of rack placement/axis.

    Solve both rigid linkages instead of assuming the tie rods are ahead of
    the axle. Use the change in toe so a reviewed static toe offset cannot
    reverse the inferred direction.
    """
    from vehicle_templates import TemplateModel,Mechanism
    model=TemplateModel(definition)
    step=min(.001,float(definition['steering']['half_travel_m'])*.1)
    if not math.isfinite(step) or step<=0:raise ValueError('Rack travel must be positive and finite')
    gains={}
    for corner in ('FL','FR'):
        linkage=Mechanism(model,corner);angles=[]
        for stroke in (-step,0.,step):
            _,pose=linkage.solve(0,stroke)
            axis=pose['hub_axis']-pose['hub'];axis*=1 if axis[0]>=0 else -1
            angles.append(math.atan2(axis[1],axis[0]))
        slopes=np.diff(np.unwrap(angles))/step
        if not np.isfinite(slopes).all() or min(abs(slopes))<1e-3 or slopes[0]*slopes[1]<=0:
            raise ValueError(corner+': rack steering direction is ambiguous; review the tie rod geometry')
        gains[corner]=float(np.mean(slopes))
    if gains['FL']*gains['FR']<=0:
        raise ValueError('Rack steers the front wheels in opposite directions; review the tie rod geometry')
    return dict(input_to_rack_sign=-1 if gains['FL']>0 else 1,toe_gain_rad_per_m=gains)


def generate(graph,project,definition,mount_points,hydros):
    declaration=definition['steering'];owner=declaration['component'];u=np.array(declaration['axis']);travel=declaration['half_travel_m']
    control=control_direction(definition)
    speed=travel_speed(declaration.get('speed_m_s',.1))
    housing=member_component(project,owner,declaration['housing_member']);slider=member_component(project,owner,declaration['rack_member'])
    logical=next(v for v in project['Components'] if v['Id']==owner)
    fixed_housing=declaration.get('fixed_housing_member')
    if fixed_housing is not None:
        require_fixed_housing(project,logical,fixed_housing)
        if fixed_housing!=housing['Id'] or mount_points:
            raise ValueError('Fixed CAD housing requires its reviewed housing member and separate rack motion without other housing mounts')
    total=c.read_geometry(logical)[1][0];parts=[c.read_geometry(comp)[1][0] for comp in (housing,slider)]
    if min(parts)<=0 or abs(sum(parts)-total)>max(1e-6,total*1e-6):raise ValueError('Rack member masses do not partition the complete CAD group')
    left=np.array(definition['hardpoints']['FL']['tie_inner']);right=np.array(definition['hardpoints']['FR']['tie_inner'])
    center=(left+right)/2
    # The third locator prevents free rotation about the rack axis. Its offset
    # is derived from the CAD inertia extent and owns only fitted existing mass.
    _,_,inertia=c.read_geometry(slider)[1];eigen,vectors=np.linalg.eigh(inertia)
    side=max((v-u*(u@v) for v in vectors.T),key=np.linalg.norm);side/=np.linalg.norm(side)
    offset=max(.01,min(.04,math.sqrt(max(eigen)/parts[1])))
    slider_points={'FL_tie_inner':left,'FR_tie_inner':right,owner+'_rack_roll':center+side*offset}
    housing_points={owner+'_mount_'+str(i):np.array(p) for i,p in enumerate(mount_points)}
    rails={}
    clearance=travel+.005
    def guide(rail,low,high,names):
        a,b=rail+'_a',rail+'_b'
        housing_points[a]=low-u*clearance
        housing_points[b]=high+u*clearance
        for name in names:rails[name]=(rail,a,b)
        return a,b
    span=left-right
    shared_guide=abs(span@u)>1e-6 and np.linalg.norm(span-u*(span@u))<=1e-8
    if shared_guide:
        low,high=sorted(('FL_tie_inner','FR_tie_inner'),key=lambda n:slider_points[n]@u)
        a,b=guide(owner+'_tie_guide',slider_points[low],slider_points[high],(low,high))
        roll=owner+'_rack_roll'
        guide(owner+'_roll_guide',slider_points[roll],slider_points[roll],(roll,))
        # Cross the actuators so each can cover full travel without
        # reversing through its fixed endpoint.
        drives=[(a,high,1),(b,low,-1)]
    else:
        # CAD tie points can travel on parallel offset lines. Driving their
        # midpoint keeps the two actuator forces on the housing centreline.
        for index,(name,p) in enumerate(slider_points.items()):
            guide(owner+'_rail_'+str(index),p,p,(name,))
        a,b=owner+'_rack_actuator_base',owner+'_rack_actuator_opposite'
        rack=owner+'_rack_actuator'
        slider_points[rack]=center
        length=max(.12,travel*3)
        housing_points[a]=center-u*length
        housing_points[b]=center+u*length
        rails[rack]=(owner+'_actuator_guide',a,b)
        drives=[(a,rack,1),(b,rack,-1)]
    housing_nodes,housing_mesh=graph.rigid_component(housing,housing_points)
    # The guides locate the moving rack. Use the rigid-body angular fit
    # within the slider to support transverse loads on its CAD inertia nodes.
    slider_nodes,slider_mesh=graph.rigid_component(slider,slider_points,shared=['FL_tie_inner','FR_tie_inner'])
    graph.part.setdefault('rails',{})
    rows=graph.part.setdefault('slidenodes',[['id:','railName']])
    for name,(rail,a,b) in rails.items():
        graph.part['rails'][rail]={'links:':[a,b],'looped':False,'capped':True}
        # The assembled budget includes these transverse guides and their end
        # stops with the actual endpoint masses. A separate local frequency /
        # neighbour-count cap discards available stiffness before that solve,
        # allowing road loads to tilt/translate the rack unnecessarily.
        rows.append([name,rail,dict(attached=True,fixToRail=True,tolerance=0,spring=2e6,strength=1e30,capStrength=1e30)])
    # Native rates advance relative beam length per second. Specify physical
    # rack speed so changing the numerical actuator length cannot change slew.
    # Opposed supports avoid an arbitrary actuator side breaking the numerical
    # housing symmetry. Both target the SAME rack coordinate; each receives half
    # the existing holding stiffness/damping, with no added material or DOF.
    actuators=[]
    for parent,actuator_slider,sign in drives:
        actuator_length=float(np.linalg.norm(slider_points[actuator_slider]-housing_points[parent]))
        hydros.append([parent,actuator_slider,dict(inputSource='steering_input',factor=sign*control['input_to_rack_sign']*travel/actuator_length,
                      inRate=speed/actuator_length,outRate=speed/actuator_length,autoCenterRate=speed/actuator_length,
                      beamSpring=750000,beamDamp=30,beamDeform=1e30,beamStrength=1e30)])
        actuators.append(dict(nodes=[parent,actuator_slider],rest_length_m=actuator_length,rack_motion_sign=sign))
    # The two halves represent one actuator. Budget their holding response as
    # one physical setting even when the surrounding vehicle is asymmetric.
    graph.part.setdefault('cadConstraintGroups',{})[owner+'_rack_hold']={'hydros':[a['nodes'] for a in actuators]}
    allocations={}
    for member,names in ((housing,housing_nodes),(slider,slider_nodes)):
        weights=graph.mass_allocations.pop(member['Id'])
        graph.rigid_member_allocations[member['Id']]=dict(owner=owner,weights=weights)
        for name,weight in weights.items():allocations[name]=allocations.get(name,0)+weight
        for name in names:
            if graph.owners[name]==member['Id']:graph.owners[name]=owner
    graph.mass_allocations[owner]=allocations;graph.groups[owner]=list(dict.fromkeys(housing_nodes+slider_nodes))
    graph.reports[owner]=dict(target_mass_kg=total,actual_mass_kg=sum(allocations.values()),representation='native CAD housing and translating rack',
                             housing_mass_kg=parts[0],rack_mass_kg=parts[1])
    graph.moving_render=getattr(graph,'moving_render',{})
    graph.moving_render[owner]=[dict(meshes=housing_mesh,group=housing['Id']+'_structure'),dict(meshes=slider_mesh,group=slider['Id']+'_structure')]
    graph.steering_contract=dict(kind='translating_rack',axis=u.tolist(),half_travel_m=travel,speed_m_s=speed,**control,
                                actuator_nodes=actuators[0]['nodes'],actuator_rest_length_m=actuators[0]['rest_length_m'],
                                actuators=actuators,
                                actuation_location='opposed_tie_endpoints' if shared_guide else 'rack_endpoint_midpoint',
                                slider_nodes=slider_nodes,housing_nodes=housing_nodes,
                                rail_nodes={rail:[a,b] for rail,a,b in rails.values()},
                                rail_sliders={name:rail for name,(rail,a,b) in rails.items()})
    if 'axis_source' in declaration:graph.steering_contract['axis_source']=declaration['axis_source']
    if fixed_housing is not None:
        graph.steering_contract.update(component=owner,fixed_housing_member=fixed_housing,
            housing_body_ids=housing['BodyIds'],slider_body_ids=slider['BodyIds'],slider_group=slider['Id']+'_structure')
    return graph.groups[owner],housing_mesh+slider_mesh


def fixed_appearance(part, contract, meshes, names):
    from rigid_visuals import compose
    housing_ids = set(contract['housing_body_ids'])
    slider_ids = set(contract['slider_body_ids'])
    mesh_ids = [record['Id'] for record, _ in meshes]
    if (len(mesh_ids) != len(set(mesh_ids)) or len(mesh_ids) != len(names) or housing_ids & slider_ids or
            set(mesh_ids) != housing_ids | slider_ids):
        raise ValueError('Steering rack appearance requires the packaged housing and slider body assignments; regenerate physics to change them')
    output = list(meshes)
    props, flex, reports = [], [], {}
    # The narrow rack has a rigid-body basis but lacks a surrounding node
    # cloud at every vertex. Compose each CAD member on its own rigid basis.
    for role, body_ids in (('housing', housing_ids), ('slider', slider_ids)):
        indices = [index for index, body in enumerate(mesh_ids) if body in body_ids]
        # Earlier appearance receipts stored the slider's flexbody group.
        if role == 'slider' and 'slider_nodes' not in contract:
            group = contract.get('slider_group')
            if not group:
                raise ValueError('The saved steering rack has no slider appearance binding. Regenerate its physics.')
            flex.extend([names[i], [group], []] for i in indices)
            reports[role] = {'group': group}
            continue
        adjusted, member_props, report = compose(part, sorted(contract[role + '_nodes']),
            [meshes[i] for i in indices], [names[i] for i in indices])
        for index, mesh in zip(indices, adjusted):
            output[index] = mesh
        props.extend(member_props)
        reports[role] = report
    return output, props, flex, reports['housing'] | {'slider': reports['slider']}
