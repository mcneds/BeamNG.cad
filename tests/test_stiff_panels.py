import hashlib
import copy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from test_components import box_geometry, module
from prepare_frame import write_stl
from stiff_panel_braces import braced_edges
from stiff_panel_braces import packaged_equilibrium
from vehicle_revisions import package_revision
from vehicle_templates import Structure
from frame_harness.build import node_table
from frame_harness.torsion import angle
from rigid_bracing import budget_connections


class StiffPanelEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='stiff-panel-')
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def component(self, groups):
        folder = self.root / 'cad'
        folder.mkdir()
        records = []
        for name, surface in groups:
            points = np.asarray(surface, dtype=float)
            cad = points[:, :, [0, 2, 1]].copy()
            cad[:, :, 2] *= -1
            write_stl(folder / (name + '.stl'), cad)
            lengths = np.linalg.norm(np.cross(points[:, 1]-points[:, 0], points[:, 2]-points[:, 0]), axis=1)
            records.append(dict(Id=name, Body=name, File=name+'.stl', BodyKind='surface',
                                SurfaceAreaM2=float(lengths.sum()/2), DensityKgM3=1570))
        module.write(folder / 'geometry.json', dict(Meshes=records))
        return dict(Id='skin', Name='Skin', GeometryDirectory=str(folder), Template='bulk',
                    Method='stiff_panel', Thickness=.002, SurfaceMassMode='thickness')

    def test_folded_perforated_sheet_retains_cad_mass_anchors_and_owned_props(self):
        plate = []
        for x in range(3):
            for y in range(3):
                if x==y==1:
                    continue
                q = np.array([[x,y,0],[x+1,y,0],[x+1,y+1,0],[x,y+1,0]],dtype=float)/10
                plate.extend(q[[[0,1,2],[0,2,3]]])
        flange = np.array([[0,0,0],[.3,0,0],[.3,-.05,.04],[0,-.05,.04]])
        component = self.component([('perforated',plate),('flange',flange[[[0,2,1],[0,3,2]]])])
        anchors = [dict(Id=str(i),Name='Bolt '+str(i),Status='resolved',Position=p) for i,p in enumerate(
            ([.05,.05,0],[.25,.05,0],[.15,.15,.002],[.05,.25,0]))]
        contents = {p:hashlib.sha256(p.read_bytes()).digest() for p in (self.root/'cad').iterdir()}
        part, report = module.generate_component(component,anchors,self.root/'first')
        target = module.read_geometry(component)[1]
        self.assertAlmostEqual(report['mass']['actual_mass_kg'],target[0],places=10)
        np.testing.assert_allclose(report['mass']['actual_center_m'],target[1],atol=1e-10)
        np.testing.assert_allclose(report['mass']['actual_inertia_kg_m2'],target[2],rtol=1e-6,atol=1e-12)
        review = report['settings']['collision']
        self.assertEqual({r['body']:r['boundary_loops'] for r in review['bodies']}, {'perforated':2,'flange':1})
        nodes = {row[0]:row for row in part['nodes'][1:]}
        for a in anchors:
            np.testing.assert_array_equal(nodes['skin_mount_'+a['Id']][1:4],a['Position'])
        self.assertFalse(nodes['skin_mount_2'][-1]['collision'])
        self.assertTrue(report['render_as_rigid_prop'])
        self.assertEqual({row[1] for row in part['props'][1:]},{'perforated','flange'})
        for row in part['props'][1:]:
            self.assertEqual(len(set(row[2:5])),3)
            self.assertTrue(set(row[2:5]) <= nodes.keys())
        for face in part['triangles'][1:]:
            self.assertTrue(all(nodes[n][-1]['collision'] for n in face[:3]))
        for section,count in [('beams',2),('torsionbars',4)]:
            for row in part[section][1:]:
                self.assertTrue(set(row[:count]) <= nodes.keys())
        bars=report['bending']['orientation_restraints']
        self.assertTrue(bars)
        manifest={'mass_allocations':{'skin':{n:row[-1]['nodeWeight'] for n,row in nodes.items()}}}
        trusses={'skin':report['bending']}
        audit=packaged_equilibrium(part,manifest,trusses)['skin']
        mirror_energy=0.
        for bar in bars:
            positions=np.array([nodes[n][1:4] for n in bar['nodes']])
            self.assertAlmostEqual(angle(positions),bar['cad_angle_rad'])
            mirrored=positions*np.array([-1.,1.,1.])
            delta=angle(mirrored)-angle(positions)
            mirror_energy+=.5*bar['spring']*np.arctan2(np.sin(delta),np.cos(delta))**2
        self.assertGreater(mirror_energy,0.)
        self.assertAlmostEqual(audit['reflected_shape_angular_energy_j'],mirror_energy)
        screen=budget_connections(part,node_table(part),[])
        self.assertAlmostEqual(screen['final_step_eigenvalue'],report['bending']['final_step_eigenvalue'],places=6)
        for edit in ('missing','preloaded','softened'):
            altered=copy.deepcopy(part)
            if edit=='missing':altered['torsionbars'].pop()
            elif edit=='preloaded':altered['torsionbars'][-1][-1]['precompressionAngle']=.1
            else:altered['torsionbars'][-1][-1]['spring']*=.1
            with self.assertRaisesRegex(ValueError,'orientation restraints|signed angle'):
                packaged_equilibrium(altered,manifest,trusses)
        hidden = dict(Spacing=.008,Alpha=.35,WrapOffset=.025)
        again, other = module.generate_component(component|hidden,anchors,self.root/'second')
        self.assertEqual(part,again)
        self.assertEqual(report,other)
        self.assertEqual(contents,{p:hashlib.sha256(p.read_bytes()).digest() for p in contents})

    def test_single_triangle_and_zero_authored_bolts(self):
        xyz=np.array([[0.,0,0],[.2,0,0],[0,.15,0]])
        part, report=module.generate_component(self.component([('triangle',xyz[None])]),[],self.root/'result')
        self.assertGreaterEqual(report['collision_triangles'],1)
        self.assertEqual(report['bending']['torsionbars'],0)
        self.assertEqual(report['rank'],3*report['nodes']-6)
        self.assertFalse(any('_mount_' in row[0] for row in part['nodes'][1:]))
        _,_,_,ratios,audit=braced_edges(xyz,[[0,1,2]],np.ones(3)*.01,[],[[0,1],[1,2],[0,2]],.001)
        np.testing.assert_allclose(ratios,1.)
        self.assertEqual(audit['rank'],3)
        self.assertLessEqual(audit['final_step_eigenvalue'],audit['step_limit'])

    def test_flat_sheet_reuses_nearby_bolts_as_collision_corners(self):
        corners=np.array([[0.,0,0],[.4,0,0],[.4,.2,0],[0,.2,0]])
        component=self.component([('sheet',corners[[[0,1,2],[0,2,3]]])])
        bolts=.96*corners+.04*corners.mean(axis=0)
        anchors=[dict(Id=str(i),Status='resolved',Position=p) for i,p in enumerate(bolts)]
        part,report=module.generate_component(component,anchors,self.root/'compact')
        nodes=node_table(part)
        collider={n for face in part['triangles'][1:] for n in face}
        for i,position in enumerate(bolts):
            name='skin_mount_'+str(i)
            self.assertIn(name,collider)
            np.testing.assert_allclose(nodes[name]['position'],position,atol=1e-9)
        self.assertLess(report['nodes'],8)
        self.assertTrue(report['mass']['accepted'])
        self.assertAlmostEqual(sum(n['options']['nodeWeight'] for n in nodes.values()),report['mass']['target_mass_kg'])

    def test_folded_sheet_reduction_preserves_lightest_reference_node(self):
        from stiff_panel_formed import surface
        edge=np.array([[0.,0.,0.],[.45,0.,0.]])
        sheets=[np.vstack((edge,[.1,.24,0.]))[None],np.vstack((edge[::-1],[.3,-.15,.12]))[None]]
        component=self.component(list(zip(('top','side'),sheets)))
        bolts=[.96*p+.04*t[0].mean(axis=0) for t in sheets for p in t[0]]
        anchors=[dict(Id=str(i),Status='resolved',Position=p) for i,p in enumerate(bolts)]
        meshes,moments,_=module.read_geometry(component)
        span=np.linalg.norm(np.ptp(np.concatenate(sheets).reshape(-1,3),axis=0))
        reference=surface(meshes,anchors,moments,min(.003,max(.001,.0035*span)),.002)
        part,_=module.generate_component(component,anchors,self.root/'folded')
        self.assertLessEqual(len(part['nodes'])-1,len(reference[0]))
        self.assertGreaterEqual(min(row[-1]['nodeWeight'] for row in part['nodes'][1:]),min(reference[3])-1e-10)

    def test_solid_is_ineligible(self):
        folder=self.root/'solid'
        box_geometry(folder,(.3,.2,.02))
        comp=dict(Id='solid',Name='Solid',GeometryDirectory=str(folder),Template='bulk',Method='stiff_panel',Thickness=.002)
        with self.assertRaisesRegex(ValueError,'surface bodies'):
            module.generate_component(comp,[],self.root/'result')

    def test_full_vehicle_preserves_balanced_panel_and_package_rejects_corrupted_edges(self):
        xyz=np.array([[0.,0,0],[.4,0,0],[.4,.2,0],[0,.2,0]])
        comp=self.component([('sheet',xyz[[[0,1,2],[0,2,3]]])])|dict(MvpRole='panel')
        frame=dict(nodes=[['id','posX','posY','posZ'],['f',0,0,-.1,dict(nodeWeight=1.)]],beams=[['id1:','id2:']])
        graph=Structure(frame)
        graph.geometry_component(comp,[[-.0,.02,0],[.35,.18,0]],self.root/'generation',None)
        part=graph.finish()
        raw=json.loads((self.root/'generation/skin/component.jbeam').read_bytes())['skin']
        expected={tuple(row[:2]):row[2] for row in raw['beams'][1:]}
        actual={tuple(row):o for row,o in module.expand(part['beams'])}
        for pair,original in expected.items():
            for key in ('beamSpring','beamDamp','beamPrecompression'):
                self.assertEqual(original[key],actual[pair][key])
        manifest=dict(mass_allocations=graph.mass_allocations,component_reports=graph.reports,
                      vehicle_directory='vehicles/mock',main_jbeam='mock.jbeam',main_part='mock')
        trusses={'skin':graph.reports['skin']['representation']['bending']}
        audit=packaged_equilibrium(part,manifest,trusses)['skin']
        self.assertLess(audit['maximum_node_resultant_n'],1e-6)
        for change in ('spring','coordinate'):
            bad=copy.deepcopy(part)
            if change=='spring':
                row=next(row for row in bad['beams'][1:] if isinstance(row,list) and abs(row[2]['beamPrecompression']-1.)>.2)
                row[2]['beamSpring']*=.3
            else:
                row=next(row for row in bad['nodes'][1:] if isinstance(row,list) and row[0] in graph.mass_allocations['skin'])
                row[3]+=.01
            contents={'vehicles/mock/mock.jbeam':json.dumps({'mock':bad}).encode()}
            with self.assertRaisesRegex(ValueError,'internal beams exert'):
                package_revision(self.root/change,{},manifest,contents,{},None,'diagnostic')
            self.assertFalse((self.root/change).exists())


if __name__=='__main__':
    unittest.main()
