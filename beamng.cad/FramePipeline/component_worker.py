"""Worker entry point for previewing and packaging owned components."""
from __future__ import annotations
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import components as c
from build_static_frame import completed_build, digest, validate_package
from package_identity import layout, validate_identity
from prepare_frame import dae_materials
from appearance_textures import dae_texture_assets
from frame_harness.build import node_table, beam_table
from frame_harness.cad import read_bodies
from capture_bindings import bound_files, external_file
from frame_attachments import (active_points, build_project, component_mount_points, mode, package_source,
                               project_record, reviewed_template, validate as validate_frame_attachments, welded)
import numpy as np


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def progress(phase,completed,total):print('CAD_PROGRESS '+json.dumps(dict(phase=phase,completed=completed,total=total)),flush=True)


def geometry_inputs(project):
    result={}
    physical=list(project['Components'])
    if (project.get('JointWorkspace') or {}).get('Mode')=='authored':physical+=project['JointWorkspace'].get('Members',[])
    for component in physical:
        if component.get('_AttachmentAppearanceOnly'):
            from vehicle_revisions import appearance_meshes
            result[component['Id']]=appearance_meshes(component)[1]
            continue
        root=Path(component['GeometryDirectory']).resolve();geometry=read(root/'geometry.json')
        names=['geometry.json']+[v['File'] for v in geometry['Meshes']]
        if (root/'material-snapshot.json').exists():names.append('material-snapshot.json')
        hashes={}
        for name in names:
            path=(root/name).resolve()
            if path.parent!=root:raise ValueError('CAD input escapes its geometry directory')
            hashes[name]=digest(path)
        if component.get('_AttachmentDefaultFixed'):
            from vehicle_revisions import appearance_meshes
            hashes['_attachment_appearance']=appearance_meshes(component)[1]
        result[component['Id']]=hashes
    return result


def preview(project_path,component_id,output,cgal=None):
    project=read(project_path)
    component, index = assigned_geometry(project, component_id)
    if component.get("Representation") == "visual_only":
        parent, parent_index = assigned_geometry(project, component.get("VisualParentId"))
        if parent['Configuration'] != component['Configuration']:
            raise ValueError(f"wrong_configuration: refresh the physical parent in {component['Configuration']}.")
        if (parent['Id'] == component_id or parent.get('Representation') == 'visual_only'
                or c.read_geometry(parent, geometry_index=parent_index)[1][0] <= 0):
            raise ValueError('missing_parent: choose a physical parent with positive mass for this visual.')
    anchors = [a for a in component_mount_points(project) if a["ComponentId"] == component_id]
    return c.generate_component(component, anchors, Path(output), cgal, geometry_index=index)


def preview_texture_bindings(manifest):
    root = manifest.parent.resolve()
    result = {}
    for source, relative in read(manifest).items():
        staged = (root / relative).resolve()
        if staged.parent != root / "textures" or not staged.is_file():
            raise ValueError(f"missing_texture: recapture the texture for {source}")
        result[str(Path(source))] = staged
    return result


def validate_project(project,driveline=None,attachment_source=None):
    from component_representation import validate
    source = project if attachment_source is None else attachment_source
    validate_frame_attachments(source)
    active_anchors, active_connections = active_points(source)
    validate(source | dict(Anchors=active_anchors),c.read_geometry)
    validate_identity(project['Identity']);seen=set();ids=set()
    from mvp_inventory import configuration
    from driveline import SHAFT_ROLE
    driveline=project.get('Driveline') or driveline
    _,active_roles,_=configuration(read(HERE/'template_catalog.json'),project|dict(Driveline=driveline))
    drive_owners={e['component'] for table in ('endpoints','shafts','devices') for e in (driveline or {}).get(table,[])}
    shaft_owners={s['component'] for s in (driveline or {}).get('shafts',[])}
    body_owners={v['Id'] for v in source['Components'] if not v.get('_AttachmentAppearanceOnly')}
    for component in project['Components']:
        if component.get('MvpRole')==SHAFT_ROLE and component['Id'] not in shaft_owners:
            raise ValueError(component['Name']+': bind this Driveshaft CAD group to a shaft in Driveline before packaging')
        if component.get('MvpRole') and component['MvpRole'] not in active_roles and component['Id'] not in drive_owners:raise ValueError(component['Name']+': tagged outside the current vehicle setup. Change the setup or revise this assignment before packaging.')
        if component['Id'] in ids:raise ValueError('Duplicate component identity')
        ids.add(component['Id'])
        bodies=set(component.get('BodyIds') or [])
        if (not bodies and component['Id'] in body_owners) or seen&bodies:raise ValueError('Each selected CAD body must have exactly one component owner')
        seen.update(bodies)
    anchors={a['Id']:a for a in project['Anchors']}
    if len(anchors)!=len(project['Anchors']):raise ValueError('Duplicate anchor identity')
    geometry_hashes={}
    active_owners={v['Id']:v for v in source['Components']}
    for anchor in active_anchors:
        if anchor['ComponentId'] not in active_owners or anchor.get('Status')!='resolved':raise ValueError('Unresolved or orphaned mounting point: '+anchor['Name'])
    for connection in source['Connections']:
        if connection['AnchorA'] not in anchors or connection['AnchorB'] not in anchors:raise ValueError('Connection has a missing mounting point')
    if len({v['Id'] for v in source['Connections']})!=len(source['Connections']):raise ValueError('Connections need independent identities')
    if len({tuple(sorted((v['AnchorA'],v['AnchorB']))) for v in source['Connections']})!=len(source['Connections']):raise ValueError('Duplicate connection between the same mounting points')
    from auto_connect import validate_saved_connection
    for connection in active_connections:
        validate_saved_connection(connection,anchors[connection['AnchorA']],anchors[connection['AnchorB']],active_owners,geometry_hashes)


class FrameCompatibilityError(ValueError):
    """The selected calibrated frame cannot be reused with these inputs."""


def same_frame_mesh(current, calibrated):
    if current.shape != calibrated.shape:
        return False
    if np.allclose(current, calibrated, atol=2e-8, rtol=1e-7):
        return True

    from auto_connect import sorted_facets
    return np.allclose(sorted_facets(current, preserve_winding=True),
                       sorted_facets(calibrated, preserve_winding=True), atol=2e-8, rtol=1e-7)


def verify_current_frame(component,record,project=None):
    if not record.get('calibration'):raise FrameCompatibilityError('Select a CAD-calibrated frame package first')
    source=Path(record['calibration']['generation'])/'source'
    original=external_file(source/'cad_source.dae')
    expected=record['calibration']['input_sha256'].get('cad_source.dae')
    if not original.is_file() or digest(original)!=expected:raise FrameCompatibilityError('Frame CAD snapshot is unavailable or changed; regenerate the calibrated frame')
    original_bodies={b.name:b for b in read_bodies(original)}
    weld_source=source/'welded-panels.json'
    weld_hash=record['calibration']['input_sha256'].get(weld_source.name)
    if weld_hash:
        weld_source=external_file(weld_source)
        if not weld_source.is_file() or digest(weld_source)!=weld_hash:
            raise FrameCompatibilityError('Welded-panel calibration snapshot changed; recalibrate the frame')
        snapshot=read(weld_source)
        saved=snapshot['panels']
    else:snapshot={};saved=[]
    if saved or (project and any(welded(c) for c in project['Components'])):
        from welded_panels import matching_fingerprints
        if not matching_fingerprints(project,snapshot):
            raise FrameCompatibilityError('Welded panels or their material changed; regenerate and calibrate the frame')
        for panel in saved:original_bodies.pop(panel['body'])
    meshes,_,geometry=c.read_geometry(component)
    if set(original_bodies)!={r['Id'] for r,_ in meshes}:raise FrameCompatibilityError('Frame ownership changed; recalibrate the frame first')
    for record,triangles in meshes:
        body=original_bodies[record['Id']]
        vertices=body.vertices[body.faces]
        if not same_frame_mesh(triangles,vertices):raise FrameCompatibilityError('Frame geometry moved or changed; recalibrate the frame first')
    native=read(Path(component['GeometryDirectory'])/'material-snapshot.json')
    previous=read(external_file(source/'material-snapshot.json'))
    if saved:previous['bodies']=[b for b in previous['bodies'] if b['body_id'] in original_bodies]
    if native!=previous:raise FrameCompatibilityError('Frame material assignments changed; recalibrate the frame first')


def build(project_path,output,cgal=None,source_project_path=None):
    from frame_attachments import require_fallback_review
    intake=read(project_path)
    saved_project=project_record(read(source_project_path) if source_project_path else intake)
    reviewed=reviewed_template(intake)
    project,attachment_fallbacks=package_source(intake,reviewed,check_physical=True)
    require_fallback_review(intake,attachment_fallbacks)
    validate_project(intake,attachment_source=project);output=Path(output).resolve()
    if project.get('LimitStraps'):raise ValueError('Use vehicle generation to package suspension limit straps')
    if project.get('Driveline'):raise ValueError('Use vehicle generation for a driveline graph; a component-only package cannot preserve its torque topology')
    if output.exists():raise FileExistsError('Use a fresh component build directory')
    frame=next((v for v in project['Components'] if v['Template']=='calibrated_frame'),None)
    if frame is None:raise ValueError('Add the calibrated frame before packaging components')
    if sum(v['Template']=='calibrated_frame' for v in project['Components'])!=1:raise ValueError('Select exactly one calibrated frame')
    receipt=Path(project.get('FrameBuildReceipt') or project.get('LastBuildReceipt',''))
    record,archive=completed_build(receipt)
    if record.get('identity')!=project['Identity']:raise ValueError('Package this project\'s calibrated frame first')
    source=project;inputs=geometry_inputs(source)
    verify_current_frame(frame,record,project)
    project=build_project(source)
    output.mkdir();model=project['Identity']['namespace'];vehicle=output/'vehicles'/model;vehicle.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            target=(output/name).resolve()
            if not target.is_relative_to(vehicle):raise ValueError('Frame package escapes vehicle directory')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(name))
    _,_,main_jbeam,_=layout(record);frame_parts=read(vehicle/main_jbeam)
    provenance=output/'provenance';provenance.mkdir()
    shutil.copy2(receipt,provenance/'frame-receipt.json')
    shutil.copy2(vehicle/main_jbeam,provenance/'frame-source.jbeam')
    for name in [*record.get('calibration_files_sha256',{}),*(['identity/source.jbeam'] if record.get('identity_export') else [])]:
        provenance_source=(receipt.parent/name).resolve();target=(provenance/name).resolve()
        if not provenance_source.is_relative_to(receipt.parent) or not target.is_relative_to(provenance):raise ValueError('Invalid frame provenance path')
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(provenance_source,target)
    provenance_files={p.relative_to(output).as_posix():digest(p) for p in provenance.rglob('*') if p.is_file()}
    if len(frame_parts)!=1:raise ValueError('Select a frame-only package as the component foundation')
    main=next(iter(frame_parts.values()));parts={frame['Id']:main};reports={};total=len(project['Components'])
    from component_representation import physical_project,refit_existing_part
    physical,representation_report=physical_project(project,c.read_geometry)
    physical_components={v['Id']:v for v in physical['Components']}
    if physical_components[frame['Id']].get('_VisualMass'):
        representation_report['host_mass_fits']={frame['Id']:refit_existing_part(main,c.read_geometry(physical_components[frame['Id']])[1],physical_components[frame['Id']]['_VisualMass'])}
    # Declare a whole-component render binding when creating the physical
    # baseline. Later appearance revisions never need to edit node groups.
    frame_nodes=node_table(main)
    for row in main['nodes'][1:]:
        if isinstance(row,list):
            if not isinstance(row[-1],dict):row.append({})
            existing=frame_nodes[row[0]]['options'].get('group',[])
            if isinstance(existing,str):existing=[existing]
            row[-1]['group']=list(dict.fromkeys([*existing,model+'__frame_visual']))
    mounts=component_mount_points(project)
    for i,component in enumerate(project['Components'],1):
        progress('Generate components',i-1,total)
        if component['Id']==frame['Id']:continue
        effective=physical_components.get(component['Id'],component)
        part,report=c.generate_component(effective,[a for a in mounts if a['ComponentId']==component['Id']],output/'components'/component['Id'],cgal)
        parts[component['Id']]=part;reports[component['Id']]=report
    visual_groups=c.bind_weightless_visuals(parts,reports)
    progress('Mounting and stability',0,1)
    stiff_panel_owners={owner for owner,report in reports.items() if report.get('settings',{}).get('method')=='stiff_panel'}
    groups,screen=c.attach(parts,mounts,project['Connections'],project_assembly=True,stiff_panel_owners=stiff_panel_owners)
    # Resolve the full graph before assigning file/slot names, so named anchors
    # are independent of project namespace and generated hull node numbers.
    from package_identity import remap
    mapping={}
    mapping.update({g:model+'__'+g for g in visual_groups})
    for owner,part in parts.items():
        if owner==frame['Id']:continue
        mapping[owner]=model+'__'+owner;mapping[owner+'_structure']=model+'__'+owner+'_structure'
        mapping.update({n:model+'__'+n for n in node_table(part)})
        for row in part.get('flexbodies',[])[1:]:
            if isinstance(row,list):mapping[row[0]]=model+'__'+row[0]
        for row in part.get('props',[])[1:]:
            if isinstance(row,list):mapping[row[1]]=model+'__'+row[1]
    for group in groups:
        if group['group']:mapping[group['group']]=model+'__'+group['group']
    main['slots']=[['type','default','description']]+[[model+'__'+v['Id'],model+'__'+v['Id'],v['Name']] for v in project['Components'] if v['Id']!=frame['Id']]
    part_names={frame['Id']:model};frame_files=[];cad_materials={}
    for component in project['Components']:
        owner=component['Id'];part=remap(parts[owner],mapping,model,model)
        name=model if owner==frame['Id'] else model+'__'+owner;part_names[owner]=name
        c.write(vehicle/(name+'.jbeam'),{name:part})
        if owner!=frame['Id']:
            import xml.etree.ElementTree as ET
            root=ET.parse(output/'components'/owner/'component.dae')
            local=dict(mapping)
            for element in root.iter():
                for key in ('id','name','symbol','material'):
                    value=element.get(key)
                    if value:local.setdefault(value,model+'__'+owner+'__'+value)
            local['mochi_frame_material']=model+'__component_material'
            for element in root.iter():
                for key,value in list(element.attrib.items()):
                    if key in ('id','name','symbol','material'):element.set(key,local.get(value,value))
                    elif value.startswith('#'):element.set(key,'#'+local.get(value[1:],value[1:]))
                if element.tag.endswith('}init_from') and element.text in local:element.text=local[element.text]
            root.write(vehicle/(name+'.dae'),encoding='utf-8',xml_declaration=True)
            for asset,data in dae_texture_assets(output/'components'/owner/'component.dae').items():(vehicle/asset).write_bytes(data)
            cad_materials.update(dae_materials((vehicle/(name+'.dae')).read_bytes(),'vehicles/'+model))
    # Every component uses the generator's neutral visual material with a project namespace.
    material_name=model+'__component_material'
    materials=read(vehicle/'main.materials.json');materials[material_name]={'name':material_name,'mapTo':material_name,'class':'Material','Stages':[{'baseColorFactor':[.45,.48,.52,1]}],'doubleSided':True,'version':1.5}
    materials.update(cad_materials)
    c.write(vehicle/'main.materials.json',materials)
    nodes={};explicit=0
    for owner,part in parts.items():
        for n,value in node_table(part).items():nodes[mapping.get(n,n)]={'position':value['position'],'mass_kg':value['options']['nodeWeight'],'component':owner}
        explicit+=len(beam_table(part))
    groups=[g|{'group':mapping.get(g['group'],g['group']),'edges':[[mapping.get(n,n) for n in edge] for edge in g['edges']]} for g in groups]
    minimum=min(n['position'][2] for n in nodes.values())
    expected_mass=sum(c.read_geometry(comp)[1][0] for comp in source['Components'])
    actual_mass=sum(n['mass_kg'] for n in nodes.values())
    if abs(actual_mass-expected_mass)>max(.005,expected_mass*1e-5):raise ValueError('Physical component mass differs from the requested CAD/custom mass')
    ref=main['refNodes'][1][0]
    files={p.relative_to(output).as_posix():digest(p) for p in vehicle.rglob('*') if p.is_file()}
    manifest={'kind':'exported_vehicle','version':1,'capabilities':['structure','mounts'],'model':model,'main_part':model,'main_jbeam':main_jbeam,'config':'base.pc','vehicle_directory':'vehicles/'+model,
              'nodes':nodes,'explicit_beams':explicit,'fixed_nodes':[],'chassis_nodes':list(node_table(main)),
              'expected_dry_mass_kg':sum(n['mass_kg'] for n in nodes.values()),'expected_wheel_names':[],'wheels':{},
              'spawn_z':.1+nodes[ref]['position'][2]-minimum,'files':files,'mounts':groups,'component_parts':part_names,
              'project_fingerprint':c.fingerprint(saved_project),'geometry_inputs_sha256':inputs,'frame_receipt':str(receipt),'frame_zip_sha256':record['zip_sha256'],
              'screening':screen,'component_reports':reports,'representation':representation_report,'component_roles':{v['Id']:v.get('MvpRole') for v in project['Components']},'vehicle_template_selection':project.get('MvpTemplates') or [],
              'provenance_files':provenance_files,'limitations':['Component stiffness and joint failure loads are prototype tuning, not calibrated rupture behavior.']}
    manifest['frame_attachments']={v['Id']:mode(v) for v in saved_project['Components'] if mode(v)}
    manifest['attachment_fallbacks']=attachment_fallbacks
    steering_inputs={owner:report['steering_appearance_input'] for owner,report in reports.items()
                     if 'steering_appearance_input' in report}
    current=read(project_path)
    current_source,current_fallbacks=package_source(current,reviewed_template(current))
    if (inputs!=geometry_inputs(current_source) or current_fallbacks!=attachment_fallbacks
            or c.fingerprint(current)!=c.fingerprint(intake)
            or c.fingerprint(project_record(read(source_project_path or project_path)))!=c.fingerprint(saved_project)):
        raise ValueError('CAD inputs changed during generation; use a fresh build')
    for component in current_source['Components']:
        owner=component['Id']
        if owner in steering_inputs:
            from vehicle_revisions import appearance_meshes
            if appearance_meshes(component)[1]!=steering_inputs[owner]:
                raise ValueError(component['Name']+': steering wheel appearance changed during packaging')
    _,current_archive=completed_build(receipt)
    if digest(current_archive)!=record['zip_sha256']:raise ValueError('Frame package changed during generation')
    from vehicle_revisions import physical_snapshot
    snapshot=physical_snapshot({name:(output/name).read_bytes() for name in files},manifest)
    manifest['physics_sha256']=snapshot['sha256'];manifest['physics_origin']='CAD-calibrated frame and provisional component physics'
    from steering_visuals import with_packaged_appearance
    packaged_project=with_packaged_appearance(saved_project,source['Components'],steering_inputs)
    manifest['project_fingerprint']=c.fingerprint(packaged_project)
    c.write(output/'physics.snapshot.json',snapshot)
    c.write(output/'manifest.json',manifest);c.write(output/'project.snapshot.json',packaged_project)
    target=output/'work/dist'/ (model+'.zip');target.parent.mkdir(parents=True)
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name in files:z.write(output/name,name)
    result={'format':'truemesh-static-frame-build','version':2,'status':'succeeded','identity':project['Identity'],
            'zip_file':target.relative_to(output).as_posix(),'zip_sha256':digest(target),'component_files':files,
            'component_manifest_sha256':digest(output/'manifest.json'),'component_provenance_sha256':provenance_files,'generation_status':'succeeded','recording_status':'not_run','qualification_status':'diagnostic',
            'parent_receipt':str(receipt),'limitations':manifest['limitations']}
    c.write(output/'static_frame_build.json',result)
    completed_build(output/'static_frame_build.json');progress('Package components',1,1)
    return result


def assigned_geometry(project, component_id):
    component = next((item for item in project['Components'] if item['Id'] == component_id), None)
    if component is None:
        raise ValueError(f'missing_component: reload the project and select the component {component_id!r}.')
    name = component['Name']
    if not component.get('GeometryDirectory'):
        raise ValueError(f'missing_geometry: refresh the tagged bodies for {name}.')
    index_path = Path(component['GeometryDirectory']) / 'geometry.json'
    try:
        index = read(index_path)
    except (OSError, ValueError) as error:
        raise ValueError(f'missing_geometry: refresh the tagged bodies for {name}.') from error
    source = index.get('SourceDocument')
    expected = project.get('SourceDocument')
    configuration = component.get('Configuration')
    meshes = index.get('Meshes') or []
    bodies = component.get('BodyIds') or []
    if (index.get('Format') != 'beamng-cad-frame-geometry' or index.get('Version') != 1
            or index.get('Units') != 'metres' or index.get('CoordinateSystem') != 'assembly'
            or not source or not expected or Path(source) != Path(expected)
            or not configuration or index.get('Configuration') != configuration
            or (index.get('Assignment') or {}).get('Id') != component_id
            or not bodies or sorted(bodies) != sorted(mesh.get('Id', '') for mesh in meshes)):
        raise ValueError(f'wrong_geometry: refresh the tagged bodies for {name} in configuration {configuration}.')
    return component, index


def estimate_component(project, component_id):
    component, index = assigned_geometry(project, component_id)
    triangles, moments, _ = c.read_geometry(component, geometry_index=index)
    return c.suggest(np.concatenate([points for _, points in triangles]), moments[0])


def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['preview','build','suggest','verify','inventory','appearance','vehicle','mount-plan','fork-template','properties','joint-scan','joint-definition','auto-connect','weld-preview','weld-check','acknowledge-mass','frame-current','driveline-check','attachment-review','vehicle-calibration-info'])
    parser.add_argument('--corner-inset',type=float,default=.01);parser.add_argument('--support-distance',type=float,default=.05)
    parser.add_argument('--allow-missing-support',action='store_true',help='Use the frame for panel fastener sites with no CAD support hit')
    parser.add_argument('--strength-basis',choices=['per_beam','whole_fastener'],help='Override the failure force setting on proposed automatic fasteners')
    extension = parser.add_mutually_exclusive_group()
    extension.add_argument('--release-extension-m', type=float, help='Set a positive additional stretch (metres) on proposed short breakable links')
    extension.add_argument('--clear-release-extension', action='store_true', help='Use force-only release on proposed short links')
    parser.add_argument('--project',type=Path);parser.add_argument('--component');parser.add_argument('--output',type=Path);parser.add_argument('--cgal')
    parser.add_argument('--source-project',type=Path)
    parser.add_argument('--calibration-record',type=Path)
    parser.add_argument('--attachment-report',type=Path)
    parser.add_argument('--mounts-only',action='store_true',help='Verify attachments, including release, on either a component or complete vehicle package')
    parser.add_argument('--spawn-only',action='store_true',help='Check spawn from the original archive in an isolated profile')
    parser.add_argument('--manifest',type=Path);parser.add_argument('--game');parser.add_argument('--profile');parser.add_argument('--repeats',type=int,default=3);parser.add_argument('--cancel-file');parser.add_argument('--save-report',action='store_true')
    parser.add_argument('--texture-bindings', type=Path)
    args=parser.parse_args()
    if args.cancel_file:os.environ['BEAMNG_CAD_CANCEL']=args.cancel_file
    if args.action=='vehicle-calibration-info':
        if not args.calibration_record or not args.output:
            parser.error('Vehicle calibration review requires --calibration-record and --output')
        from hashlib import sha256
        from vehicle_calibration import parse
        raw=args.calibration_record.read_bytes()
        c.write(args.output,dict(Name=parse(raw)['name'],Sha256=sha256(raw).hexdigest()))
        return
    if args.action=='verify':
        if not args.manifest or not args.game or not (args.profile or args.spawn_only):
            parser.error('verify requires --manifest, --game and either --profile or --spawn-only')
        if args.spawn_only:
            if args.mounts_only:parser.error('Choose one verification mode')
            from verification_receipts import check_archive_spawn
            evidence,path=check_archive_spawn(args.manifest,args.game)
            print('Exact archive spawn '+evidence['status']+'. Evidence: '+str(path),flush=True)
            if evidence['status']!='passed':
                raise ValueError(evidence['completion'].get('reason') or '; '.join(evidence['archive_issues']) or 'Exact archive spawn failed')
            return
        completed_build(args.manifest.parent/'static_frame_build.json')
        is_vehicle='vehicle' in read(args.manifest).get('capabilities',[])
        if is_vehicle and not args.mounts_only:
            from frame_harness.vehicle import run_acceptance
            from frame_harness.models import HarnessProject
            project=HarnessProject(game=Path(args.game),userpath=Path(args.profile),source=args.manifest.parent,runs=args.manifest.parent/'tests')
            result=run_acceptance(args.manifest,project=project,save_report=args.save_report)
            from verification_receipts import record_vehicle_check
            record_vehicle_check(args.manifest,args.manifest.parent/'tests/acceptance.json','acceptance')
            if result['status']!='passed':raise ValueError('Vehicle acceptance failed; inspect tests/acceptance.json')
            return
        if args.project and not read(args.manifest).get('physics_sha256'):
            current=read(args.project);manifest=read(args.manifest)
            if c.fingerprint(current)!=manifest.get('project_fingerprint') or geometry_inputs(current)!=manifest.get('geometry_inputs_sha256'):
                raise ValueError('CAD geometry, materials or resolved mounting points changed. Package the current components before verification.')
        if args.repeats<1 or args.repeats>10:parser.error('repeats must be between 1 and 10')
        from frame_harness.component_tests import verify
        result=verify(args.manifest,args.game,args.profile,args.repeats,save_report=args.save_report)
        receipt=args.manifest.parent/'static_frame_build.json'
        record,_=completed_build(receipt)
        record.update(mounting_recording_status=result['recording_status'],mounting_qualification_status=result['qualification_status'],
                      mounting_verification_sha256=digest(args.manifest.parent/'component-verification.json'))
        if not is_vehicle:record.update(recording_status=result['recording_status'],qualification_status=result['qualification_status'])
        c.write(receipt,record)
        if result['status']!='passed':raise ValueError(result.get('reason') or 'Component verification failed; inspect component-verification.json')
        return
    if not args.project or not args.output:parser.error('Generation requires --project and --output')
    if args.action=='attachment-review':
        from frame_attachments import pending_fallbacks
        project=read(args.project)
        _,report=package_source(project,reviewed_template(project),check_physical=True)
        c.write(args.output,dict(AttachmentFallbacks=report,PendingFallbacks=pending_fallbacks(project,report)))
    elif args.action=='frame-current':
        project=read(args.project)
        from full_vehicle_worker import template_input
        from vehicle_templates import frame_mount_plan
        # Definition errors must be resolved before spending time on calibration.
        definition,_,source,fallbacks=template_input(project)
        plan=frame_mount_plan(definition,source['Components'])
        report=dict(AttachmentFallbacks=fallbacks)
        if args.attachment_report:c.write(args.attachment_report,report)
        try:
            record,archive=completed_build(Path(project.get('FrameBuildReceipt') or ''))
            frame=next(v for v in source['Components'] if v['Template']=='calibrated_frame');verify_current_frame(frame,record,source)
            if record['identity']!=project['Identity']:raise ValueError('Frame belongs to another project')
            model=project['Identity']['namespace'];_,_,name,_=layout(record)
            with zipfile.ZipFile(archive) as z:part=next(iter(json.loads(z.read('vehicles/'+model+'/'+name)).values()))
            patches=part.get('cadMountPatches',{})
            if set(plan)!=set(patches):raise ValueError('Mount plan changed')
            for key,item in plan.items():
                actual=patches[key]
                if actual.get('mode','short')!=item['mode'] or not np.allclose(actual['position'],item['position'],rtol=0,atol=1e-7):raise ValueError('Mount location/representation changed')
                if item['mode']=='short' and abs(actual.get('attachment_length_m',.006)-item.get('attachment_length_m',.006))>1e-9:raise ValueError('Connector length changed')
            c.write(args.output,dict(Current=True,Reason='Current frame and mounting plan',**report))
        except (OSError,ValueError,KeyError) as error:c.write(args.output,dict(Current=False,Reason=str(error),**report))
    elif args.action=='acknowledge-mass':
        from component_representation import acknowledgement,visual
        project=read(args.project);component=next(v for v in project['Components'] if v['Id']==args.component)
        if not visual(component) or c.read_geometry(component)[1][0]!=0:raise ValueError('Only explicit zero-mass visual components need acknowledgement')
        c.write(args.output,dict(Hash=acknowledgement(component)))
    elif args.action=='auto-connect':
        from auto_connect import proposals
        if args.release_extension_m is not None and not args.release_extension_m > 0:
            parser.error('--release-extension-m requires a positive distance in metres')
        extension = 0. if args.clear_release_extension else args.release_extension_m
        c.write(args.output,proposals(read(args.project),args.corner_inset,args.support_distance,allow_missing_support=args.allow_missing_support,
                                      strength_basis=args.strength_basis,release_extension=extension))
    elif args.action=='weld-preview':
        from welded_panels import preview as preview_welds
        c.write(args.output,preview_welds(read(args.project),args.component))
    elif args.action=='weld-check':
        from welded_panels import matching_fingerprints
        prepared = read(args.output) if args.output.is_file() else {}
        if not matching_fingerprints(read(args.project),prepared):
            raise FrameCompatibilityError('Welded panels changed since preparation. Prepare the frame again.')
    elif args.action=='joint-scan':
        from joint_authoring import proposals
        c.write(args.output,proposals(read(args.project).get('JointWorkspace') or {}))
    elif args.action=='driveline-check':
        from driveline import resolve,validate
        project=read(args.project);spec=resolve(project)
        if not spec:raise ValueError('Create a driveline graph first')
        result=validate(spec,project)
        c.write(args.output,dict(status='passed',device_count=len(result['devices']),shaft_count=len(result['shafts']),routes=result['routes']))
    elif args.action=='joint-definition':
        from joint_authoring import definition
        c.write(args.output,definition(read(args.project)))
    elif args.action=='fork-template':
        from vehicle_revisions import fork_baseline
        project=read(args.project);fork_baseline(project,project['PhysicsTemplateReceipt'],args.output)
    elif args.action=='vehicle':
        from full_vehicle_worker import build as build_vehicle
        build_vehicle(args.project,args.output,args.cgal,args.save_report,args.source_project)
    elif args.action=='mount-plan':
        from full_vehicle_worker import template_input
        from vehicle_templates import frame_mount_plan
        project=read(args.project)
        definition,_,source,fallbacks=template_input(project)
        c.write(args.output,frame_mount_plan(definition,source['Components']))
        if args.attachment_report:c.write(args.attachment_report,dict(AttachmentFallbacks=fallbacks))
    elif args.action=='properties':
        from property_revisions import recalibrate_component
        recalibrate_component(read(args.project),args.component,args.output)
        progress('Recalibrate component properties',1,1)
    elif args.action=='appearance':
        from vehicle_revisions import replace_appearance
        project=read(args.project)
        owners=[args.component] if args.component else [c['Id'] for c in project['Components'] if c.get('AppearancePackageState') in ('pending','failed')]
        for component in project['Components']:
            if component['Id'] in owners:
                component['AppearancePackageState']='current'
                component['AppearancePackageError']=None
        replace_appearance(project,owners,args.output)
        progress('Replace appearance',1,1)
    elif args.action=='inventory':
        from mvp_inventory import inventory
        c.write(args.output,inventory(read(args.project),args.source_project or args.project))
        print('CAD inventory: '+str(args.output),flush=True)
    elif args.action=='build':build(args.project,args.output,args.cgal,args.source_project)
    elif args.action=='preview':
        with bound_files(preview_texture_bindings(args.texture_bindings) if args.texture_bindings else None):
            preview(args.project,args.component,args.output,args.cgal)
    else:
        c.write(args.output, estimate_component(read(args.project), args.component))


if __name__=='__main__':main()
