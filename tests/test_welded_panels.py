import copy
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.sparse.linalg import spsolve

from test_components import box_geometry, module
from test_surface_components import sheet_geometry
from attachment_contract import resolve
from auto_connect import proposals, read_mount_meshes
from component_representation import physical_project
from component_worker import verify_current_frame
from frame_attachments import active_points, build_project
from frame_harness.membrane import add_panels, stiffness
from frame_harness.models import TestScenario
from frame_harness.reference import build_frame, solve_frame
from frame_harness.shell import facet_matrix, stiffness as shell_stiffness
from frame_harness.calibration import mass_properties
from prepare_frame import prepare as prepare_frame, read_stl, write_dae, write_stl
from frame_harness.cad import Body, read_bodies
from welded_panels import (SEAM_STEP_M, boundary_loops, fingerprints, matching_fingerprints, match_perimeter, perimeter_contact,
                           plane_mesh, prepare, preview, unresolved_span)
from build_static_frame import digest


class WeldedPanelsTest(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)

    def fixture(self, solid=False, gap=0.):
        panel_root=self.root/'plate'
        if solid:
            box_geometry(panel_root,(.16,.12,.002),(0,0,.001+gap),mass=.16*.12*.002*7850)
        else:
            sheet_geometry(panel_root,(.16,.12),(0,0,gap),density=7850)
        frame_root=self.root/'frame'
        box_geometry(frame_root,(.19,.15,.02),(0,0,-.01),mass=4.2)
        materials = {}
        for name, root in (('plate',panel_root),('frame',frame_root)):
            material=dict(body_id=name,model='linear_isotropic',name='Steel',database='fixture',configuration='fixture',
                          assignment='body',database_sha256='fixture',entry_sha256='fixture',density_kg_m3=7850,
                          young_pa=205e9,poisson=.29,shear_pa=79e9,yield_pa=300e6,ultimate_pa=450e6)
            materials[name]=material
            module.write(root/'material-snapshot.json',dict(format='solidworks-body-materials',version=1,units='SI',bodies=[material]))
        frame=dict(Id='frame',Name='Frame',MvpRole='frame',Template='calibrated_frame',BodyIds=['frame'],GeometryDirectory=str(frame_root))
        panel=dict(Id='panel',Name='Plate',MvpRole='panel_front',Template='panel',BodyIds=['plate'],GeometryDirectory=str(panel_root),
                   FrameAttachment='welded',Thickness=.002,SurfaceMassMode='thickness')
        meshes = [(dict(Id='frame'),np.asarray(read_stl(frame_root/'body.stl','X-ZY')))]
        return dict(Components=[frame,panel],Anchors=[],Connections=[]), meshes, materials

    def test_sheet_sealed_geometry_mass_and_stale_calibration(self):
        project, frame_meshes, materials = self.fixture()
        snapshot, meshes, _ = prepare(project, frame_meshes)
        panel, = snapshot['panels']
        self.assertAlmostEqual(.56,panel['welded_m'],places=6)
        self.assertAlmostEqual(panel['welded_m'],panel['perimeter_m'])
        self.assertEqual(panel['fingerprint'],fingerprints(project)['panel'])
        volume,center,inertia=mass_properties([panel['surface_audit']],[7850])
        expected=module.read_geometry(project['Components'][1])[1]
        self.assertAlmostEqual(expected[0],volume)
        np.testing.assert_allclose(center,expected[1],atol=1e-9)
        np.testing.assert_allclose(inertia,expected[2],atol=1e-9)
        source=self.root/'generation'/'source';source.mkdir(parents=True)
        module.write(source/'welded-panels.json',snapshot)
        write_dae(source/'cad_source.dae',frame_meshes+meshes)
        material=json.loads((self.root/'frame'/'material-snapshot.json').read_text())
        material['bodies'].append(materials['plate']);module.write(source/'material-snapshot.json',material)
        record=dict(calibration=dict(generation=str(source.parent),input_sha256={n:digest(source/n) for n in ('welded-panels.json','cad_source.dae')}))
        verify_current_frame(project['Components'][0],record,project)
        project['Components'][1]['Thickness']*=2
        with self.assertRaisesRegex(ValueError,'Welded panels or their material changed'):
            verify_current_frame(project['Components'][0],record,project)
        project['Components'][1].pop('FrameAttachment')
        with self.assertRaisesRegex(ValueError,'Welded panels or their material changed'):
            verify_current_frame(project['Components'][0],record,project)

    def test_reexport_with_equivalent_appearance_and_mass_keeps_frame_current(self):
        project, frame_meshes, _ = self.fixture(solid=True)
        path = self.root/'plate'/'geometry.json'
        geometry = json.loads(path.read_text())
        body, = geometry['Meshes']
        style = dict(BaseColor=[.4, .4, .4, 1.], Source='Companion finish')
        body['Appearance'] = style
        module.write(path, geometry)
        snapshot, _, _ = prepare(project, frame_meshes)
        legacy = dict(panels=[dict(id='panel', fingerprint=fingerprints(project, fingerprint_version=1)['panel'])])
        self.assertTrue(matching_fingerprints(project, legacy))

        style['Source'] = 'SolidWorks library finish'
        body['MassKg'] = np.nextafter(body['MassKg'], np.inf)
        module.write(path, geometry)
        self.assertTrue(matching_fingerprints(project, snapshot))
        self.assertFalse(matching_fingerprints(project, legacy))

        style['BaseColor'][0] = .5
        module.write(path, geometry)
        self.assertFalse(matching_fingerprints(project, snapshot))

    def test_frame_preparation_contains_the_weld_geometry_material_and_reference(self):
        project, _, _=self.fixture()
        geometry=self.root/'frame'/'geometry.json'
        record=json.loads(geometry.read_text())
        record.update(Format='beamng-cad-frame-geometry',Version=1,Units='metres',MaterialSource='solidworks',
                      Assignment=dict(Hull=dict(Orientation='X-ZY',Width=5,Height=5,Length=5,Symmetry=False,
                                                Offset=.001,Weld=.0001,ProxyDivisor=32,ProxyOffsetRatio=.1)))
        module.write(geometry,record)
        materials=self.root/'settings';materials.mkdir()
        module.write(materials/'main.materials.json',{})
        module.write(materials/'vehicle_info_settings.json',{})
        prepared=self.root/'prepared'
        external=self.root/'test-tool.exe';external.touch()
        def wrap(*args,**kwargs):
            (prepared/'mochi_hull.off').write_text('OFF\n0 0 0\n')
        with patch('prepare_frame.subprocess.run',side_effect=wrap):
            prepare_frame(geometry,materials,prepared,str(external),str(external),project)
        self.assertEqual({'frame','plate'},{b.name for b in read_bodies(prepared/'mochi.dae')})
        self.assertEqual(1,len(json.loads((prepared/'welded-panels.json').read_text())['panels']))
        self.assertEqual({'frame','plate'},{b['body_id'] for b in json.loads((prepared/'material-snapshot.json').read_text())['bodies']})

    def test_uniform_solid_uses_cad_thickness(self):
        project, frame_meshes, _=self.fixture(solid=True)
        snapshot, _, _=prepare(project,frame_meshes)
        panel,=snapshot['panels']
        self.assertAlmostEqual(.002,panel['thickness_m'],places=7)
        self.assertIsNone(panel['surface_audit'])
        self.assertAlmostEqual(.56,panel['welded_m'],places=6)

    def test_authored_interior_spans_are_meshed_and_sealed_with_the_support(self):
        project, frame_meshes, _ = self.fixture()
        panel = project['Components'][1]
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=[[-.057, -.034, 0], [.051, -.034, 0], [.051, .039, 0]])]
        report, = preview(project)['Panels']
        self.assertEqual([], report['GeometryIssues'])
        self.assertTrue(report['Eligible'])
        self.assertAlmostEqual(.181, report['WeldedLength'])
        seam, = report['Seams']
        self.assertEqual((1, 'Fixture'), (seam['Index'], seam['Support']))
        self.assertAlmostEqual(.181, seam['MatchedLength'])
        self.assertEqual(report['Spans'], seam['MatchedSpans'])
        self.assertEqual((0., []), (seam['MissingLength'], seam['MissingSpans']))
        snapshot, _, _ = prepare(project, frame_meshes)
        self.assertEqual(2, snapshot['version'])
        sheet, = snapshot['panels']
        self.assertEqual(report['InputFingerprint'], sheet['fingerprint'])
        self.assertEqual(report['InputFingerprint'], fingerprints(project)['panel'])
        self.assertNotIn('Seams', sheet)
        edges = {tuple(sorted((a,b))) for triangle in sheet['faces'] for a,b in zip(triangle,np.roll(triangle,-1))}
        self.assertTrue(all(tuple(sorted((a,b))) in edges for a,b,_ in sheet['spans']))
        panel['WeldSeams'][0]['Path'][-1][1] += .001
        self.assertNotEqual(report['InputFingerprint'], fingerprints(project)['panel'])

    def test_authored_seam_checks_the_entire_route_on_both_bodies(self):
        project, frame_meshes, _ = self.fixture()
        panel = project['Components'][1]
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=[[-.057, -.034, 0], [.101, -.034, 0], [.051, .039, 0]])]
        report, = preview(project)['Panels']
        self.assertFalse(report['Eligible'])
        self.assertTrue(report['MissingSpans'])
        self.assertIn('outside the exported panel', report['GeometryIssues'][0])
        with self.assertRaisesRegex(ValueError, 'Weld 1 has gaps'):
            prepare(project, frame_meshes)
        panel['WeldSeams'][0]['SupportBodyId'] = 'wrong body'
        report, = preview(project)['Panels']
        self.assertIn('supporting body', report['GeometryIssues'][0])

    def test_retain_verified_weld_runs_without_bridging_a_gap(self):
        project, frame_meshes, _ = self.fixture()
        panel = project['Components'][1]
        path = [[-.05,-.04,0.],[-.11,-.04,0.],[-.11,.04,0.],[-.05,.04,0.]]
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=path)]
        report, = preview(project)['Panels']
        seam, = report['Seams']
        self.assertFalse(report['Eligible'])
        self.assertGreater(seam['MissingLength'], 0.)
        first, second = seam['RetainPaths']
        self.assertEqual(path[0], first[0])
        self.assertEqual(path[-1], second[-1])
        self.assertAlmostEqual(.06, seam['MatchedLength'])
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=run) for run in (first, second)]
        kept, = preview(project)['Panels']
        self.assertTrue(kept['Eligible'], kept['GeometryIssues'])
        self.assertEqual([], kept['MissingSpans'])
        self.assertAlmostEqual(seam['MatchedLength'], kept['WeldedLength'], places=7)
        declaration, _, _ = prepare(project, frame_meshes)
        self.assertAlmostEqual(seam['MatchedLength'], declaration['panels'][0]['welded_m'], places=7)

    def test_native_edge_can_snap_through_stl_roundoff(self):
        project, frame_meshes, _ = self.fixture()
        panel = project['Components'][1]
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=[[-.055,.06000006,0.], [.055,.06000006,0.]]),
                              dict(SupportBodyId='frame', Path=[[.035,-.02,0.], [.035,.03,0.]])]
        report, = preview(project)['Panels']
        self.assertTrue(report['Eligible'], report['GeometryIssues'])
        self.assertAlmostEqual(.16, report['WeldedLength'], places=7)
        self.assertEqual([], report['MissingSpans'])
        for span in report['Spans']:
            for point in span:
                self.assertLessEqual(point[1], .060000001)
        prepare(project, frame_meshes)

    def test_native_edge_allowance_does_not_accept_larger_outboard_paths(self):
        project, frame_meshes, _ = self.fixture()
        panel = project['Components'][1]
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=[[-.055,.0600005,0.], [.055,.0600005,0.]]),
                              dict(SupportBodyId='frame', Path=[[.035,-.02,0.], [.035,.03,0.]])]
        report, = preview(project)['Panels']
        self.assertFalse(report['Eligible'])
        self.assertAlmostEqual(.05, report['WeldedLength'], places=7)
        self.assertTrue(report['MissingSpans'])
        self.assertIn('outside the exported panel', report['GeometryIssues'][0])
        first, second = report['Seams']
        self.assertEqual((1, 2), (first['Index'], second['Index']))
        self.assertAlmostEqual(.11, first['MissingLength'])
        self.assertEqual((0., []), (first['MatchedLength'], first['MatchedSpans']))
        self.assertAlmostEqual(.05, second['MatchedLength'])
        self.assertEqual((0., []), (second['MissingLength'], second['MissingSpans']))
        self.assertEqual(report['MissingSpans'], first['MissingSpans'])
        self.assertEqual(report['Spans'], second['MatchedSpans'])
        with self.assertRaisesRegex(ValueError, 'outside the exported panel'):
            prepare(project, frame_meshes)

    def test_authored_panel_reports_actual_frame_gaps_separately(self):
        project, _, _ = self.fixture()
        frame, panel = project['Components']
        rail = self.root/'rail'
        box_geometry(rail, (.18,.05,.02), (0,0,-.01))
        rail_geometry = json.loads((rail/'geometry.json').read_text())
        rail_geometry['Meshes'][0].update(Component='Frame instance', Body='Cross-rail')
        module.write(rail/'geometry.json', rail_geometry)
        frame.update(BodyIds=['rail'],GeometryDirectory=str(rail))
        panel['WeldSeams'] = [dict(SupportBodyId='rail', Path=[[-.05,0,0], [.05,0,0], [.05,.045,0]])]
        report, = preview(project)['Panels']
        self.assertFalse(report['Eligible'])
        self.assertTrue(report['MissingSpans'])
        message = report['GeometryIssues'][0]
        self.assertIn('could not be verified within 1 mm of', message)
        self.assertIn('sampled support gap up to 20 mm', message)
        self.assertNotIn('outside the exported panel', message)
        seam, = report['Seams']
        self.assertEqual('Frame instance / Cross-rail', seam['Support'])
        self.assertAlmostEqual(.145, seam['MatchedLength']+seam['MissingLength'])

    def test_saved_weld_review_expires_for_material_or_thickness_changes(self):
        project, frame_meshes, _ = self.fixture()
        panel = project['Components'][1]
        panel['WeldReviewFingerprint'] = 'review-required'
        report, = preview(project)['Panels']
        self.assertEqual([], report['Seams'])
        self.assertFalse(report['Eligible'])
        with self.assertRaisesRegex(ValueError, 'Approve welds'):
            prepare(project, frame_meshes)
        panel['WeldReviewFingerprint'] = report['ReviewFingerprint']
        current, = preview(project)['Panels']
        self.assertTrue(current['Eligible'])
        snapshot, _, _ = prepare(project, frame_meshes)
        self.assertEqual(2, snapshot['version'])
        self.assertEqual(current['InputFingerprint'], snapshot['panels'][0]['fingerprint'])
        self.assertEqual(current['InputFingerprint'], fingerprints(project)['panel'])
        geometry_path = self.root/'plate'/'geometry.json'
        geometry = json.loads(geometry_path.read_text())
        geometry['Meshes'][0]['Appearance'] = {'BaseColor': [.2,.8,.3,1.]}
        module.write(geometry_path,geometry)
        painted, = preview(project)['Panels']
        self.assertTrue(painted['Eligible'])
        self.assertEqual(report['ReviewFingerprint'], painted['ReviewFingerprint'])
        panel['Thickness'] *= 1.25
        changed = preview(project)['Panels'][0]
        self.assertFalse(changed['Eligible'])
        self.assertNotEqual(changed['ReviewFingerprint'], report['ReviewFingerprint'])
        with self.assertRaisesRegex(ValueError, 'Review the welds again'):
            prepare(project, frame_meshes)

    def test_formed_midsurface_and_noncoplanar_rails_keep_the_same_contact(self):
        project, _, _ = self.fixture()
        frame, panel = project['Components']
        flange_rail = self.root/'flange'
        box_geometry(flange_rail, (.03, .12, .06), (.035, 0, .03))
        frame_root = self.root/'frame'
        (frame_root/'flange.stl').write_bytes((flange_rail/'body.stl').read_bytes())
        record = json.loads((flange_rail/'geometry.json').read_text())['Meshes'][0]
        frame_geometry = json.loads((frame_root/'geometry.json').read_text())
        frame_geometry['Meshes'].append(record | dict(File='flange.stl'))
        module.write(frame_root/'geometry.json',frame_geometry)
        frame['BodyIds'] += ['flange']
        points = np.array([[-.08,-.06,0.],[.02,-.06,0.],[.02,.06,0.],[-.08,.06,0.],
                           [.02,-.06,.045],[.02,.06,.045]])
        triangles = points[[[0,1,2],[0,2,3],[1,4,5],[1,5,2]]]
        cad = triangles[:, :, [0, 2, 1]].copy(); cad[:, :, 2] *= -1
        panel_root = self.root/'plate'
        write_stl(panel_root/'body.stl',cad)
        geometry = json.loads((panel_root/'geometry.json').read_text())
        geometry['Meshes'][0]['SurfaceAreaM2'] = .12*(.10+.045)
        module.write(panel_root/'geometry.json',geometry)
        panel['WeldSeams'] = [dict(SupportBodyId='frame', Path=[[-.07,-.04,0.], [.01,-.04,0.]]),
                              dict(SupportBodyId='flange', Path=[[.02,-.04,.032], [.02,.04,.032]])]
        report, = preview(project)['Panels']
        self.assertTrue(report['Eligible'], report)
        snapshot, _, _ = prepare(project, read_mount_meshes(frame))
        body, = snapshot['panels']
        self.assertEqual('mitc3plus_faceted', body['reference_model'])
        self.assertEqual({'frame', 'flange'}, {v[2] for v in body['spans']})
        self.assertEqual(report['InputFingerprint'], body['fingerprint'])
        self.assertAlmostEqual(.045, np.asarray(body['xyz'])[:, 2].max())
        self.assertAlmostEqual(.12*(.10+.045)*.002, body['surface_audit']['volume_m3'])
        axes = {'frame': ([-.08,-.04,-.015],[.08,-.04,-.015]), 'flange': ([.035,-.06,.032],[.035,.06,.032])}
        sections = {name: dict(a=a,b=b,area_m2=1e-4,Iy_m4=1e-8,Iz_m4=1e-8,J_m4=2e-8,radius_m=.012)
                    for name, (a,b) in axes.items()}
        reference = build_frame(sections)
        plain = reference['matrix'].copy()
        add_panels(reference,[body],{'plate':dict(young_pa=205e9,poisson=.29)})
        contribution = reference['matrix']-plain
        self.assertGreater(np.linalg.norm(contribution), 0)
        np.testing.assert_allclose(contribution, contribution.T, atol=1e-8)
        for rotation in np.eye(3):
            xyz = reference['positions']
            rigid = np.column_stack((np.cross(rotation, xyz), np.tile(rotation, (len(xyz),1)))).ravel()
            np.testing.assert_allclose(contribution @ rigid, 0, atol=1e-5)

    def uneven_solid(self):
        lower = np.array([[0.,0,0],[.16,0,0],[.16,.12,0],[0,.12,0]])
        upper = lower + [0,0,.002]
        triangles = [[lower[0],lower[1],lower[2]], [lower[0],lower[2],lower[3]],
                     [upper[0],upper[1],upper[2]]]
        a, b, c = upper[[0,3,2]]
        for _ in range(8):
            center = (a+b+c)/3
            triangles.extend(([a,center,c], [center,b,c]))
            c = center
        triangles.append([a,b,c])
        for i in range(len(lower)):
            j = (i+1) % len(lower)
            triangles.extend(([lower[i],lower[j],upper[j]], [lower[i],upper[j],upper[i]]))
        return np.array(triangles)

    def test_uniform_solid_recovers_from_uneven_skin_triangulation(self):
        uv, faces, _, _, thickness, surface, _ = plane_mesh({}, self.uneven_solid(), 0)
        edges = uv[faces[:,1:]]-uv[faces[:,:1]]
        area = abs(edges[:,0,0]*edges[:,1,1]-edges[:,0,1]*edges[:,1,0]).sum()/2
        self.assertFalse(surface)
        self.assertAlmostEqual(.002, thickness, places=7)
        self.assertAlmostEqual(.16*.12, area, places=7)

    def test_uneven_solid_with_nonparallel_skins_is_rejected(self):
        triangles = self.uneven_solid()
        triangles[:,:,2] += np.where(triangles[:,:,2] > 0, .01*triangles[:,:,0], 0)
        with self.assertRaisesRegex(ValueError, 'uniform thickness|parallel skins'):
            plane_mesh({}, triangles, 0)

    def test_preview_returns_contact_without_material_or_sheet_thickness(self):
        project, frame_meshes, materials = self.fixture()
        project['Components'][1]['Thickness'] = 0
        material_path = self.root/'plate'/'material-snapshot.json'
        missing_material = dict(materials['plate'], error='No SolidWorks material assigned; choose a material for this body or its part')
        module.write(material_path, dict(format='solidworks-body-materials', version=1, units='SI', bodies=[missing_material]))
        panel, = preview(project)['Panels']
        self.assertEqual('panel', panel['Id'])
        self.assertAlmostEqual(.56, panel['WeldedLength'], places=6)
        self.assertAlmostEqual(panel['Perimeter'], panel['WeldedLength'])
        self.assertTrue(panel['Spans'])
        self.assertEqual([], panel['GeometryIssues'])
        self.assertIn('No SolidWorks material assigned', panel['CalibrationIssues'][0])
        self.assertIn('positive material thickness', panel['CalibrationIssues'][1])
        with self.assertRaisesRegex(ValueError, 'No SolidWorks material assigned'):
            prepare(project, frame_meshes)
        module.write(material_path, dict(format='solidworks-body-materials', version=1, units='SI', bodies=[materials['plate']]))
        with self.assertRaisesRegex(ValueError, 'positive material thickness'):
            prepare(project, frame_meshes)

    def test_preview_preserves_other_rows_when_a_panel_export_fails(self):
        project, _, _ = self.fixture()
        broken = dict(project['Components'][1], Id='absent', Name='Unavailable plate', GeometryDirectory=str(self.root/'absent'))
        project['Components'].append(broken)
        project['Components'].append(dict(Id='fixed', Name='Seat', Template='bulk', FrameAttachment='fixed', MassPolicy='exclude'))
        failed, ready = preview(project)['Panels']
        self.assertEqual('absent', failed['Id'])
        self.assertIsNone(failed['Perimeter'])
        self.assertEqual([], failed['Spans'])
        self.assertIn('Unable to read panel geometry', failed['GeometryIssues'][0])
        self.assertEqual('panel', ready['Id'])
        self.assertAlmostEqual(.56, ready['WeldedLength'], places=6)
        self.assertEqual([], ready['GeometryIssues'])
        self.assertEqual([], ready['CalibrationIssues'])

    def test_preview_keeps_unambiguous_spans_when_structural_contact_is_insufficient(self):
        project, _, _ = self.fixture()
        support = self.root/'support'
        overlap = self.root/'overlap'
        box_geometry(support, (.19,.01,.02), (0,-.06,-.01))
        box_geometry(overlap, (.08,.01,.02), (-.06,-.06,-.01))
        geometry = json.loads((support/'geometry.json').read_text())
        geometry['Meshes'][0].update(Component='Frame instance', Body='Main rail')
        overlapping_body = json.loads((overlap/'geometry.json').read_text())['Meshes'][0]
        overlapping_body.update(File='overlap.stl', Component='Frame instance', Body='Overlapping rail')
        (support/'overlap.stl').write_bytes((overlap/'body.stl').read_bytes())
        geometry['Meshes'].append(overlapping_body)
        module.write(support/'geometry.json', geometry)
        project['Components'][0].update(BodyIds=['support','overlap'], GeometryDirectory=str(support))
        panel, = preview(project)['Panels']
        self.assertGreater(panel['WeldedLength'], 0.)
        self.assertLess(panel['WeldedLength'], .16)
        self.assertAlmostEqual(.56, panel['Perimeter'], places=6)
        self.assertTrue(panel['Spans'])
        self.assertTrue(all(np.mean(span, axis=0)[0] > -.02 for span in panel['Spans']))
        ambiguity = panel['GeometryIssues'][0]
        self.assertIn('multiple frame bodies', ambiguity)
        self.assertIn('Frame instance / Main rail', ambiguity)
        self.assertIn('Frame instance / Overlapping rail', ambiguity)
        self.assertIn('SolidWorks assembly (X=', ambiguity)
        self.assertIn('Maximum sampled gaps', ambiguity)
        self.assertIn('Insufficient perimeter contact', panel['GeometryIssues'][1])
        self.assertEqual([], panel['CalibrationIssues'])
        with self.assertRaises(ValueError) as error:
            prepare(project, read_mount_meshes(project['Components'][0]))
        self.assertEqual(f'Plate: {ambiguity}', str(error.exception))

    def test_gap_and_ambiguous_contact_fail(self):
        project, frame_meshes, _=self.fixture(gap=.003)
        with self.assertRaisesRegex(ValueError,'Insufficient perimeter contact'):
            prepare(project,frame_meshes)
        panel=project['Components'][1]
        root=Path(panel['GeometryDirectory'])
        t=read_stl(root/'body.stl');write_stl(root/'body.stl',[[(x,y-.003,z) for x,y,z in f] for f in t])
        frame_meshes.append((dict(Id='overlapping'),frame_meshes[0][1]))
        project['Components'][0]['BodyIds'].append('overlapping')
        with self.assertRaisesRegex(ValueError,'multiple frame bodies'):
            prepare(project,frame_meshes)

    def handoff(self, half_overlap, third_body=False):
        xyz = np.array([[-.02,0,0],[-half_overlap,0,0],[0,0,0],[half_overlap,0,0],
                        [.02,0,0],[.02,.02,0],[-.02,.02,0]])
        # Start at the transition so its tied spans straddle the end of the loop.
        loop = np.array([2,3,4,5,6,0,1])
        supports = [('left',-.021,half_overlap), ('right',-half_overlap,.021)]
        if third_body:
            supports.append(('third',-half_overlap,half_overlap))
        bodies = []
        for name, left, right in supports:
            vertices = np.array([[left,-.002,0],[right,-.002,0],[right,.002,0],[left,.002,0]])
            bodies.append(Body(name, vertices, np.array([[0,1,2],[0,2,3]])))
        return xyz, loop, bodies, np.array([0,0,1]), 0

    def test_short_two_member_handoff_straddles_loop_start(self):
        args = self.handoff(.0004)
        issues = []
        expected = [[3,4,'right'], [0,1,'left']]
        self.assertEqual(expected, match_perimeter(*args, None))
        self.assertEqual(expected, match_perimeter(*args, issues))
        self.assertEqual([], issues)

    def test_longer_overlap_and_three_member_tie_fail(self):
        for args in (self.handoff(.002), self.handoff(.0004, third_body=True)):
            with self.subTest(owners=[body.name for body in args[2]]):
                with self.assertRaisesRegex(ValueError, 'multiple frame bodies'):
                    match_perimeter(*args, None)

    def test_short_three_member_handoff_straddles_loop_start(self):
        owners = [('middle', 'right'), ('right',), (), ('left',),
                  ('left', 'middle', 'right'), ('middle',), ('left', 'middle', 'right')]
        lengths = np.array([.001, .01, .02, .01, .0003, .0001, .001])
        hits = [[(0., owner) for owner in span] for span in owners]
        for start in range(len(hits)):
            with self.subTest(start=start):
                self.assertIsNone(unresolved_span(hits[start:]+hits[:start], np.roll(lengths, -start)))

        cases = [
            ('long junction', 0, owners[0], .0027),
            ('long clear bridge', 5, owners[5], .0011),
            ('unconfirmed fourth member', 4, (*owners[4], 'other'), lengths[4]),
            ('missing adjoining owner', 4, ('middle', 'right'), lengths[4]),
            ('gap instead of confirmation', 5, (), lengths[5]),
        ]
        for label, index, span, length in cases:
            with self.subTest(label=label):
                changed = hits.copy()
                changed[index] = [(0., owner) for owner in span]
                changed_lengths = lengths.copy()
                changed_lengths[index] = length
                conflict = unresolved_span(changed, changed_lengths)
                self.assertIsNotNone(conflict)
                self.assertGreater(len(changed[conflict]), 1)

    def test_selective_refinement_preserves_large_sheet_outline_and_cutout(self):
        corners = np.array([[-.7,-.7,0], [.7,-.7,0], [.7,.7,0], [-.7,.7,0]])
        outer = np.concatenate([np.linspace(a, b, 19, endpoint=False)
                                for a, b in zip(corners, np.roll(corners, -1, axis=0))])
        inner = outer*.25
        triangles = np.array([triangle for i in range(len(outer)) for j in [(i+1) % len(outer)]
                              for triangle in ([outer[i], outer[j], inner[j]], [outer[i], inner[j], inner[i]])])
        longest = np.linalg.norm(triangles-np.roll(triangles, 1, axis=1), axis=2).max()
        self.assertGreater(len(triangles)*4**int(np.ceil(np.log2(longest/SEAM_STEP_M))), 65536)

        support = corners*1.1
        body = Body('frame', support, np.array([[0,1,2], [0,2,3]]))
        panel = perimeter_contact({'BodyKind': 'surface'}, triangles, [body], .002)
        uv, faces = np.array(panel['uv']), np.array(panel['faces'])
        self.assertLessEqual(len(faces), 65536)
        self.assertLessEqual(np.linalg.norm(uv[faces]-uv[np.roll(faces, 1, axis=1)], axis=2).max(), SEAM_STEP_M)
        a, b, d = np.moveaxis(uv[faces], 1, 0)
        areas = np.abs((b[:, 0]-a[:, 0])*(d[:, 1]-a[:, 1])-(b[:, 1]-a[:, 1])*(d[:, 0]-a[:, 0]))/2
        self.assertTrue(np.all(areas > 5e-15))
        self.assertAlmostEqual(float(areas.sum()), 1.4**2-.35**2, places=7)

        counts = Counter(tuple(sorted((int(a), int(b)))) for face in faces for a, b in zip(face, np.roll(face, -1)))
        loops = list(boundary_loops(faces))
        self.assertEqual(2, len(loops))
        self.assertEqual({1, 2}, set(counts.values()))
        xyz = np.array(panel['xyz'])
        extents = sorted(float(np.abs(xyz[loop, :2]).max()) for loop in loops)
        np.testing.assert_allclose(extents, [.175, .7], atol=1e-8)
        for a, b, _ in panel['spans']:
            self.assertEqual(1, counts[tuple(sorted((a, b)))])
            self.assertAlmostEqual(float(np.abs(xyz[a, :2]).max()), .7, places=7)
            self.assertAlmostEqual(float(np.abs(xyz[b, :2]).max()), .7, places=7)
        self.assertAlmostEqual(panel['welded_m'], panel['perimeter_m'])

    def test_collinear_contact_remains_insufficient(self):
        project, _, _ = self.fixture()
        support = self.root/'rail'
        box_geometry(support, (.1,.002,.02), (0,-.06,-.01))
        project['Components'][0].update(BodyIds=['rail'], GeometryDirectory=str(support))
        panel, = preview(project)['Panels']
        self.assertGreater(panel['WeldedLength'], 0)
        issue, = panel['GeometryIssues']
        self.assertIn('Insufficient perimeter contact', issue)
        with self.assertRaisesRegex(ValueError, 'Insufficient perimeter contact'):
            prepare(project, read_mount_meshes(project['Components'][0]))

    def test_rounded_exterior_spans_kept_and_cutout_stays_free(self):
        project, frame_meshes, _ = self.fixture()
        angle=np.linspace(0,2*np.pi,16,endpoint=False)
        outer=np.column_stack((.075*np.cos(angle),.058*np.sin(angle),np.zeros_like(angle)))
        inner=.3*outer
        triangles=np.asarray([face for i in range(len(outer)) for j in [(i+1)%len(outer)]
                              for face in ([outer[i], outer[j], inner[j]], [outer[i], inner[j], inner[i]])])
        cad=triangles[:,:,[0,2,1]].copy();cad[:,:,2]*=-1
        root=self.root/'plate';write_stl(root/'body.stl',cad)
        record=json.loads((root/'geometry.json').read_text())
        record['Meshes'][0]['SurfaceAreaM2']=float(np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]),axis=1).sum()/2)
        module.write(root/'geometry.json',record)
        panel,=prepare(project,frame_meshes)[0]['panels']
        self.assertAlmostEqual(panel['perimeter_m'],panel['welded_m'])
        for a,b,_ in panel['spans']:
            self.assertGreater(min(np.linalg.norm(panel['xyz'][a]),np.linalg.norm(panel['xyz'][b])),.05)

    def test_dormant_connections_restore_and_fixed_carries_mass(self):
        project, frame_meshes, _=self.fixture()
        frame, panel=project['Components']
        project['Anchors']=[dict(Id=name,Name=name,ComponentId=name,Status='resolved',Position=[0,0,0]) for name in ('frame','panel')]
        project['Connections']=[dict(Id='bolt',Name='Bolt',AnchorA='frame',AnchorB='panel',Template='breakable_fastener')]
        self.assertEqual([],resolve(project));self.assertEqual([],proposals(project)['Rows'])
        self.assertEqual(['frame'],[v['Id'] for v in build_project(project)['Components']])
        shared=project | dict(JointWorkspace=dict(Bindings=[dict(AnchorId='frame')]))
        self.assertEqual(['frame'],[a['Id'] for a in active_points(shared)[0]])
        reloaded=json.loads(json.dumps(project));reloaded['Components'][1]['FrameAttachment']='fixed'
        self.assertEqual(({}, [], []), prepare(reloaded, frame_meshes))
        self.assertEqual({'Panels': []}, preview(reloaded))
        effective, report=physical_project(build_project(reloaded),module.read_geometry)
        self.assertEqual(['frame'],[v['Id'] for v in effective['Components']])
        contribution,=report['contributions']
        self.assertEqual('frame',contribution['parent'])
        self.assertAlmostEqual(.16*.12*.002*7850,contribution['mass'])
        reloaded['Components'][1].pop('FrameAttachment')
        self.assertEqual('bolt',resolve(reloaded)[0]['id'])
        self.assertEqual(1,len(project['Connections']))

    def test_plane_stress_shear_and_frame_compliance(self):
        xyz=np.array([[0.,0,0],[1,0,0],[1,1,0],[0,1,0],[.5,.5,0]])
        faces=[[0,1,4],[1,2,4],[2,3,4],[3,0,4]]
        young,poisson,thickness=205e9,.29,.002
        k=stiffness(xyz[:,:2],faces,young,poisson,thickness)
        gamma=.0001
        displacement=np.column_stack((gamma*xyz[:,1],np.zeros(len(xyz)))).ravel()
        expected=.5*young/(2*(1+poisson))*thickness*gamma**2
        self.assertAlmostEqual(expected,float(displacement @ k @ displacement)/2,places=9)
        spans=[[0,1,'a'],[1,2,'b'],[2,3,'c'],[3,0,'d']]
        sections={name:dict(a=xyz[a],b=xyz[b],area_m2=1e-4,Iy_m4=1e-8,Iz_m4=1e-8,J_m4=2e-8,radius_m=.012) for a,b,name in spans}
        plain=build_frame(sections);braced=copy.deepcopy(plain)
        declaration=dict(name='Plate',body='sheet',xyz=xyz,uv=xyz[:,:2],faces=faces,axes=np.eye(3)[:2],thickness_m=thickness,spans=spans)
        add_panels(braced,[declaration],{'sheet':dict(young_pa=young,poisson=poisson)})
        coordinates={'left':xyz[0],'right':xyz[1],'upper_left':xyz[3],'upper_right':xyz[2]}
        scenario=TestScenario('shear',1,1,['left','right'],['upper_left','upper_right'],1,
                              load_vectors={'upper_left':[.5,0,0],'upper_right':[.5,0,0]})
        # Constrain out-of-plane rigid rotation with one off-axis reaction.
        coordinates['brace']=np.array([0.,0.,.1]); scenario.fixed_nodes.append('brace')
        first=solve_frame(plain,coordinates,scenario,300e6)['compliance_m_n']
        second=solve_frame(braced,coordinates,scenario,300e6)['compliance_m_n']
        self.assertGreater(second,0)
        self.assertLess(second,first*.5)

    def test_faceted_shell_has_six_rigid_modes_and_exact_membrane_patch_energy(self):
        points = np.array([[0.,0.,0.],[1.,.2,0.],[.2,1.,.2]])
        young, poisson, thickness = 205e9, .29, .002
        matrix = facet_matrix(points, young, poisson, thickness)
        eigenvalues = np.linalg.eigvalsh(matrix)
        self.assertEqual(6, np.count_nonzero(abs(eigenvalues) < 1e-5))
        for rotation in np.eye(3):
            rigid = np.column_stack((np.cross(rotation, points), np.tile(rotation, (3,1)))).ravel()
            np.testing.assert_allclose(matrix @ rigid, 0, atol=1e-6)
        axis = points[1]/np.linalg.norm(points[1])
        strain = .001
        displacement = np.column_stack((strain*(points @ axis)[:, None]*axis, np.zeros_like(points))).ravel()
        area = np.linalg.norm(np.cross(points[1], points[2]))/2
        self.assertAlmostEqual(displacement @ matrix @ displacement,
                               strain**2*young*area*thickness/(1-poisson**2), places=6)

    def test_thin_shell_bending_compliance_converges(self):
        young, thickness, width = 205e9, .002, .2
        expected = 1/(3*young*width*thickness**3/12)

        def compliance(length_steps, width_steps):
            points = [[x, y, 0.] for x in np.linspace(0, 1, length_steps+1)
                      for y in np.linspace(0, width, width_steps+1)]
            faces = []
            for i in range(length_steps):
                for j in range(width_steps):
                    a = i*(width_steps+1)+j
                    b, c = a+1, a+width_steps+1
                    faces.extend(([a,c,b], [b,c,c+1]))
            matrix = shell_stiffness(points, faces, young, 0, thickness)
            free = np.arange(6*(width_steps+1), matrix.shape[0])
            load = np.zeros(matrix.shape[0])
            tip = np.arange(len(points)-width_steps-1, len(points))*6+2
            load[tip] = 1/width_steps
            load[tip[[0,-1]]] *= .5
            return load[free] @ spsolve(matrix[free, :][:, free], load[free])

        coarse = abs(compliance(4, 2)/expected-1)
        fine = abs(compliance(16, 3)/expected-1)
        self.assertLess(fine, coarse/5)
        self.assertLess(fine, .002)
