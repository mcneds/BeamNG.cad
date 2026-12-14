import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'beamng.cad/FramePipeline'), str(ROOT/'dependencies/cad-calibration/Test Harness')]

from test_components import box_geometry
from test_surface_components import sheet_geometry
from attachment_contract import resolve
from component_representation import physical_project
import component_worker as worker
import components
from frame_attachments import active_points, build_project, package_source, pending_fallbacks, project_record


class AttachmentFallbackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.frame = self.component('frame', 'frame', template='calibrated_frame')
        self.project = dict(Identity=dict(id='1'*32, namespace='attachment_fixture'),
                            Components=[self.frame], Anchors=[], Connections=[])

    def component(self, name, role, *, mass=4., template='bulk', mesh=True):
        path = self.root/name
        if mesh:
            box_geometry(path, (.1, .2, .3), offset=(.5, 1., -.3), mass=mass)
        return dict(Id=name, Name=name.capitalize(), MvpRole=role, Template=template,
                    BodyIds=[name], GeometryDirectory=str(path) if mesh else None)

    def mount(self, child, *, parent='frame', status='resolved'):
        name = parent+'_'+child
        self.project['Anchors'].extend(
            [dict(Id=name+suffix, Name=name+suffix, ComponentId=owner, Status=state, Position=[0., 0., 0.])
             for suffix, owner, state in (('_a', parent, 'resolved'), ('_b', child, status))])
        self.project['Connections'].append(dict(Id=name, Name=name, AnchorA=name+'_a', AnchorB=name+'_b',
                                                Template='breakable_fastener'))

    def test_brake_hardware_requires_explicit_attachment_and_preserves_fixed_mass_once(self):
        caliper=self.component('caliper','brake',mass=2.)
        caliper['Brake']=dict(Type='caliper',Mount='axle',Station='rear')
        self.project['Components'].append(caliper)
        original=copy.deepcopy(self.project)
        saved,fallbacks=package_source(self.project,{})
        self.assertEqual(saved['Components'],original['Components'])
        self.assertEqual(fallbacks,[])
        self.assertNotIn('FrameAttachment',saved['Components'][1])

        caliper['FrameAttachment']='fixed'
        fixed=copy.deepcopy(self.project)
        physical,report=physical_project(build_project(self.project),components.read_geometry)
        self.assertEqual([c['Id'] for c in physical['Components']],['frame'])
        contribution,=report['contributions']
        self.assertEqual((contribution['source'],contribution['parent']),('caliper','frame'))
        self.assertAlmostEqual(contribution['mass'],2.)
        self.assertEqual(self.project,fixed)

        self.project['JointWorkspace']=dict(Joints=[dict(Status='approved',Kind='revolute',Parent='frame',Child='caliper')])
        with self.assertRaisesRegex(ValueError,'approved motion joints'):
            build_project(self.project)
        self.project.pop('JointWorkspace')
        caliper['MassPolicy']='exclude'
        with self.assertRaisesRegex(ValueError,'fixed frame attachments require CAD mass'):
            build_project(self.project)

    def test_build_defaults_keep_cad_moments_and_use_appearance_without_mass(self):
        chair = self.component('chair', 'accessory', mass=3.)
        steel = self.component('steel', 'panel', template='panel', mass=12.)
        missing = self.component('missing', 'accessory', mesh=False)
        rendering = self.component('skin', 'accessory', mesh=False)
        missing['BodyIds'] = rendering['BodyIds'] = []
        surface = self.root/'surface'
        sheet_geometry(surface, (.2, .4), density=0.)
        rendering['AppearanceDirectory'] = str(surface)
        self.project['Components'].extend([chair, steel, missing, rendering])
        self.project['OptionalAttachmentGeometryIssues'] = [dict(Key='skin', Value='Physical appearance capture reported no CAD mass')]
        baseline = copy.deepcopy(self.project)
        source, report = package_source(self.project)
        self.assertEqual(self.project, baseline)
        self.assertNotIn('OptionalAttachmentGeometryIssues', project_record(self.project))
        by_id = {entry['component_id']: entry for entry in report}
        self.assertEqual({key: value['treatment'] for key, value in by_id.items()},
                         dict(chair='fixed', steel='appearance_only', missing='omitted', skin='appearance_only'))
        self.assertEqual(by_id['steel']['excluded'], ['mass', 'collision', 'breakaway'])
        self.assertIn('no CAD mass', by_id['skin']['reason'])
        self.assertIn('appearance', by_id['missing']['excluded'])
        worker.validate_project(self.project, attachment_source=source)
        effective = build_project(source)
        physical, representation = physical_project(effective, components.read_geometry)
        self.assertEqual([c['Id'] for c in physical['Components']], ['frame'])
        contribution, = representation['contributions']
        mass, center, inertia = components.read_geometry(chair)[1]
        self.assertEqual(contribution['mass'], mass)
        np.testing.assert_allclose(contribution['center'], center)
        np.testing.assert_allclose(contribution['inertia'], inertia)
        self.assertFalse(set(worker.geometry_inputs(source)) & {'missing'})
        skin = next(c for c in effective['Components'] if c['Id']=='skin')
        part, stats = components.generate_component(skin, [], self.root/'skin-output')
        self.assertEqual(stats['nodes'], 0)
        self.assertEqual(stats['collision_triangles'], 0)
        self.assertEqual(stats['mass']['actual_mass_kg'], 0.)
        self.assertEqual(part['flexbodies'][1][1], ['frame_visual_hosts'])

    def test_authored_mount_with_valid_mass_is_kept_even_if_broken(self):
        panel = self.component('floor', 'panel', template='panel')
        self.project['Components'].append(panel)
        self.mount('floor', status='needs_repair')
        source, report = package_source(self.project)
        self.assertEqual(report, [])
        self.assertEqual(source, self.project)
        with self.assertRaisesRegex(ValueError, 'Repair mounting point frame_floor_b'):
            resolve(build_project(source))
        baseline = json.loads((Path(panel['GeometryDirectory'])/'geometry.json').read_text())
        baseline['Meshes'][0]['MassKg'] = 0.
        components.write(Path(panel['GeometryDirectory'])/'geometry.json', baseline)
        source, report = package_source(self.project)
        self.assertFalse(report)
        self.assertEqual(source, self.project)
        with self.assertRaisesRegex(ValueError, 'Floor: .*assign a SolidWorks material'):
            package_source(self.project, check_physical=True)
        self.assertEqual(self.project['Anchors'][1]['Status'], 'needs_repair')

    def test_dependency_weld_and_untagged_paths_remain_strict(self):
        accessory = self.component('support', 'accessory', mass=0.)
        joint = self.component('mechanism', 'accessory', mass=0.)
        drive = self.component('drive', 'accessory', mass=0.)
        plate = self.component('welded', 'panel', template='panel', mass=0.) | dict(FrameAttachment='welded')
        untagged = self.component('untagged', '', mass=0.)
        child = self.component('child', 'panel', template='panel', mass=0.)
        self.project['Components'].extend([accessory, joint, drive, plate, untagged, child])
        self.mount('child', parent='support')
        self.project['JointWorkspace'] = dict(Joints=[dict(Parent='frame', Child='mechanism', Status='approved')])
        self.project['Driveline'] = dict(devices=[dict(component='drive')])
        source, report = package_source(self.project)
        self.assertFalse(report)
        for original in (accessory, joint, drive, plate, untagged, child):
            self.assertIn(original, source['Components'])
        with self.assertRaisesRegex(components.MissingMassError, 'assign a SolidWorks material'):
            components.read_geometry(accessory)

    def test_non_mass_physical_errors_keep_their_specific_diagnostic(self):
        accessory = self.component('invalid', 'accessory') | dict(MassPolicy='invalid')
        self.project['Components'].append(accessory)
        with self.assertRaisesRegex(ValueError, 'Unknown mass policy'):
            package_source(self.project)

    def test_massless_fixed_blocks_packaging_and_keeps_dormant_mounts(self):
        from welded_panels import fingerprints

        fixed = self.component('fixed', 'accessory') | dict(FrameAttachment='fixed')
        massless = self.component('massless', 'panel', template='panel', mass=0.) | dict(FrameAttachment='fixed', MassPolicy='exclude')
        old_parent = self.component('old_parent', 'accessory')
        self.project['Components'].extend([fixed, massless, old_parent])
        self.mount('fixed', parent='old_parent')
        self.mount('massless')
        self.assertEqual(fingerprints(self.project), {})
        _, report = package_source(self.project)
        self.assertEqual({r['component_id']: r['treatment'] for r in report}, dict(old_parent='fixed'))
        with self.assertRaisesRegex(ValueError, 'Massless: Physical attachment requires positive CAD mass'):
            package_source(self.project, check_physical=True)
        self.assertEqual(active_points(self.project), ([], []))
        self.assertEqual(massless['FrameAttachment'], 'fixed')

    def test_orphan_auto_connect_points_do_not_enter_attachment_validation(self):
        self.project['Anchors'] = [dict(Id='unused', ComponentId='frame', GeneratedSource='auto_connect'),
                                   dict(Id='used', ComponentId='frame', GeneratedSource='auto_connect'),
                                   dict(Id='manual', ComponentId='frame')]
        self.project['JointWorkspace'] = dict(Joints=[dict(AnchorIds=['used'])])
        anchors, _ = active_points(self.project)
        self.assertEqual([a['Id'] for a in anchors], ['used', 'manual'])

    def test_fallback_retries_current_physical_appearance_when_custom_capture_is_stale(self):
        stale = dict(AppearanceDirectory=str(self.root/'stale'), AppearanceTransform=[0.]*16)
        panel = self.component('panel', 'panel', template='panel') | stale
        chair = self.component('chair', 'accessory') | stale
        mounted = self.component('mounted', 'accessory') | stale
        missing = self.component('missing', 'panel', template='panel', mesh=False) | stale
        self.project['Components'].extend([panel, chair, mounted, missing])
        self.mount('mounted')
        source, report = package_source(self.project)
        changes = {r['component_id']: r for r in report}
        for effective in (c for c in source['Components'] if c['Id'] in ('panel', 'chair')):
            self.assertIsNone(effective['AppearanceDirectory'])
            self.assertIsNone(effective['AppearanceTransform'])
            self.assertIn('Using current physical CAD', changes[effective['Id']]['reason'])
        self.assertIn(mounted, source['Components'])
        self.assertEqual(changes['missing']['treatment'], 'omitted')
        self.assertEqual(chair['AppearanceDirectory'], stale['AppearanceDirectory'])

    def test_reviewed_mount_plan_and_frame_current_share_the_same_fallback(self):
        self.project['Components'].extend([self.component('joined', 'panel', template='panel'),
                                           self.component('unjoined', 'panel', template='panel'),
                                           self.component('massless', 'panel', template='panel', mass=0.)])
        points = [[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]
        reviewed = dict(kind='vehicle_template', version=1, templates={}, hardpoints={},
                        fixed_mounts=dict(joined=points, massless=points))
        template_path = self.root/'reviewed.json'
        components.write(template_path, reviewed)
        project_path = self.root/'project.json'
        self.project['TemplateDefinitionPath'] = str(template_path)
        components.write(project_path, self.project)
        plan, report, current = [self.root/name for name in ('plan.json', 'report.json', 'current.json')]
        with patch.object(sys, 'argv', ['worker', 'mount-plan', '--project', str(project_path), '--output',
                                       str(plan), '--attachment-report', str(report)]):
            worker.main()
        with patch.object(sys, 'argv', ['worker', 'frame-current', '--project', str(project_path), '--output', str(current)]):
            worker.main()
        self.assertEqual(set(worker.read(plan)), {f'{owner}_{i}' for owner in ('joined', 'massless') for i in range(3)})
        frame_state = worker.read(current)
        self.assertFalse(frame_state['Current'])
        self.assertEqual(frame_state['AttachmentFallbacks'], worker.read(report)['AttachmentFallbacks'])
        self.assertEqual([item['component_id'] for item in frame_state['AttachmentFallbacks']], ['unjoined'])
        self.assertEqual(worker.read(project_path), self.project)
        self.assertEqual(worker.read(template_path), reviewed)

    def foundation(self, mount_plan=None):
        from vehicle_revisions import canonical, package_revision
        foundation, _ = components.generate_component(self.frame | dict(Template='bulk', Method='convex'), [],
                                                      self.root/'foundation')
        foundation['refNodes'] = [['ref:', 'back:', 'left:', 'up:'], [row[0] for row in foundation['nodes'][1:5]]]
        foundation['cadMountPatches'] = mount_plan or {}
        model = self.project['Identity']['namespace']
        prefix = 'vehicles/'+model+'/'
        contents = {prefix+model+'.jbeam': canonical({model: foundation}),
                    prefix+model+'.dae': (self.root/'foundation'/'component.dae').read_bytes()}
        contents.update({prefix+name: b'{}' for name in ('main.materials.json', 'info.json', 'base.pc', 'info_base.json')})
        baseline = self.root/'baseline'
        package_revision(baseline, self.project, dict(model=model), contents, {}, '', 'Fixture foundation')
        receipt = baseline/'static_frame_build.json'
        facts = baseline/'calibration-input.json'
        facts.write_bytes(b'{}')
        record = worker.read(receipt)
        record['calibration_files_sha256'] = {facts.name: worker.digest(facts)}
        components.write(receipt, record)
        return receipt, facts

    def test_component_package_keeps_calibrated_provenance_and_saved_modes(self):
        from vehicle_revisions import load_baseline

        receipt, facts = self.foundation()
        panel = self.component('panel', 'panel', template='panel', mass=0.) | dict(FrameAttachment='fixed')
        chair = self.component('chair', 'accessory', mass=2.)
        missing = self.component('missing', 'accessory', mesh=False) | dict(BodyIds=[])
        self.project['Components'].extend([panel, chair, missing])
        self.project['FrameBuildReceipt'] = str(receipt)
        saved = self.root/'saved.json'
        intake = self.root/'intake.json'
        output = self.root/'package'
        local = lambda: self.project | dict(OptionalAttachmentGeometryIssues={'missing': 'No CAD body selection'})
        components.write(intake, local())
        with self.assertRaisesRegex(ValueError, 'Panel: .*assign a SolidWorks material'):
            worker.build(intake, output)
        snapshot = Path(panel['GeometryDirectory'])/'geometry.json'
        geometry = worker.read(snapshot)
        geometry['Meshes'][0]['MassKg'] = 1.
        components.write(snapshot, geometry)
        components.write(intake, local())
        with self.assertRaisesRegex(ValueError, 'Review optional attachment treatments before packaging: Missing'):
            worker.build(intake, output)
        _, report = package_source(local(), check_physical=True)
        self.project['AttachmentFallbackApprovals'] = [r['approval_key'] for r in pending_fallbacks(local(), report)]
        components.write(saved, self.project)
        components.write(intake, local())
        with patch.object(worker, 'verify_current_frame'):
            worker.build(intake, output, source_project_path=saved)
        _, manifest, _, _ = load_baseline(output/'static_frame_build.json')
        self.assertEqual(manifest['frame_attachments'], {'panel': 'fixed'})
        self.assertEqual({r['component_id']:r['treatment'] for r in manifest['attachment_fallbacks']},
                         dict(chair='fixed', missing='omitted'))
        self.assertAlmostEqual(manifest['expected_dry_mass_kg'], 7.)
        self.assertEqual(manifest['mounts'], [])
        self.assertEqual((output/'provenance'/facts.name).read_bytes(), facts.read_bytes())
        self.assertEqual(worker.read(output/'project.snapshot.json'), self.project)

    def test_vehicle_package_carries_mass_and_preserves_fixed_render_on_revision(self):
        import full_vehicle_worker as vehicle_worker
        from frame_harness.build import node_table
        from vehicle_revisions import load_baseline, replace_appearance
        from vehicle_templates import frame_mount_plan

        panel = self.component('panel', 'panel', template='panel')
        chair = self.component('chair', 'accessory', mass=2.)
        self.project['Components'].extend([panel, chair])
        self.project['MvpTemplates'] = [dict(Category='front_suspension', Template='double_wishbone')]
        points = {key: [0., 0., 0.] for key in ('shock_top', 'upper_inner_front', 'upper_inner_rear',
                                               'lower_inner_front', 'lower_inner_rear', 'tie_inner', 'hub')}
        reviewed = dict(kind='vehicle_template', version=1, templates=dict(front_suspension='double_wishbone'),
                        hardpoints=dict(FL=points), fixed_mounts={})
        template_path = self.root/'reviewed.json'
        components.write(template_path, reviewed)
        self.project['TemplateDefinitionPath'] = str(template_path)
        receipt, _ = self.foundation(frame_mount_plan(reviewed, [self.frame]))
        self.project['FrameBuildReceipt'] = str(receipt)
        saved = self.root/'project.json'
        _, report = package_source(self.project, reviewed)
        self.project['AttachmentFallbackApprovals'] = [r['approval_key'] for r in pending_fallbacks(self.project, report)]
        components.write(saved, self.project)

        def generate(physical, original, definition, **kwargs):
            self.assertEqual([c['Id'] for c in physical['Components']], ['frame'])
            self.assertEqual(list(definition['fixed_mounts']), [])
            frame_nodes = node_table(original)
            graph = SimpleNamespace(nodes=frame_nodes, owners=dict.fromkeys(frame_nodes, 'frame'),
                                    frame_ids=list(frame_nodes), mass_allocations={'frame': {key: n['options']['nodeWeight']
                                                                                            for key, n in frame_nodes.items()}},
                                    reports={}, joints=[], mounts=[], numerical_mass=dict(added_mass_kg=0., nodes={}),
                                    collision_policy=dict(limitation='Fixture graph'), connection_budget={},
                                    fixed_attachment_contract={}, joint_refits={}, shaft_chains={})
            return graph, original, {'FL': dict(wheel_mass_kg=0., ride_reference=dict(kind='fixture'))}, {}, {}, {}, {}

        output = self.root/'vehicle'
        with patch.object(vehicle_worker, 'verify_current_frame'), patch.object(vehicle_worker, 'generate', side_effect=generate):
            vehicle_worker.build(saved, output)
        package = output/'static_frame_build.json'
        _, manifest, original_files, baseline = load_baseline(package)
        self.assertEqual(manifest['frame_attachments'], {})
        self.assertAlmostEqual(manifest['cad_dry_mass_kg'], 6.)
        self.assertEqual({r['component_id']:r['treatment'] for r in manifest['attachment_fallbacks']},
                         dict(panel='appearance_only', chair='fixed'))
        self.assertIn('chair', manifest['rigid_render'])
        self.assertNotIn('panel', manifest['rigid_render'])
        self.project['SeatCamera'] = dict(ComponentId='chair', HeightM=.65)
        components.write(saved, self.project)
        with patch.object(vehicle_worker, 'verify_current_frame'), patch.object(vehicle_worker, 'generate', side_effect=generate):
            vehicle_worker.build(saved, self.root/'with-seat')
        _, _, seat_files, _ = load_baseline(self.root/'with-seat/static_frame_build.json')
        model = manifest['model']
        path = 'vehicles/'+model+'/'+manifest['main_jbeam']
        original = json.loads(original_files[path])[model]
        equipped = json.loads(seat_files[path])[model]
        for section in ('camerasInternal', 'variables'):
            row = equipped[section].pop()
            if section == 'camerasInternal':
                self.assertEqual(row[0], 'Seat')
            else:
                self.assertEqual(row[0], '$cadSeatHeight')
                self.assertEqual(row[equipped[section][0].index('default')], .65)
            if section not in original:
                del equipped[section]
        self.assertEqual(equipped, original)
        del self.project['SeatCamera']
        self.project['LastBuildReceipt'] = str(package)
        revision = self.root/'revision'
        replace_appearance(self.project, ['chair', 'panel'], revision)
        _, manifest, _, updated = load_baseline(revision/'static_frame_build.json')
        self.assertEqual(updated['sha256'], baseline['sha256'])
        self.assertIn('chair', manifest['rigid_render'])


if __name__ == '__main__':
    unittest.main()
