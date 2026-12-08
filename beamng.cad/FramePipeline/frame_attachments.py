"""Saved component-level frame attachment policies and their build view."""
from __future__ import annotations


def mode(component):
    return component.get('FrameAttachment') or ''


def welded(component):
    return mode(component) == 'welded'


def rigid_housing(component):
    return mode(component) == 'fixed' and component.get('MvpRole') in (
        'engine', 'cvt', 'front_diff', 'rear_diff', 'rear_final_drive', 'drive_housing')


def validate(project, *, require_fixed_mass=True):
    from auto_connect import panel_component
    from component_representation import visual
    from driveline import FIXED_AXIS_VERSION

    attached = {c['Id']: c for c in project['Components'] if mode(c)}
    if not attached:
        return None
    frames = [c for c in project['Components'] if c['Template'] == 'calibrated_frame']
    if len(frames) != 1 or visual(frames[0]) or mode(frames[0]):
        raise ValueError('Assign one physical calibrated frame before attaching components to it')
    workspace = project.get('JointWorkspace') or {}
    driveline = project.get('Driveline') or {}
    housing_owners = {d.get('component') for d in driveline.get('devices', []) if d.get('type') != 'wheel'}
    for c in attached.values():
        role = c.get('MvpRole') or ''
        housing = rigid_housing(c)
        if mode(c) not in ('fixed', 'welded') or visual(c) or not (housing or role in ('', 'accessory', 'brake') or role.startswith('panel')):
            raise ValueError(c['Name'] + ': frame attachments require a physical panel, static accessory, brake hardware or supported driveline housing')
        if housing and (workspace.get('Mode') != 'authored' or driveline.get('version') != FIXED_AXIS_VERSION
                        or c['Id'] not in housing_owners):
            raise ValueError(c['Name'] + ': a fixed housing must own a non-wheel device in the authored fixed-axis driveline')
        if mode(c) == 'welded' and (not panel_component(c) or (c.get('MassPolicy') or 'cad') != 'cad'):
            raise ValueError(c['Name'] + ': welded panels require a panel assignment and CAD material mass')
        if require_fixed_mass and mode(c) == 'fixed' and (c.get('MassPolicy') == 'exclude' or
                                  (not housing and c.get('MassPolicy') != 'custom' and c.get('SurfaceMassMode') == 'ignore'
                                   and not c.get('_AttachmentDefaultFixed'))):
            raise ValueError(c['Name'] + ': fixed frame attachments require CAD mass or a positive custom mass')
    anchors = {a['Id']: a['ComponentId'] for a in project.get('Anchors', [])}
    for connection in project.get('Connections', []):
        parent = anchors.get(connection['AnchorA'])
        child = anchors.get(connection['AnchorB'])
        if parent in attached and child not in attached:
            raise ValueError(attached[parent]['Name'] + ': reassign its outgoing attachment to mounting points on the frame')
    moving = {m['ComponentId'] for m in workspace.get('Members', [])}
    for joint in workspace.get('Joints', []):
        if joint.get('Status') == 'approved' and joint.get('Kind') != 'rigid':
            moving.update((joint.get('Parent'), joint.get('Child')))
    if moving & attached.keys():
        raise ValueError('Remove moving members or approved motion joints from frame-attached components')
    return frames[0]['Id']


def _rack_point_ids(workspace):
    rack_motion = workspace.get('RackMotion')
    if not isinstance(rack_motion, dict):
        return set()
    return {anchor_id for anchor_id in (rack_motion.get('AxisPointAId'), rack_motion.get('AxisPointBId'))
            if isinstance(anchor_id, str) and anchor_id}


def component_mount_points(project):
    """Exclude dedicated steering and shaft datums from generic component mount geometry."""
    anchors = project.get('Anchors', [])
    rack_points = _rack_point_ids(project.get('JointWorkspace') or {})
    connected = {c[k] for c in project.get('Connections', []) for k in ('AnchorA', 'AnchorB')}
    return [a for a in anchors if a['Id'] in connected or (a['Id'] not in rack_points and a.get('Kind') not in ('shaft_axis','shaft_cap'))]


def active_points(project):
    attached = {c['Id'] for c in project['Components'] if mode(c)}
    housings = {c['Id'] for c in project['Components'] if rigid_housing(c)}
    anchors = project.get('Anchors', [])
    connections = project.get('Connections', [])
    workspace = project.get('JointWorkspace') or {}
    rack_points = _rack_point_ids(workspace)
    owners = {a['Id']: a['ComponentId'] for a in anchors}
    active = [c for c in connections if owners.get(c['AnchorB']) not in attached]
    active_ids = {c[k] for c in active for k in ('AnchorA', 'AnchorB')}
    active_ids.update(s[key] for s in (project.get('LimitStraps') or []) for key in ('AnchorA', 'AnchorB'))
    active_ids.update(b.get('AnchorId') for b in workspace.get('Bindings', []))
    active_ids.update(a for joint in workspace.get('Joints', []) for a in joint.get('AnchorIds', []))
    from driveline import required_port_datums
    drive=project.get('Driveline') or {}
    endpoints=drive.get('endpoints',[])
    required_centres,required_axes=required_port_datums(drive)
    drive_refs={e.get(key) for e in endpoints for key in ('anchor','axis_anchor')}
    required_drive_refs={e.get(key) for e in endpoints for key,required in (('anchor',required_centres),('axis_anchor',required_axes))
                         if e.get('id') in required and (e.get('component') not in attached or e.get('component') in housings)}
    required_drive_refs.update(s['measurement'].get(key) for s in drive.get('shafts',[]) if s.get('measurement')
                               for key in ('shaft_axis','input_cap','output_cap'))
    active_ids.update(required_drive_refs)
    active_ids.update(a['Id'] for a in anchors if a['Id'] in drive_refs and a.get('Status')=='resolved'
                      and (a['ComponentId'] not in attached or a['ComponentId'] in housings))
    dormant = {c[k] for c in connections if owners.get(c['AnchorB']) in attached for k in ('AnchorA', 'AnchorB')}
    if rack_points:
        if workspace.get('Mode') == 'authored' and workspace['RackMotion'].get('AxisSource') == 'axis_points':
            active_ids.update(rack_points)
        else:
            dormant.update(rack_points)
            active_ids.update(rack_points.intersection(e.get(key) for e in endpoints for key in ('anchor', 'axis_anchor')))
    dormant.update(a['Id'] for a in anchors if a['Id'] in drive_refs-required_drive_refs and a.get('Status')!='resolved')
    referenced = active_ids | dormant | rack_points | drive_refs
    return [a for a in anchors if (a.get('GeneratedSource') != 'auto_connect' or a['Id'] in referenced)
            and (a['Id'] in active_ids or (a['ComponentId'] not in attached and a['Id'] not in dormant))], active


def build_project(project):
    """Build-local ownership view. CAD assignments and saved records are retained."""
    frame = validate(project)
    anchors, connections = active_points(project)
    if frame is None:
        return project if len(anchors) == len(project.get('Anchors', [])) else project | dict(Anchors=anchors)
    attached = {c['Id'] for c in project['Components'] if mode(c)}
    collapsed = {c['Id'] for c in project['Components'] if mode(c) and not rigid_housing(c)}
    components = []
    for c in project['Components']:
        if welded(c):
            continue
        if mode(c) == 'fixed' and not rigid_housing(c):
            policy = 'custom' if c.get('MassPolicy') == 'custom' else 'cad'
            c = c | dict(Representation='visual_only', MassPolicy=policy, VisualParentId=frame, VisualParentMemberId='')
            c.pop('FrameAttachment')
        elif c.get('VisualParentId') in collapsed:
            c = c | dict(VisualParentId=frame)
            if c.get('MassPolicy') == 'exclude':
                from component_representation import acknowledgement
                c['MassAcknowledgement'] = acknowledgement(c)
        components.append(c)
    workspace = project.get('JointWorkspace') or {}
    housing_joints = {e['joint'] for e in (project.get('Driveline') or {}).get('endpoints', []) if e.get('joint')}
    joints = [j for j in workspace.get('Joints', []) if
              {j.get('Parent'), j.get('Child')}.isdisjoint(attached) or
              (j.get('Id') in housing_joints and {j.get('Parent'), j.get('Child')}.isdisjoint(collapsed))]
    return project | dict(Components=components, Anchors=anchors, Connections=connections, JointWorkspace=workspace | dict(Joints=joints))


def reviewed_template(project):
    """Read the reviewed mounts used by package and standalone frame intake."""
    from pathlib import Path
    import json

    if (project.get('JointWorkspace') or {}).get('Mode') == 'authored':
        return None
    path = Path(project.get('TemplateDefinitionPath') or '')
    if not path.is_file():
        return None
    template = json.loads(path.read_text(encoding='utf-8-sig'))
    if template.get('kind') != 'vehicle_template' or template.get('version') not in (1, 2):
        raise ValueError('Unsupported vehicle template definition')
    return template


def package_appearance(component):
    from vehicle_revisions import appearance_meshes

    try:
        appearance_meshes(component)
    except (OSError, ValueError, KeyError) as error:
        if not component.get('GeometryDirectory') or not (component.get('AppearanceDirectory') or component.get('AppearanceTransform')):
            raise
        fallback = component | dict(AppearanceDirectory=None, AppearanceTransform=None)
        appearance_meshes(fallback)
        return fallback, ' Using current physical CAD for appearance because the custom appearance is unavailable: '+str(error)
    return component, ''


def package_source(project, reviewed=None, *, check_physical=False):
    """Apply optional attachment defaults to a build-local source view."""
    from auto_connect import panel_component
    from component_representation import visual
    from components import MissingGeometryError, MissingMassError, fingerprint, read_geometry
    from driveline import settings

    frames = [c for c in project['Components'] if c['Template'] == 'calibrated_frame']
    if len(frames) != 1 or visual(frames[0]) or mode(frames[0]):
        return project, []
    frame = frames[0]['Id']
    reviewed = reviewed or {}
    workspace = project.get('JointWorkspace') or {}
    anchor_owners = {a['Id']: a['ComponentId'] for a in project.get('Anchors', [])}
    relationships = [(anchor_owners.get(c['AnchorA']), anchor_owners.get(c['AnchorB']))
                     for c in project.get('Connections', [])]
    relationships += [(m['parent'], m['child']) for m in reviewed.get('attachment_contract', [])]
    explicitly_attached = {c['Id'] for c in project['Components'] if mode(c)}
    mounted = set(reviewed.get('fixed_mounts', {})) | {child for _, child in relationships} | explicitly_attached
    protected = {parent for parent, child in relationships if child not in explicitly_attached}
    protected.update(s[key] for s in (project.get('LimitStraps') or []) for key in ('OwnerA', 'OwnerB'))
    protected.update(m['ComponentId'] for m in workspace.get('Members', []))
    protected.update(b['ComponentId'] for b in workspace.get('Bindings', []))
    for joint in workspace.get('Joints', []):
        if joint.get('Status') == 'approved':
            protected.update((joint.get('Parent'), joint.get('Child')))
        elif joint.get('Status') != 'positioning_only':
            mounted.update((joint.get('Parent'), joint.get('Child')))
    # Independently represented visual groups also use a physical parent.
    protected.update(c.get('VisualParentId') for c in project['Components'] if visual(c))
    for spec in (project.get('Driveline') or {}, reviewed.get('driveline') or {}):
        protected.update(e['component'] for table in ('endpoints', 'shafts', 'devices') for e in spec.get(table, []))
    for table in ('shafts', 'halfshafts', 'fixed_shafts'):
        protected.update(reviewed.get(table, []))
    for chain in reviewed.get('shaft_chains', {}).values():
        protected.update(section['component'] for section in chain.get('segments', []))
        protected.update(joint['parent_component'] for joint in chain.get('joints', []))
    protected.update(mounted)

    issues = settings(project.get('OptionalAttachmentGeometryIssues'))
    components = []
    report = []
    retired = set()
    errors = []
    for component in project['Components']:
        owner = component['Id']
        if check_physical and owner in protected and not welded(component) and not visual(component) and (
                owner in issues or component.get('MvpRole') in ('accessory', 'panel') or mode(component) == 'fixed'):
            try:
                if owner in issues:
                    raise ValueError(issues[owner])
                if read_geometry(component)[1][0] <= 0:
                    raise ValueError('Physical attachment requires positive CAD mass or an allowed custom mass')
            except (OSError, ValueError, KeyError) as error:
                errors.append(f"{component['Name']}: {error}")
        if (owner == frame or owner in protected or mode(component) not in ('', 'fixed') or visual(component)
                or component.get('MvpRole') not in ('accessory', 'panel')):
            components.append(component)
            continue
        panel = panel_component(component)
        reason = issues.get(owner)
        if reason:
            # An unsuccessful fresh export cannot reuse physical artifacts
            # from earlier captures. A separate appearance may still work.
            component = component | dict(GeometryDirectory=None)
        elif panel and owner not in mounted:
            reason = 'No saved or reviewed panel attachment'
        else:
            try:
                mass = read_geometry(component)[1][0]
            except (MissingGeometryError, MissingMassError, FileNotFoundError) as error:
                reason = str(error)
            else:
                if mass > 0:
                    if owner in mounted:
                        components.append(component)
                    else:
                        component, appearance_note = package_appearance(component)
                        components.append(component | dict(FrameAttachment='fixed', _AttachmentDefaultFixed=True))
                        report.append(dict(component_id=owner, name=component['Name'], treatment='fixed',
                                           reason='No saved or reviewed attachment. CAD or custom mass is carried by the frame.'+appearance_note,
                                           excluded=['independent collision', 'breakaway']))
                    continue
                reason = 'No usable CAD or custom mass'
        retired.add(owner)
        treatment = 'appearance_only'
        excluded = ['mass', 'collision', 'breakaway']
        appearance = component | dict(FrameAttachment=None, Representation='visual_only', MassPolicy='exclude', VisualParentId=frame,
                                      VisualParentMemberId='', _AttachmentAppearanceOnly=True)
        if not (appearance.get('AppearanceDirectory') or appearance.get('GeometryDirectory')):
            reason += '. No exported appearance geometry.'
            treatment = 'omitted'
        else:
            try:
                appearance, appearance_note = package_appearance(appearance)
                if appearance_note:
                    reason += '.'+appearance_note
            except (OSError, ValueError, KeyError) as error:
                reason += '. Appearance unavailable: '+str(error)
                treatment = 'omitted'
        if treatment == 'appearance_only':
            components.append(appearance)
        else:
            excluded.append('appearance')
        key = fingerprint(dict(owner=owner, treatment=treatment, configuration=component.get('Configuration'),
                               source=component.get('CadSourceDocument'), bodies=sorted(component.get('BodyIds') or []),
                               physical={k: component.get(k) for k in ('SurfaceMassMode', 'Thickness', 'MassPolicy', 'CustomMassKg')}))
        report.append(dict(component_id=owner, name=component['Name'], treatment=treatment,
                           reason=reason, excluded=excluded, approval_key=key))

    if errors:
        raise ValueError('Physical attachments need input in Components or Materials:\n'+'\n'.join(errors))

    retiring = [c for c in project.get('Connections', []) if anchor_owners.get(c['AnchorB']) in retired]
    connections = [c for c in project.get('Connections', []) if anchor_owners.get(c['AnchorB']) not in retired]
    used = {c[k] for c in connections for k in ('AnchorA', 'AnchorB')}
    used.update(b.get('AnchorId') for b in workspace.get('Bindings', []))
    used.update(e[k] for e in (project.get('Driveline') or {}).get('endpoints', [])
                for k in ('anchor', 'axis_anchor') if e.get(k))
    dormant = {c[k] for c in retiring for k in ('AnchorA', 'AnchorB')}
    anchors = [a for a in project.get('Anchors', []) if a['Id'] in used
               or (a['ComponentId'] not in retired and a['Id'] not in dormant)]
    joints = [j for j in workspace.get('Joints', []) if j.get('Parent') not in retired and j.get('Child') not in retired]
    if not report:
        return project, report
    return project | dict(Components=components, Anchors=anchors, Connections=connections,
                          JointWorkspace=workspace | dict(Joints=joints)), report


def project_record(project):
    return {k: v for k, v in project.items() if k != 'OptionalAttachmentGeometryIssues'}


def pending_fallbacks(project, report):
    approved = set(project.get('AttachmentFallbackApprovals') or [])
    return [row for row in report if row.get('approval_key') and row['approval_key'] not in approved]


def require_fallback_review(project, report):
    pending = pending_fallbacks(project, report)
    if pending:
        raise ValueError('Review optional attachment treatments before packaging: '+', '.join(row['name'] for row in pending))
