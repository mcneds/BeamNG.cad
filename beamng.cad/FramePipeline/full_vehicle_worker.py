"""Completed vehicle packaging through the normal CAD worker boundary."""
from __future__ import annotations
import copy
from dataclasses import dataclass
import json
from pathlib import Path
import tempfile
import shutil
import zipfile
import numpy as np
import components as c
import coilover_visuals
import seat_camera
from capture_bindings import external_file
from component_worker import FrameCompatibilityError, read, geometry_inputs, verify_current_frame, validate_project
from build_static_frame import completed_build, digest
from package_identity import layout
from prepare_frame import write_dae, dae_materials
from appearance_textures import dae_texture_assets
from vehicle_revisions import canonical, package_revision, appearance_meshes
from steering_visuals import uses_cad_axis, with_packaged_appearance
from vehicle_templates import generate, frame_mounts, frame_mount_plan
from frame_harness.build import node_table, beam_table
from frame_attachments import build_project, mode, package_source, project_record, require_fallback_review, reviewed_template


def _definition_for_source(project,reviewed,attachment_fallbacks):
    attached={v['Id'] for v in project['Components'] if mode(v)}
    attached.update(e['component_id'] for e in attachment_fallbacks)
    project=build_project(project)
    from mvp_inventory import ValidatedConfiguration
    catalog=read(Path(__file__).with_name('template_catalog.json'))
    chosen={k:v['id'] for k,v in ValidatedConfiguration(catalog,project).as_tuple()[0].items()}
    if (project.get('JointWorkspace') or {}).get('Mode')=='authored':
        from joint_authoring import definition
        result=definition(project)
        if not result.get('driveline'):
            from shaft_chains import validate
            validate(result,project['Components'])
        return result
    if reviewed is None:raise ValueError('Choose a reviewed vehicle template definition with hardpoints and mounts')
    definition=copy.deepcopy(reviewed)
    if attached:
        definition['fixed_mounts']={k:v for k,v in definition.get('fixed_mounts',{}).items() if k not in attached}
        if 'fixed_panel_components' in definition:
            definition['fixed_panel_components']=[v for v in definition['fixed_panel_components'] if v not in attached]
        if 'attachment_contract' in definition:
            definition['attachment_contract']=[m for m in definition['attachment_contract'] if m['child'] not in attached]
    if project.get('Driveline'):
        from driveline import resolve
        definition=copy.deepcopy(definition)
        definition.update(version=2,driveline=resolve(project),shafts={},halfshafts={},shaft_chains={})
    declared=definition.get('templates')
    if not isinstance(declared,dict):raise ValueError('Vehicle template needs its selected template categories')
    reviewed_choices=dict(MvpTemplates=[dict(Category=k,Template=v) for k,v in declared.items()])
    expected={k:v['id'] for k,v in ValidatedConfiguration(catalog,reviewed_choices).as_tuple()[0].items()}
    if definition.get('driveline'):
        if {k:v for k,v in chosen.items() if k!='drivetrain'}!={k:v for k,v in expected.items() if k!='drivetrain'}:raise ValueError('Suspension setup changed; review the definition')
        from driveline import validate
        validate(definition['driveline'],project)
    else:
        if chosen!=expected:raise ValueError('Vehicle setup changed; regenerate the template hardpoints and frame mounting plan')
        from shaft_chains import validate
        validate(definition,project['Components'])
    return definition


def _read_template_input(project, *, packaging=False):
    from mvp_inventory import ValidatedConfiguration
    catalog=read(Path(__file__).with_name('template_catalog.json'))
    selection=ValidatedConfiguration(catalog,project)
    from wheel_body_roles import assignments as wheel_body_assignments
    reviewed_wheels=[]
    for component in project['Components']:
        if (component.get('MvpRole') in ('fl_wheel','fr_wheel','rl_wheel','rr_wheel') and
                wheel_body_assignments(component) is not None):
            reviewed_wheels.append(component.get('Name') or component['MvpRole'])
    reviewed=reviewed_template(project)
    driveline=project.get('Driveline') or (reviewed or {}).get('driveline')
    if driveline:selection=ValidatedConfiguration(catalog,project|dict(Driveline=driveline))
    selection.require_component_roles(project['Components'],driveline)
    source,attachment_fallbacks=package_source(project,reviewed,check_physical=packaging)
    if packaging:require_fallback_review(project,attachment_fallbacks)
    definition=_definition_for_source(source,reviewed,attachment_fallbacks)
    if packaging:
        rack=definition.get('steering') or {}
        if (rack.get('kind')=='translating_rack' and rack.get('fixed_housing_member') is None
                and not definition.get('fixed_mounts',{}).get(rack['component'])):
            raise ValueError('Steering rack housing has no chassis attachment. In Suspension Setup select Fixed CAD housing '
                             'for a fixed housing occurrence, or review the housing mounts in Fasteners.')
    if reviewed_wheels and 'wheel_support_reuse_kg' in definition.get('parameters',{}):
        raise ValueError(', '.join(reviewed_wheels)+': clear wheel_support_reuse_kg to preserve reviewed CAD wheel masses')
    rewritten=((project.get('JointWorkspace') or {}).get('Mode')=='authored' or project.get('Driveline')
               or any(mode(c) for c in project['Components']) or attachment_fallbacks)
    raw=canonical(definition) if rewritten else Path(project['TemplateDefinitionPath']).read_bytes()
    if read_bytes(raw)!=definition:raise ValueError('Template changed during intake')
    return definition,raw,source,attachment_fallbacks


@dataclass(frozen=True, slots=True, init=False)
class ValidatedTemplateInput:
    """Owner-checked graph and source snapshot; saved JSON remains editable data."""
    _json: bytes
    template_bytes: bytes

    def __init__(self,project,*,packaging=False):
        definition,raw,source,fallbacks=_read_template_input(copy.deepcopy(project),packaging=packaging)
        # Generation consumes authored mapping order; canonical hashing is separate.
        frozen=json.dumps(dict(definition=definition,source=source,fallbacks=fallbacks),
                          separators=(',', ':'),allow_nan=False).encode('utf-8')
        object.__setattr__(self,'_json',frozen)
        object.__setattr__(self,'template_bytes',raw)

    def as_tuple(self):
        data=read_bytes(self._json)
        return data['definition'],self.template_bytes,data['source'],data['fallbacks']

    def mount_plan(self):
        definition,_,source,_=self.as_tuple()
        return frame_mount_plan(definition,source['Components'])


def template_input(project,*,packaging=False):
    return ValidatedTemplateInput(project,packaging=packaging)


def definition_for_project(project):
    return template_input(project).as_tuple()[0]


def check_opposing_body_ownership(components, inputs):
    """Identical assembly-space mesh bytes cannot move with opposite suspension corners."""
    corners={}
    for component in components:
        corner,_,kind=(component.get('MvpRole') or '').partition('_')
        if corner not in ('fl','fr','rl','rr') or not kind or component.get('Representation')=='visual_only':
            continue
        corners[corner,kind]=component
    for (corner,kind),left in corners.items():
        if corner not in ('fl','rl'):continue
        right=corners.get((corner[0]+'r',kind))
        if right is None:continue
        def by_digest(owner):
            return {digest:name for name,digest in inputs[owner['Id']].items() if name.lower().endswith('.stl')}
        lhs,rhs=by_digest(left),by_digest(right)
        shared=lhs.keys() & rhs.keys()
        if shared:
            key=min(shared)
            def label(owner,filename):
                geometry=read(Path(owner['GeometryDirectory'])/'geometry.json')
                body=next(r for r in geometry['Meshes'] if r['File']==filename)
                return owner['Name']+' / '+body['Body']
            raise ValueError(f"{len(shared)} coincident CAD body mesh(es) on opposite suspension corners, including "
                             f"{label(left,lhs[key])} and {label(right,rhs[key])}. "
                             "Keep each body on its moving corner in CAD assignment, then refresh tagged CAD.")

def build(project_path,output,cgal=None,save_report=False,source_project_path=None,*,api_variant=None,check_cancel=None,
          validate_only=False):
    output=Path(output).resolve()
    if output.exists():raise FileExistsError('Use a fresh revision directory')
    from frame_harness import build as harness_build
    from frame_harness.progress import emit
    from vehicle_wizard import kinematics as wizard_kinematics
    emit('Check vehicle inputs',completed=0,total=1)
    roots={'worker':Path(__file__).parent,'harness':Path(harness_build.__file__).parent,'kinematics':Path(wizard_kinematics.__file__).parent}
    sources={label+'/'+p.relative_to(root).as_posix():p for label,root in roots.items()
             for p in (list(root.glob('*.py'))+list((root/'lua').glob('*.lua'))) if p.is_file()}
    implementation={name:p.read_bytes() for name,p in sources.items()}
    project=read(project_path)
    saved_project=project_record(read(source_project_path) if source_project_path else project)
    accepted=template_input(project,packaging=True)
    definition,template_bytes,source,attachment_fallbacks=accepted.as_tuple()
    camera=project.get('SeatCamera')
    if camera is not None and not any(comp['Id']==camera.get('ComponentId') for comp in source['Components']):
        raise ValueError('Selected seat camera component is missing from this build. Review Project > Seat camera.')
    profile=profile_bytes=profile_path=None
    if project.get('VehicleCalibration'):
        from vehicle_calibration import calibrated_definition, load as load_calibration, validate_inputs
        profile,profile_bytes,profile_path=load_calibration(project,source_project_path or project_path)
    project_fingerprint=c.fingerprint(saved_project)
    validate_project(project,definition.get('driveline'),attachment_source=source)
    receipt=Path(project.get('FrameBuildReceipt') or '')
    record,archive=completed_build(receipt)
    if record.get('identity')!=project['Identity']:raise ValueError('The calibrated frame belongs to a different project')
    frame=next(v for v in project['Components'] if v['Template']=='calibrated_frame')
    verify_current_frame(frame,record,source);inputs=geometry_inputs(source)
    check_opposing_body_ownership(source['Components'],inputs)
    runtime=build_project(source)
    emit('Check vehicle inputs',completed=1,total=1)
    with zipfile.ZipFile(archive) as z:contents={name:z.read(name) for name in z.namelist()}
    model=project['Identity']['namespace'];prefix='vehicles/'+model+'/'
    _,_,jbeam,frame_dae=layout(record);parts=read_bytes(contents[prefix+jbeam])
    if len(parts)!=1:raise ValueError('Start from a frame-only calibrated package')
    frame_source=contents[prefix+jbeam]
    original=copy.deepcopy(next(iter(parts.values())))
    mounts=frame_mounts(definition)
    if set(mounts)!=set(original.get('cadMountPatches',{})):raise FrameCompatibilityError('Frame mount plan differs; regenerate and calibrate the frame before building this vehicle')
    for name,position in mounts.items():
        if not np.allclose(position,original['cadMountPatches'][name]['position'],atol=1e-7,rtol=0):raise FrameCompatibilityError('Mount moved: '+name)
    plan=accepted.mount_plan()
    if any(original['cadMountPatches'][name].get('mode','short')!=item['mode'] for name,item in plan.items()):
        raise FrameCompatibilityError('Frame mount representation changed; regenerate and calibrate the frame with the current mounting plan')
    reference=record.get('calibration',{}).get('reference',{})
    if profile is not None:
        emit('Review vehicle calibration',completed=0,total=1,detail=profile['name'])
        validate_inputs(profile,source,definition,original,reference,model)
        definition=calibrated_definition(definition,profile)
        template_bytes=canonical(definition)
        emit('Review vehicle calibration',completed=1,total=1,detail=profile['name']+' matches the current inputs')
    if validate_only:
        return dict(format='beamng.cad.vehicle-readiness', version=1, projectId=project['Identity']['id'],
                    components=len(project['Components']), geometryInputs=len(inputs), frameCompatible=True,
                    vehicleCalibration=profile['name'] if profile is not None else None,
                    generationExecuted=False, nativeCaptureExecuted=False, runtimeExecuted=False)
    scratch=output.with_name(output.name+'.generation');scratch.mkdir(parents=True,exist_ok=False)
    try:
        from component_representation import physical_project,visual,refit_existing_part
        physical,representation_report=physical_project(runtime,c.read_geometry)
        frame_physical=next(v for v in physical['Components'] if v['Id']==frame['Id'])
        if frame_physical.get('_VisualMass'):
            # Fit combined frame and carried visual moments on the existing graph.
            representation_report['host_mass_fits']={frame['Id']:refit_existing_part(original,c.read_geometry(frame_physical)[1],frame_physical['_VisualMass'])}
        calibrated={'calibration':profile} if profile is not None else {}
        graph,part,wheels,kinematics,devices,meshes,bindings=generate(physical,original,definition,scratch=scratch,cgal=cgal,**calibrated)
        c.write(scratch/'representation.json',representation_report)
        # Frame skin locators must be visible to the support reduction before
        # component meshes and their runtime bindings are emitted.
        original_controllers=original.get('controller',[['fileName']])[1:]
        if original_controllers:
            controllers=part.setdefault('controller',[['fileName']])
            for row in original_controllers:
                if row[0] not in {r[0] for r in controllers[1:]}:
                    controllers.append(row)
        if profile is not None and profile['remove_frame_support_links']:
            from frame_support_reduction import apply
            frame_supports=dict(model=model,chassis_nodes=graph.frame_ids,mounts=graph.mounts)
            reduction=apply(part,frame_supports,reference,profile['remove_frame_support_links'])
            graph.applied_calibration['frame_support_reduction']=reduction
            graph.connection_budget=reduction['connection_budget']
    except Exception as error:
        c.write(scratch/'failure.json',dict(error=str(error),project=str(project_path),frame_receipt=str(receipt)))
        raise ValueError(str(error)+'; generation evidence: '+str(scratch)) from error
    part.pop('slots',None)
    part['information']=dict(name='CAD template vehicle',authors='BeamNG CAD',value=10000)
    part.setdefault('flexbodies',[['mesh','[group]:','nonFlexMaterials']])
    from welded_panel_skin import continuous_sheets, share_member_locators
    contents[prefix+frame_dae]=continuous_sheets(part,contents[prefix+frame_dae],source['Components'],model)
    share_member_locators(part,frame,model)
    skin_regions={row[0]:dict(region_count=len(row[1]['regions']))
                  for row in part.get('controller',[])[1:] if row[0]=='cadSkin'}
    if skin_regions:
        # A saved frame can carry an earlier renderer. The vehicle worker owns
        # the final flexbodies and ships their controller from its recorded sources.
        contents[prefix+'lua/controller/cadSkin.lua']=implementation['harness/lua/cadSkin.lua']
    component_meshes={frame['Id']:[r[0] for r in part['flexbodies'][1:] if isinstance(r,list)]}
    bindings[frame['Id']]=['frame_structure']
    cad_materials={};coilover_render={};coilover_inputs={};wheel_render={};rigid_render={};steering_inputs={}
    fixed_to_frame={v['Id'] for v in source['Components'] if mode(v)=='fixed'}
    for index,comp in enumerate(runtime['Components']):
        if check_cancel:check_cancel()
        emit('Package component meshes',completed=index,total=len(runtime['Components']),detail=comp['Name'])
        owner=comp['Id']
        if owner==frame['Id']:continue
        steering=comp.get('SteeringAppearance') or {}
        road_wheel=(comp.get('MvpRole') or '').endswith('_wheel')
        appearance_input=None
        if owner not in meshes:
            if not visual(comp):raise ValueError('No physical template owns component '+comp['Name'])
            parent=comp.get('VisualParentId')
            if parent not in bindings:raise ValueError('Choose a physical render parent for visual-only component '+comp['Name'])
            meshes[owner],appearance_input=appearance_meshes(comp);bindings[owner]=bindings[parent]
            member=comp.get('VisualParentMemberId')
            if member:
                native=next(v for v in physical['JointWorkspace']['Members'] if v['Id']==member)
                groups={g for v in graph.nodes.values() for g in v['options'].get('group',[]) if g==member+'_structure'}
                if not groups:raise ValueError(comp['Name']+': chosen moving member has no render binding')
                bindings[owner]=sorted(groups)
        rigid_appearance=(owner in fixed_to_frame or comp.get('RigidAppearance') or graph.reports.get(owner,{}).get('render_as_rigid_prop') or owner in graph.fixed_attachment_contract
                          or graph.reports.get(owner,{}).get('allocation_method')=='hardpoint_lumped')
        if steering.get('Enabled') and (not rigid_appearance or coilover_visuals.active(comp) or road_wheel or owner in getattr(graph,'moving_render',{})):
            raise ValueError(comp['Name']+': steering animation requires a rigid accessory appearance')
        names=[]
        rack=getattr(graph,'steering_contract',{})
        if rack.get('fixed_housing_member') is not None and rack['component']==owner:
            from translating_rack import fixed_appearance
            names=[model+'__'+owner+'_mesh_'+str(index) for index in range(len(meshes[owner]))]
            meshes[owner],props,flex,rigid_render[owner]=fixed_appearance(part,rack,meshes[owner],names)
            coilover_visuals.replace_rows(part,[],props,flex)
        elif owner in getattr(graph,'moving_render',{}) and not coilover_visuals.procedural(comp.get('AppearanceCoilover') or {}):
            moving=[]
            for member in graph.moving_render[owner]:
                for mesh in member['meshes']:
                    name=model+'__'+owner+'_mesh_'+str(len(names));names.append(name);moving.append(mesh)
                    part['flexbodies'].append([name,[member['group']],[]])
            meshes[owner]=moving
        elif coilover_visuals.active(comp):
            render_context=dict(template_definition=definition,mass_allocations=graph.mass_allocations,wheels=wheels)
            split,names,props,flex,fit_provenance,contract=coilover_visuals.render(comp,part,render_context,bindings[owner],model+'__'+owner+'_coilover')
            meshes[owner]=split;coilover_inputs[owner]=fit_provenance;coilover_render[owner]=contract
            coilover_visuals.replace_rows(part,[],props,flex)
        else:
            if rigid_appearance and not road_wheel and uses_cad_axis(steering):
                if appearance_input is None:
                    meshes[owner],appearance_input=appearance_meshes(comp)
                steering_inputs[owner]=appearance_input
            for index,(item,_) in enumerate(meshes[owner]):names.append(model+'__'+owner+'_mesh_'+str(index))
            if road_wheel:
                from wheel_visuals import render_component as render_wheel
                corner=comp['MvpRole'].removesuffix('_wheel').upper()
                assigned={body:entry['role'] for body,entry in wheels[corner]['mass_allocation'].get('bodies',{}).items()}
                meshes[owner],flex,wheel_render[owner]=render_wheel(part,corner,meshes[owner],names,comp,
                    overrides=None if assigned else comp.get('WheelVisualRoles'),assigned=assigned)
                part['flexbodies'].extend(flex)
            elif rigid_appearance:
                from rigid_visuals import render as render_rigid
                render_owner=comp['VisualParentId'] if visual(comp) else owner
                meshes[owner],rigid_render[owner]=render_rigid(render_owner,part,graph.mass_allocations,meshes[owner],names,steering)
            else:part['flexbodies'].extend([[name,bindings[owner],[]] for name in names])
        component_meshes[owner]=names
        with tempfile.TemporaryDirectory(prefix='vehicle-mesh-',dir=output.parent) as mesh_scratch:
            path=Path(mesh_scratch)/'mesh.dae';write_dae(path,[(item|{'Id':names[i]},tris) for i,(item,tris) in enumerate(meshes[owner])])
            contents[prefix+owner+'.dae']=path.read_bytes().replace(b'mochi_frame_material',(model+'__template_material').encode())
            cad_materials.update(dae_materials(contents[prefix+owner+'.dae'],prefix))
            contents.update({prefix+name:data for name,data in dae_texture_assets(path).items()})
    materials=read_bytes(contents[prefix+'main.materials.json']);name=model+'__template_material'
    materials[name]=dict(name=name,mapTo=name,**{'class':'Material'},Stages=[dict(baseColorFactor=[.4,.55,.65,1],roughnessFactor=.6)],doubleSided=True,version=1.5)
    materials.update(cad_materials)
    contents[prefix+'main.materials.json']=canonical(materials);contents[prefix+jbeam]=canonical({model:part})
    nodes={name:dict(position=v['position'],mass_kg=v['options']['nodeWeight'],component=graph.owners[name]) for name,v in graph.nodes.items()}
    mass=sum(v['mass_kg'] for v in nodes.values())+sum(w['wheel_mass_kg'] for w in wheels.values())
    expected=0.
    seat_center=None
    for comp in source['Components']:
        cad_meshes,moments,_=c.read_geometry(comp)
        expected+=moments[0]
        if camera is not None and comp['Id']==camera.get('ComponentId'):
            if comp.get('_AttachmentAppearanceOnly'):
                raise ValueError('The seat needs exported physical CAD geometry. Refresh its assignment or choose a different seat.')
            seat_center=seat_camera.bounds_center(cad_meshes)
        del cad_meshes
    numerical_mass=graph.numerical_mass
    if abs(mass-expected-numerical_mass['added_mass_kg'])>max(.005,expected*1e-5):raise ValueError(f'Physical component mass accounting differs: {mass:.9g} vs CAD {expected:.9g} plus declared numerical support mass')
    ref=part['refNodes'][1][0];minimum=min(definition['hardpoints'][corner]['hub'][2]-definition.get('parameters',{}).get('tire_radius_m',.28) for corner in wheels)
    manifest=dict(kind='exported_vehicle',version=1,capabilities=['structure','vehicle','mounts'],model=model,main_part=model,main_jbeam=jbeam,config='base.pc',
                  vehicle_directory='vehicles/'+model,nodes=nodes,explicit_beams=len(beam_table(part)),chassis_nodes=graph.frame_ids,fixed_nodes=[],
                  wheels=wheels,expected_wheel_names=list(wheels),allows_generated_wheel_graph=True,expected_dry_mass_kg=mass,cad_dry_mass_kg=expected,numerical_mass=numerical_mass,spawn_z=.06+nodes[ref]['position'][2]-minimum,
                  device_contract=devices,joints=graph.joints,mounts=graph.mounts,component_parts={v['Id']:model for v in source['Components']},component_meshes=component_meshes,render_bindings=bindings,
                  required_controllers=skin_regions,
                  torsionbars=part.get('torsionbars',[])[1:],collision_policy=graph.collision_policy,
                  component_reports=graph.reports,connection_budget=graph.connection_budget,fixed_attachment_contract=graph.fixed_attachment_contract,rigid_refits=getattr(graph,'rigid_refits',{}),frame_locator_conditioning=getattr(graph,'frame_locator_conditioning',{}),geometry_inputs_sha256=inputs,project_fingerprint=project_fingerprint,
                  mass_allocations=graph.mass_allocations,joint_refits=graph.joint_refits,shaft_chains=graph.shaft_chains,driveline_physics=getattr(graph,'driveline_physics',None),component_roles={v['Id']:v.get('MvpRole') for v in source['Components']},
                  coilover_render=coilover_render,coilover_inputs=coilover_inputs,wheel_render=wheel_render,rigid_render=rigid_render,representation=representation_report,
                  steering_contract=getattr(graph,'steering_contract',None),release_audit=getattr(graph,'release_audit',None),frame_reference=getattr(graph,'frame_reference',{}),alignment=getattr(graph,'alignment',{}),
                  vehicle_template_selection=project.get('MvpTemplates',[]),template_sha256=__import__('hashlib').sha256(template_bytes).hexdigest(),template_definition=definition,kinematics=kinematics,
                  frame_calibration=dict(qualification_status=record.get('qualification_status','diagnostic'),
                      local_mount_reference_qualified=record.get('calibration',{}).get('local_mount_reference_qualified'),
                      limitations=record.get('limitations',[])),
                  limitations=['Synthetic/provisional hardware parameters; native acceptance does not establish real vehicle performance or fracture behavior.',
                               graph.collision_policy['limitation'],
                               'Slender locating rods, coilovers and articulated halfshafts use endpoint mass approximations. Suspension arms default to mechanical hardpoints only; consult component reports for CAD COM/inertia approximation errors.',
                               'Translating rack uses provisional rail stiffness and actuator force; verify native motion before qualification.' if definition.get('steering') else
                               'Steering uses equivalent variable-length tie actuators.'])
    if steering_inputs:manifest['appearance_inputs']=steering_inputs
    if any(k in definition.get('parameters',{}) for k in ('wishbone_frequency_hz','wishbone_damping_budget','wishbone_shared_edge_fit','numerical_step_limit','coupled_front_frequency_hz','conditioned_frame_frequency_hz','front_load_path_frequency_hz','frame_pivot_priority')):
        from numerical_revision import apply_conditioning
        apply_conditioning(part,manifest,definition['parameters'].get('wishbone_frequency_hz',400.),definition['parameters'].get('wishbone_frequency_members','all'),definition['parameters'].get('frame_pivot_priority',1.),definition['parameters'].get('conditioned_frame_frequency_hz'),definition['parameters'].get('front_load_path_frequency_hz'))
        contents[prefix+jbeam]=canonical({model:part})
    if 'frame_refinement_frequency_hz' in definition.get('parameters',{}):
        from numerical_revision import apply_conditioning
        apply_conditioning(part,manifest,definition['parameters'].get('wishbone_frequency_hz',400.),frame_priority=definition['parameters'].get('frame_refinement_pivot_priority',1.),frame_frequency=definition['parameters']['frame_refinement_frequency_hz'],frame_only=True)
        contents[prefix+jbeam]=canonical({model:part})
    if 'fixed_damping_step_limit' in definition.get('parameters',{}):
        from fixed_strain_damping import apply as apply_fixed_damping
        apply_fixed_damping(part,manifest,definition['parameters']['fixed_damping_step_limit'])
        contents[prefix+jbeam]=canonical({model:part})
    if 'rigid_stiffness_growth_factor' in definition.get('parameters',{}):
        from monotone_rigidity import apply as apply_stiffness_growth
        apply_stiffness_growth(part,manifest,definition['parameters']['rigid_stiffness_growth_factor'],definition['parameters'].get('rigid_stiffness_growth_limit',3.6),definition['parameters'].get('rigid_stiffness_growth_selection','front'))
        contents[prefix+jbeam]=canonical({model:part})
    if 'wishbone_filtered_damping_ratio' in definition.get('parameters',{}):
        from filtered_strain_damping import apply as apply_strain_damping
        apply_strain_damping(part,manifest,definition['parameters']['wishbone_filtered_damping_ratio'],definition['parameters'].get('wishbone_damping_cutoff_hz',25.),definition['parameters'].get('filtered_strain_step_limit',3.2))
        contents[prefix+jbeam]=canonical({model:part})
    if 'wishbone_angular_ratio' in definition.get('parameters',{}):
        from angular_arms import apply as apply_angular_arms
        apply_angular_arms(part,manifest,definition['parameters']['wishbone_angular_ratio'],definition['parameters'].get('wishbone_angular_mode','parallel'),definition['parameters'].get('wishbone_angular_members','all'))
        contents[prefix+jbeam]=canonical({model:part})
    if 'brake_reaction_hardpoint_corners' in definition.get('parameters',{}):
        from brake_reaction import apply as apply_brake_routing
        apply_brake_routing(part,manifest,definition['parameters']['brake_reaction_hardpoint_corners'],definition['parameters'].get('brake_reaction_inertia_fraction',.95))
        contents[prefix+jbeam]=canonical({model:part})
    rigidity_plan_path=definition.get('parameters',{}).get('rigidity_mass_plan_path')
    if rigidity_plan_path:
        rigidity_plan_path=external_file(rigidity_plan_path)
        from rigidity_mass_plan import apply as apply_rigidity_mass
        rigidity_plan_bytes=Path(rigidity_plan_path).read_bytes()
        apply_rigidity_mass(part,manifest,json.loads(rigidity_plan_bytes),definition['parameters'].get('rigidity_mass_added_limit_kg',30.))
        numerical_mass=manifest['numerical_mass'];wheels=manifest['wheels']
        contents[prefix+jbeam]=canonical({model:part})
    if 'wheel_support_reuse_kg' in definition.get('parameters',{}):
        from wheel_support_reuse import apply as apply_wheel_support_reuse
        apply_wheel_support_reuse(part,manifest,definition['parameters']['wheel_support_reuse_kg'])
        numerical_mass=manifest['numerical_mass'];wheels=manifest['wheels']
        contents[prefix+jbeam]=canonical({model:part})
    if seat_center is not None:
        seat_camera.attach(part,graph.nodes,seat_center,camera.get('HeightM'))
        contents[prefix+jbeam]=canonical({model:part})
    provenance={'frame-receipt.json':receipt.read_bytes(),'frame-source.jbeam':frame_source,
                'template.json':template_bytes}
    if profile is not None:
        report=graph.applied_calibration
        manifest['vehicle_calibration']=dict(name=profile['name'],sha256=project['VehicleCalibration']['Sha256'],
                                            settings={key: profile[key] for key in ('mass','steering','remove_frame_support_links')},
                                            applied=report)
        manifest['frame_calibration'].update(qualification_status='diagnostic',local_mount_reference_qualified=False)
        manifest['limitations'].append('Reviewed vehicle calibration applies to this physical input set. Vehicle parity checks do not establish physical damage qualification.')
        if 'frame_tear_extension_ratio' in profile:
            from vehicle_calibration import apply_frame_tearing
            ratio=profile['frame_tear_extension_ratio']
            manifest['vehicle_calibration']['settings']['frame_tear_extension_ratio']=ratio
            report['frame_tearing']=apply_frame_tearing(part,graph.frame_ids,nodes,ratio)
            manifest['limitations'].append('Frame tear extension is a reviewed simulation parameter. CAD tensile elongation, weld tearing and crash response remain unqualified.')
            contents[prefix+jbeam]=canonical({model:part})
        if 'angular_brace_limits' in profile:
            from vehicle_calibration import apply_angular_brace_limits
            limits=profile['angular_brace_limits']
            report['limited_angular_braces']=apply_angular_brace_limits(part,model,limits)
            manifest['vehicle_calibration']['settings']['angular_brace_limits']=limits
            manifest['limitations'].append('Selected numerical brace torque limits describe distortion of the simulated mechanism. Actual hardware failure torques remain unmeasured.')
            contents[prefix+jbeam]=canonical({model:part})
        provenance['vehicle-calibration.json']=profile_bytes
    if rigidity_plan_path:provenance['rigidity-mass-plan.json']=rigidity_plan_bytes
    for owner,report in graph.reports.items():
        if report.get('allocation_method')=='hardpoint_lumped':
            manifest['limitations'].append(f"{owner}: mechanical hardpoints retain {report['target_mass_kg']:.6f} kg CAD arm mass before numerical support additions; COM error {report['com_error_m']*1000:.3f} mm, inertia error {report['inertia_relative_error']:.1%}. Mass moments are approximate and not qualified.")
    manifest['limitations'].append('Spring preload is calculated automatically from assembled support loads. Coilover free length and installed preload are not supplied; ride height and corner weights remain provisional.')
    if any(w['ride_reference']['kind']=='level_axle_plane' for w in wheels.values()):
        manifest['limitations'].append('Automatic preload uses a common left/right hub height on each axle. The free CAD mating pose is retained for geometry, not used as four independent loaded ride positions. Without an explicit axle ride height, the mean captured hub height is a provisional reference; tie lengths and alignment are unchanged.')
    missing_springs=[corner for corner,w in wheels.items() if not w.get('coilover_spring')]
    if missing_springs:
        manifest['limitations'].append('Automatic spring-rate fallback is active for '+', '.join(missing_springs)+'. Enter the real spring settings before physical qualification; opposite-side settings are not inferred.')
    if manifest['frame_locator_conditioning'].get('patches'):
        manifest['limitations'].append(manifest['frame_locator_conditioning']['scope'])
        manifest['frame_calibration'].update(qualification_status='diagnostic',local_mount_reference_qualified=False)
    if manifest['frame_reference']:
        manifest['limitations'].append(manifest['frame_reference']['scope'])
        manifest['frame_calibration'].update(qualification_status='replaced_by_rigid_reference',local_mount_reference_qualified=False)
    if definition.get('diagnostic_assumptions'):
        manifest['limitations'].extend(definition['diagnostic_assumptions'])
        manifest['diagnostic_scope']='Initial CAD vehicle integration; physical qualification is pending'
    if numerical_mass['added_mass_kg']:
        manifest['limitations'].append(f"Numerical support mass adds {numerical_mass['added_mass_kg']:.6f} kg beyond CAD mass. Mass/COM/inertia and suspension loading are therefore not material-equivalent to CAD.")
    if definition.get('fixed_shafts'):
        manifest['limitations'].append('Explicitly fixed CAD shaft sections retain their rigid placement and mass; ideal powertrain transfers torque without shaft spin animation or articulated shaft failure.')
    if definition.get('fixed_panel_components'):
        manifest['limitations'].append('Listed panel attachments are rigid for this integration preview. Panel breakaway is disabled; saved native bolt definitions are not qualified by this build.')
    manifest['frame_attachments']={v['Id']:mode(v) for v in saved_project['Components'] if mode(v)}
    manifest['attachment_fallbacks']=attachment_fallbacks
    for name in record.get('calibration_files_sha256',{}):provenance[name]=(receipt.parent/name).read_bytes()
    current=read(project_path)
    current_definition,current_template,current_source,current_fallbacks=template_input(current).as_tuple()
    if profile is not None:
        if current.get('VehicleCalibration')!=project['VehicleCalibration'] or profile_path.read_bytes()!=profile_bytes:
            raise ValueError('Vehicle calibration changed during generation')
        current_template=canonical(calibrated_definition(current_definition,profile))
    if inputs!=geometry_inputs(current_source) or current_fallbacks!=attachment_fallbacks:
        raise ValueError('CAD changed during vehicle generation')
    for comp in current_source['Components']:
        owner=comp['Id']
        if owner in steering_inputs and appearance_meshes(comp)[1]!=steering_inputs[owner]:
            raise ValueError(comp['Name']+': steering wheel appearance changed during packaging')
    original_components={comp['Id']:comp for comp in project['Components']}
    for comp in current['Components']:
        owner=comp['Id']
        previous=original_components.get(owner,{})
        if (comp.get('AppearanceCoilover')!=previous.get('AppearanceCoilover')
                or owner in coilover_inputs and coilover_visuals.inputs(comp)[1]!=coilover_inputs[owner]):
            raise ValueError('Coilover appearance changed during packaging')
    if (current_template!=template_bytes or c.fingerprint(current)!=c.fingerprint(project)
            or project_fingerprint!=c.fingerprint(project_record(read(source_project_path or project_path)))):
        raise ValueError('Project/template changed during vehicle generation')
    if completed_build(receipt)[0]!=record:raise ValueError('Calibrated frame changed during vehicle generation')
    if any(p.read_bytes()!=implementation[name] for name,p in sources.items()):raise ValueError('Generator implementation changed during vehicle generation')
    if rigidity_plan_path and Path(rigidity_plan_path).read_bytes()!=rigidity_plan_bytes:raise ValueError('Numerical mass plan changed during generation')
    for name,data in implementation.items():provenance['generator/'+name]=data
    for report in scratch.glob('*/report.json'):provenance['components/'+report.parent.name+'.json']=report.read_bytes()
    targets=numerical_mass['nodes']
    below_target=sorted(node for node,row in targets.items()
                        if manifest['nodes'][node]['mass_kg']+1e-9<row['target_kg'])
    numerical_mass['below_target_nodes']=below_target
    loaded_count=len(targets)
    at_target=loaded_count-len(below_target)
    mass_summary=(f"CAD {manifest['cad_dry_mass_kg']:.3f} kg | numerical support {numerical_mass['added_mass_kg']:.3f} kg"
                  f" | dry mass {manifest['expected_dry_mass_kg']:.3f} kg | loaded nodes meeting their weight target {at_target}/{loaded_count}")
    emit('Package mass',detail=mass_summary)
    print(mass_summary,flush=True)
    origin='CAD geometry with reported numerical support mass and provisional rigid components' if numerical_mass['added_mass_kg'] else 'Native CAD frame calibration with CAD-mass template components'
    if manifest['frame_reference']:origin+='; numerical rigid-frame reference'
    packaged_project=with_packaged_appearance(saved_project,source['Components'],steering_inputs)
    manifest['project_fingerprint']=c.fingerprint(packaged_project)
    if check_cancel:check_cancel()
    if api_variant is not None:
        contents[prefix+jbeam]=canonical({model:part})
        manifest['api_variant']=dict(api_variant)
    result=package_revision(output,packaged_project,manifest,contents,provenance,receipt,origin)
    if not save_report:
        if scratch.resolve().parent!=output.parent or scratch.name!=output.name+'.generation':raise ValueError('Unsafe diagnostic cleanup path')
        shutil.rmtree(scratch)
    emit('Vehicle generation finished',completed=1,total=1,outcome='succeeded')
    return result


def read_bytes(value):return json.loads(value)
