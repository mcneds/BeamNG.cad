import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from test_components import module,box_geometry
from test_surface_components import sheet_geometry
import auto_connect as auto
import component_representation as representation
from attachment_contract import resolve as resolve_attachments
from prepare_frame import read_stl, write_stl
from planned_mounts import insert_mounts
from vehicle_templates import frame_mount_plan


class AutoConnectTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def project(self):
        box_geometry(self.root/'frame',(1.2,1.,.1),(0,0,-.08),mass=20)
        sheet_geometry(self.root/'panel')
        return dict(Components=[dict(Id='frame',Name='Frame',MvpRole='frame',Template='calibrated_frame',GeometryDirectory=str(self.root/'frame')),
          dict(Id='panel',Name='Panel',MvpRole='panel_front',Template='panel',Thickness=.002,SurfaceMassMode='thickness',GeometryDirectory=str(self.root/'panel'))],Anchors=[],Connections=[],JointWorkspace=dict(Placements=[dict(ComponentId='frame',Fixed=True),dict(ComponentId='panel',Fixed=True)]))
    def preview(self,p):
        return auto.proposals(p)
    def test_corners_inward_support_and_independent_editable_bolts(self):
        p=self.project();before=copy.deepcopy(p);result=self.preview(p);row=next(r for r in result['Rows'] if r['Id']=='panel')
        self.assertEqual(row['Status'],'ready');self.assertEqual(len(row['Connections']),4);self.assertEqual(p,before)
        for mount in row['Connections']:
            self.assertEqual(mount['ReleaseSet'],'');self.assertLess(mount['Normal'][2],0);self.assertAlmostEqual(mount['SupportPosition'][2],-.03)
        applied=auto.apply(p,[row]);second=auto.apply(applied,[row]);self.assertEqual(applied,second)
        edited=copy.deepcopy(applied);edited['Connections'][0]['Strength']=1234
        self.assertEqual(next(r for r in self.preview(edited)['Rows'] if r['Id']=='panel')['Status'],'manual')
        with self.assertRaisesRegex(ValueError,'Manual/edited'):auto.apply(edited,[row])
    def test_missing_support_requires_opt_in_to_use_offset_frame_locators(self):
        p=self.project()
        row,=auto.proposals(p,search=.001)['Rows']
        self.assertEqual('needs_input',row['Status']);self.assertNotIn('Connections',row)
        row,=auto.proposals(p,inset=.02,search=.001,allow_missing_support=True)['Rows']
        self.assertEqual('ready',row['Status']);self.assertIn('4 of 4 sites',row['Issue'])
        saved=json.loads(json.dumps(auto.apply(p,[row])))
        self.assertEqual('ready',auto.proposals(saved,search=.001,allow_missing_support=True)['Rows'][0]['Status'])
        mounts=resolve_attachments(saved)
        self.assertEqual(4,len(mounts));self.assertEqual(4,len({m['group'] for m in mounts if m['group']}))
        spec=dict(hardpoints={},attachment_contract=mounts,frame_component='frame')
        plan=frame_mount_plan(spec,p['Components'])
        shell=[(axis*sign).tolist() for axis in np.eye(3) for sign in (-1,1)]
        frame=dict(nodes=[['id','posX','posY','posZ']]+[[str(i),*point,dict(nodeWeight=1.)] for i,point in enumerate(shell)],beams=[['id1:','id2:']])
        patches=insert_mounts(frame,plan)
        nodes={n[0]:np.array(n[1:4]) for n in frame['nodes'][1:]}
        for mount in mounts:
            self.assertEqual('frame',mount['parent']);self.assertIsNone(mount['support_position'])
            self.assertEqual(mount['position'],mount['parent_position'])
            corner=np.copysign([.5,.4,0],mount['position'])
            self.assertAlmostEqual(.02,np.linalg.norm(corner-mount['position']),places=7)
            patch=patches['fastener_'+mount['id']]
            self.assertEqual('short',patch['mode']);self.assertEqual(3,len(patch['parents']))
            self.assertTrue(patch['frame_supports'])
            for locator in patch['parents']:
                self.assertAlmostEqual(.006,np.linalg.norm(nodes[locator]-mount['position']))
        for name in ('frame', 'panel'):
            geometry = self.root/name/'geometry.json'
            data = json.loads(geometry.read_text())
            data['Meshes'][0]['Id'] = 'companion-'+name
            module.write(geometry, data)
        self.assertEqual(mounts, resolve_attachments(saved))
        edited = copy.deepcopy(saved)
        edited['Connections'][0]['Strength'] += 1
        with self.assertRaisesRegex(ValueError, 'unchanged approval to use frame locators'):
            resolve_attachments(edited)

    def test_reviewed_pattern_survives_preview_and_build_with_linked_release(self):
        project=self.project()
        row,=auto.proposals(project,search=.001,allow_missing_support=True)['Rows']
        saved=auto.apply(project,[row])
        before=copy.deepcopy(saved)
        sites=[dict(Id=c['Id'],Keep=i!=3,ReleaseSet='upper' if i<2 else '')
               for i,c in enumerate(saved['Connections'])]
        review=dict(Sites=sites,Protected=True)
        revised=auto.review_fastener_pattern(saved,'panel',review)
        self.assertEqual(before,saved)
        self.assertEqual(saved['Anchors'],revised['Anchors'])
        reopened=json.loads(json.dumps(revised))
        mounts=resolve_attachments(reopened)
        self.assertEqual([s['Id'] for s in sites[:3]],[m['id'] for m in mounts])
        self.assertEqual(mounts[0]['group'],mounts[1]['group'])
        self.assertNotEqual(mounts[0]['group'],mounts[2]['group'])
        self.assertTrue(all(c['GeneratedHash']==auto.connection_hash(c) for c in reopened['Connections']))
        self.assertEqual('reviewed',auto.proposals(reopened)['Rows'][0]['Status'])
        with self.assertRaisesRegex(ValueError,'protected'):auto.apply(reopened,[row])
        with self.assertRaisesRegex(ValueError,'changed'):auto.review_fastener_pattern(reopened,'panel',review)
        unlock=dict(Sites=sites[:3],Protected=False)
        self.assertEqual('ready',auto.proposals(auto.review_fastener_pattern(reopened,'panel',unlock),
                         search=.001,allow_missing_support=True)['Rows'][0]['Status'])
        sites[2]['Keep']=False
        with self.assertRaisesRegex(ValueError,'three resolved'):auto.review_fastener_pattern(saved,'panel',review)

    def test_group_edit_does_not_sign_an_existing_unreviewed_change(self):
        project=self.project()
        row,=auto.proposals(project,search=.001,allow_missing_support=True)['Rows']
        saved=auto.apply(project,[row])
        bolt=saved['Connections'][0]
        old_hash=bolt['GeneratedHash']
        bolt['Strength']+=10
        sites=[dict(Id=c['Id'],Keep=True,ReleaseSet='linked') for c in saved['Connections']]
        revised=auto.review_fastener_pattern(saved,'panel',dict(Sites=sites,Protected=True))
        edited=revised['Connections'][0]
        self.assertEqual(old_hash,edited['GeneratedHash'])
        self.assertNotEqual(old_hash,auto.connection_hash(edited))

    def test_pattern_review_keeps_other_panel_and_permanent_support(self):
        project=self.project()
        second=dict(project['Components'][1],Id='second',Name='Other panel')
        project['Components'].append(second)
        rows=auto.proposals(project)['Rows']
        saved=auto.apply(project,rows)
        anchors={a['Id']:a for a in saved['Anchors']}
        our=[c for c in saved['Connections'] if anchors[c['AnchorB']]['ComponentId']=='panel']
        other=[c for c in saved['Connections'] if c not in our]
        self.assertEqual(len(other),4)
        our[0]['Template']='fixed'
        sites=[dict(Id=c['Id'],Keep=i!=0,ReleaseSet='') for i,c in enumerate(our[1:])]
        revised=auto.review_fastener_pattern(saved,'panel',dict(Sites=sites,Protected=True))
        self.assertIn(our[0],revised['Connections'])
        self.assertTrue(all(c in revised['Connections'] for c in other))
        self.assertNotIn('FastenerPatternReviewed',revised['Components'][-1])
        status={r['ComponentId']:r['Status'] for r in auto.proposals(revised)['Rows']}
        self.assertEqual({'panel':'reviewed','second':'ready'},status)

    def test_unlock_after_last_site_removed_in_fastener_editor(self):
        project=self.project()
        project['Components'][1]['FastenerPatternReviewed']=True
        revised=auto.review_fastener_pattern(project,'panel',dict(Sites=[],Protected=False))
        self.assertEqual('ready',auto.proposals(revised)['Rows'][0]['Status'])
    def test_sheet_proposals_need_geometry_but_no_thickness_or_density(self):
        p=self.project();panel=p['Components'][1];panel.pop('Thickness')
        sheet=self.root/'unconfigured-sheet';sheet_geometry(sheet,density=0)
        panel['GeometryDirectory']=str(sheet)
        with self.assertRaisesRegex(ValueError,'Surface thickness'):module.read_geometry(panel)
        row=next(r for r in self.preview(p)['Rows'] if r['Id']=='panel')
        self.assertEqual('ready',row['Status'])
        self.assertEqual(4,len(resolve_attachments(auto.apply(p,[row]))))
    def test_save_reload_numeric_format_preserves_generated_bolts(self):
        p=self.project();row=next(r for r in self.preview(p)['Rows'] if r['Id']=='panel');saved=auto.apply(p,[row])
        for bolt in saved['Connections']:
            bolt['Strength']=int(bolt['Strength']);bolt['Spring']=0;bolt['Damping']=0
            bolt['Normal']=[int(v) if v==int(v) else v for v in bolt['Normal']]
        self.assertEqual(next(r for r in self.preview(saved)['Rows'] if r['Id']=='panel')['Status'],'ready')

    def test_whole_fastener_opt_in_preserves_legacy_site_approval_and_choice(self):
        p=self.project()
        p['JointWorkspace']['Mode']='authored'
        kwargs=dict(search=.001,allow_missing_support=True)
        legacy,=auto.proposals(p,**kwargs)['Rows']
        saved=auto.apply(p,[legacy])
        self.assertTrue(all('StrengthBasis' not in c for c in saved['Connections']))
        bolt=saved['Connections'][0]
        bolt['StrengthBasis']='whole_fastener'
        self.assertEqual(bolt['GeneratedHash'],auto.connection_hash(bolt))
        anchors={a['Id']:a for a in saved['Anchors']}
        owners={c['Id']:c for c in saved['Components']}
        auto.validate_saved_connection(bolt,anchors[bolt['AnchorA']],anchors[bolt['AnchorB']],owners,{})
        row,=auto.proposals(saved,**kwargs)['Rows']
        self.assertEqual(saved['Connections'],row['Connections'])
        for basis in ('whole_fastener','per_beam'):
            row,=auto.proposals(saved,strength_basis=basis,**kwargs)['Rows']
            self.assertEqual('ready',row['Status'])
            self.assertEqual([c['GeneratedHash'] for c in legacy['Connections']],[c['GeneratedHash'] for c in row['Connections']])
            self.assertTrue(all(c.get('StrengthBasis')==('whole_fastener' if basis=='whole_fastener' else None) for c in row['Connections']))
        changed=copy.deepcopy(bolt)
        changed['Strength']+=1
        self.assertNotEqual(changed['GeneratedHash'],auto.connection_hash(changed))
        p['JointWorkspace']['Mode']='legacy'
        with self.assertRaisesRegex(ValueError,'native joint authoring'):
            auto.proposals(p,strength_basis='whole_fastener')

    def test_saved_whole_fastener_matches_site_after_companion_body_id_remap(self):
        p=self.project()
        p['JointWorkspace']['Mode']='authored'
        row,=auto.proposals(p)['Rows']
        saved=auto.apply(p,[row])
        saved['Connections'][0]['StrengthBasis']='whole_fastener'
        saved['Connections'][1]['ReleaseExtension']=.006
        geometry=self.root/'panel'/'geometry.json'
        data=json.loads(geometry.read_text())
        data['Meshes'][0]['Id']='companion-panel'
        module.write(geometry,data)
        remapped,=auto.proposals(saved)['Rows']
        self.assertEqual('ready',remapped['Status'])
        chosen,=[c for c in remapped['Connections'] if c.get('StrengthBasis')=='whole_fastener']
        limited,=[c for c in remapped['Connections'] if c.get('ReleaseExtension')]
        self.assertEqual(limited['ReleaseExtension'],.006)
        self.assertNotEqual(limited['GeneratedKey'],saved['Connections'][1]['GeneratedKey'])
        self.assertNotEqual(chosen['GeneratedKey'],saved['Connections'][0]['GeneratedKey'])

        updated_anchors={a['Id']:a['Position'] for a in remapped['Anchors']}
        old=next(a for a in saved['Anchors'] if a['Id']==saved['Connections'][0]['AnchorB'])
        self.assertEqual(old['Position'],updated_anchors[chosen['AnchorB']])
        old['Position']=[100,100,100]
        ambiguous,=auto.proposals(saved)['Rows']
        self.assertEqual('needs_input',ambiguous['Status'])
        self.assertIn('Cannot match',ambiguous['Issue'])

    def test_release_stretch_is_optional_preserved_overridable_and_short_link_only(self):
        project = self.project()
        project['JointWorkspace']['Mode'] = 'authored'
        baseline, = auto.proposals(project)['Rows']
        saved = auto.apply(project, [baseline])
        saved['Connections'][0]['ReleaseExtension'] = .006
        saved['Connections'][1]['StrengthBasis'] = 'whole_fastener'
        preserved, = auto.proposals(saved)['Rows']
        self.assertEqual(preserved['Status'], 'ready')
        self.assertEqual(preserved['Connections'], saved['Connections'])
        updated, = auto.proposals(saved, release_extension=.018)['Rows']
        for row in updated['Connections']:
            self.assertEqual(row.get('ReleaseExtension'), None if row.get('StrengthBasis') else .018)
            self.assertEqual(row['Strength'], 4000)
        cleared, = auto.proposals(saved, release_extension=0)['Rows']
        self.assertTrue(all('ReleaseExtension' not in row for row in cleared['Connections']))
        whole, = auto.proposals(saved, strength_basis='whole_fastener')['Rows']
        self.assertTrue(all('ReleaseExtension' not in row for row in whole['Connections']))
        with self.assertRaisesRegex(ValueError, 'short breakable'):
            auto.proposals(saved, strength_basis='whole_fastener', release_extension=.006)
        for bad in (-.001, float('inf'), float('nan'), True):
            with self.assertRaisesRegex(ValueError, 'finite positive'):
                auto.proposals(saved, release_extension=bad)
        project['JointWorkspace']['Mode'] = 'legacy'
        with self.assertRaisesRegex(ValueError, 'full vehicle'):
            auto.proposals(project, release_extension=.006)
        project['TemplateDefinitionPath'] = 'reviewed.json'
        reviewed, = auto.proposals(project, release_extension=.006)['Rows']
        self.assertEqual(reviewed['Status'], 'ready')
        self.assertTrue(all(c['ReleaseExtension'] == .006 for c in reviewed['Connections']))
    def test_mounts_survive_reordered_tessellation_and_appearance_changes(self):
        p=self.project();row=next(r for r in self.preview(p)['Rows'] if r['Id']=='panel');saved=auto.apply(p,[row])
        expected=resolve_attachments(saved)
        legacy=copy.deepcopy(saved)
        legacy_hash=auto.geometry_hash(p['Components'][0])
        for anchor in legacy['Anchors']:
            if anchor['ComponentId']=='frame':anchor['GeometryHash']=legacy_hash
        self.assertEqual(expected,resolve_attachments(legacy))
        metadata=self.root/'frame'/'geometry.json';data=json.loads(metadata.read_text())
        record=data['Meshes'][0];mesh=metadata.parent/record['File']
        triangles=read_stl(mesh)
        reordered=[triangle[::-1] for triangle in triangles[::-1]]
        write_stl(mesh,reordered)
        record['AppearanceGroups']=[dict(StartTriangle=0,TriangleCount=len(triangles),Appearance=dict(BaseColor=[.1,.2,.3,1]))]
        metadata.write_text(json.dumps(data))
        self.assertEqual(expected,resolve_attachments(saved))
        with self.assertRaisesRegex(ValueError,'mounting geometry changed'):resolve_attachments(legacy)
        x,y,z=reordered[0][0];reordered[0][0]=(x+.001,y,z)
        write_stl(mesh,reordered)
        self.assertEqual(expected,resolve_attachments(saved))

    def test_companion_body_id_remap_and_unrelated_frame_body_removal_keep_exact_sites(self):
        project = self.project()
        frame, panel = project['Components']
        tab = self.root/'tab'
        box_geometry(tab, (.02,.03,.003), (.9,.9,.03))
        frame_root = self.root/'frame'
        (frame_root/'tab.stl').write_bytes((tab/'body.stl').read_bytes())
        geometry = frame_root/'geometry.json'
        data = json.loads(geometry.read_text())
        removed = json.loads((tab/'geometry.json').read_text())['Meshes'][0]
        data['Meshes'].append(removed | dict(File='tab.stl'))
        module.write(geometry, data)
        frame['BodyIds'] = ['frame', 'tab']
        panel['BodyIds'] = ['panel']
        row, = self.preview(project)['Rows']
        saved = auto.apply(project, [row])
        expected = resolve_attachments(saved)
        data['Meshes'].pop()
        data['Meshes'][0]['Id'] = 'companion-frame'
        module.write(geometry, data)
        panel_geometry = self.root/'panel'/'geometry.json'
        panel_data = json.loads(panel_geometry.read_text())
        panel_data['Meshes'][0]['Id'] = 'companion-panel'
        module.write(panel_geometry, panel_data)
        saved['Components'][0]['BodyIds'] = ['companion-frame']
        saved['Components'][1]['BodyIds'] = ['companion-panel']
        before = copy.deepcopy(saved)
        self.assertEqual(expected, resolve_attachments(saved))
        self.assertEqual(before, saved)

    def test_changed_saved_panel_point_names_child_owner(self):
        project = self.project()
        row, = self.preview(project)['Rows']
        saved = auto.apply(project, [row])
        moved = self.root/'moved'
        sheet_geometry(moved, offset=(0,0,.002))
        saved['Components'][1]['GeometryDirectory'] = str(moved)
        with self.assertRaisesRegex(ValueError, r'panel \(Panel\).*saved point no longer touches'):
            resolve_attachments(saved)

    def test_saved_point_cannot_choose_between_overlapping_panel_bodies(self):
        project = self.project()
        row, = self.preview(project)['Rows']
        saved = auto.apply(project, [row])
        geometry = self.root/'panel'/'geometry.json'
        data = json.loads(geometry.read_text())
        data['Meshes'].append(data['Meshes'][0] | dict(Id='overlap', Body='Overlapping sheet'))
        module.write(geometry, data)
        with self.assertRaisesRegex(ValueError, r'panel \(Panel\).*multiple assigned bodies.*Overlapping sheet'):
            resolve_attachments(saved)

    def test_new_nearer_support_cannot_redirect_saved_hit(self):
        project = self.project()
        row, = self.preview(project)['Rows']
        saved = auto.apply(project, [row])
        blocker = self.root/'blocker'
        box_geometry(blocker, (1.2,1.,.002), (0,0,-.016))
        frame_root = self.root/'frame'
        (frame_root/'blocker.stl').write_bytes((blocker/'body.stl').read_bytes())
        geometry = frame_root/'geometry.json'
        data = json.loads(geometry.read_text())
        added = json.loads((blocker/'geometry.json').read_text())['Meshes'][0]
        data['Meshes'].append(added | dict(File='blocker.stl'))
        module.write(geometry, data)
        with self.assertRaisesRegex(ValueError, r'parent \(Frame\).*no longer hits the same place'):
            resolve_attachments(saved)
    def test_fixed_moving_role_flagged(self):
        p=self.project();p['Components'][1]['MvpRole']='fl_wheel'
        row=next(r for r in self.preview(p)['Rows'] if r['Id']=='panel');self.assertIn('moving role',row['Issue'])

    def test_only_physical_panels_appear_in_automatic_fastener_review(self):
        p=self.project()
        box_geometry(self.root/'tank',(.8,.7,.015),(0,0,-.011))
        for name,role in [('tank','accessory'),('seat','accessory'),('tab','accessory'),('steering','steering_wheel'),('wheel','fl_wheel')]:
            p['Components'].append(dict(Id=name,Name=name,MvpRole=role,Template='bulk',GeometryDirectory=str(self.root/name)))
            p['JointWorkspace']['Placements'].append(dict(ComponentId=name,Fixed=True))
        p['Components'].append(dict(Id='trim',Name='Trim',MvpRole='panel_side',Template='panel',Representation='visual_only'))
        p['Anchors']=[dict(Id=owner,Name=owner,ComponentId=owner,Status='resolved',Position=[0,0,0]) for owner in ('frame','tank')]
        existing=dict(Id='tank-mount',Name='Tank mount',AnchorA='frame',AnchorB='tank',Template='fixed')
        p['Connections']=[existing]
        proposed=self.preview(p)['Rows']
        self.assertEqual(['panel'],[r['ComponentId'] for r in proposed])
        self.assertEqual({'frame'},{site['parent'] for site in proposed[0]['Preview']})
        self.assertEqual({'breakable_fastener'},{connection['Template'] for connection in proposed[0]['Connections']})
        self.assertIn(existing,auto.apply(p,proposed)['Connections'])
        with self.assertRaisesRegex(ValueError,'only creates breakable panel fasteners'):
            auto.apply(p,[dict(proposed[0],ComponentId='tank')])
        p['Components'][1]['Representation']='visual_only'
        self.assertEqual([],self.preview(p)['Rows'])

    def test_fixed_tabs_with_explicit_rigid_mounts_can_support_panel_bolts(self):
        p=self.project()
        box_geometry(self.root/'tab',(1.2,1.,.015),(0,0,-.011))
        p['Components'].append(dict(Id='tab',Name='Tab',MvpRole='accessory',Template='bulk',GeometryDirectory=str(self.root/'tab')))
        p['JointWorkspace']['Placements'].append(dict(ComponentId='tab',Fixed=True))
        for i,position in enumerate(([.2,0,-.02],[-.2,0,-.02],[0,.2,-.02])):
            for owner in ('frame','tab'):
                p['Anchors'].append(dict(Id=owner+str(i),Name=owner,ComponentId=owner,Status='resolved',Position=position))
            p['Connections'].append(dict(Id='tab'+str(i),Name='Tab mount',AnchorA='frame'+str(i),AnchorB='tab'+str(i),Template='fixed'))
        proposed=self.preview(p)['Rows']
        self.assertEqual(['panel'],[r['ComponentId'] for r in proposed])
        self.assertEqual({'tab'},{site['parent'] for site in proposed[0]['Preview']})
        box_geometry(self.root/'partial-tab',(.6,1.,.015),(-.3,0,-.011))
        p['Components'][-1]['GeometryDirectory']=str(self.root/'partial-tab')
        mixed,=auto.proposals(p,search=.02,allow_missing_support=True)['Rows']
        self.assertEqual('ready',mixed['Status']);self.assertIn('2 of 4 sites',mixed['Issue'])
        self.assertEqual([('tab',True)]*2+[('frame',False)]*2,
                         [(site['parent'],site['support'] is not None) for site in mixed['Preview']])
        p['Components'][-1]['GeometryDirectory']=str(self.root/'tab')
        (self.root/'tab'/'geometry.json').unlink()
        failed=auto.proposals(p,search=.02)['Rows']
        self.assertEqual(['panel'],[r['ComponentId'] for r in failed])
        self.assertIn('Unavailable support geometry: Tab',failed[0]['Issue'])

    def test_winding_does_not_change_corner_positions(self):
        t=sheet_geometry(self.root/'shape');a=auto.panel_sites(t);b=auto.panel_sites(t[:,::-1]);np.testing.assert_allclose([p for p,n in a],[p for p,n in b])
    def test_radius_contributes_one_site_with_coarse_and_fine_tessellation(self):
        layouts=[]
        for divisions in (2,3,6,17):
            angle=np.linspace(0,np.pi/2,divisions+1)
            arc=np.column_stack((.4+.1*np.cos(angle),.3+.1*np.sin(angle),np.zeros_like(angle)))
            boundary=np.vstack((arc,[[-.5,.4,0],[-.5,-.4,0],[.5,-.4,0]]))
            triangles=np.array([[np.zeros(3),a,b] for a,b in zip(boundary,np.roll(boundary,-1,axis=0))])
            sites=auto.panel_sites(triangles)
            self.assertEqual(4,len(sites))
            locations=np.array([point for point,_ in sites])
            on_radius,=locations[(locations[:,0]>.4)&(locations[:,1]>.3)]
            self.assertLess(np.linalg.norm(on_radius-np.array([.464,.364,0])),.005)
            layouts.append(locations)
        for layout in layouts[1:]:
            np.testing.assert_allclose(layout,layouts[0],atol=.004)

    def test_discrete_corners_of_octagonal_panel_keep_separate_sites(self):
        angle=np.arange(8)*np.pi/4
        boundary=np.column_stack((.5*np.cos(angle),.5*np.sin(angle),np.zeros_like(angle)))
        triangles=np.array([[np.zeros(3),a,b] for a,b in zip(boundary,np.roll(boundary,-1,axis=0))])
        self.assertEqual(8,len(auto.panel_sites(triangles)))

    def test_closed_solid_panel_with_different_skin_triangulations(self):
        t=box_geometry(self.root/'solid-panel',(1.,.6,.002));sites=auto.panel_sites(t)
        self.assertEqual(len(sites),4)
        for p,n in sites:self.assertLess(abs(p[0]),.5);self.assertLess(abs(p[1]),.3);self.assertAlmostEqual(abs(p[2]),.001)


class RepresentationTests(AutoConnectTests):
    def test_zero_mass_is_never_silent(self):
        p=self.project();skin=p['Components'][1];skin.update(MassPolicy='exclude',Representation='physical')
        with self.assertRaisesRegex(ValueError,'zero mass'):representation.validate(p,module.read_geometry)
        skin.update(Representation='visual_only',VisualParentId='frame')
        with self.assertRaisesRegex(ValueError,'acknowledge'):representation.validate(p,module.read_geometry)
        skin['MassAcknowledgement']=representation.acknowledgement(skin);representation.validate(p,module.read_geometry)
        skin['Thickness']=.004
        with self.assertRaisesRegex(ValueError,'acknowledge'):representation.validate(p,module.read_geometry)
    def test_visual_mass_transfers_once_with_parallel_axis_inertia(self):
        p=self.project();skin=p['Components'][1];skin.update(Representation='visual_only',VisualParentId='frame',MassPolicy='custom',CustomMassKg=2.)
        baseline=module.read_geometry(p['Components'][0])[1];visual=module.read_geometry(skin)[1];actual,report=representation.physical_project(p,module.read_geometry)
        self.assertEqual(len(actual['Components']),1);moments=module.read_geometry(actual['Components'][0])[1];expected=representation.combine([baseline,visual])
        for x,y in zip(moments,expected):np.testing.assert_allclose(x,y)
        self.assertEqual(moments[0],22.);self.assertNotIn('_VisualMass',p['Components'][0]);self.assertEqual(len(report['contributions']),1)
    def test_visual_parent_chain_is_rejected(self):
        p=self.project();p['Components'][1].update(Representation='visual_only',VisualParentId='panel')
        with self.assertRaisesRegex(ValueError,'physical visual parent'):representation.validate(p,module.read_geometry)
    def test_custom_sheet_mass_without_material(self):
        sheet_geometry(self.root/'no-material',density=0)
        comp=dict(GeometryDirectory=str(self.root/'no-material'),MassPolicy='custom',CustomMassKg=3.,Thickness=0)
        self.assertAlmostEqual(module.read_geometry(comp)[1][0],3.)
    def test_combined_mass_is_fitted_on_existing_graph_without_changing_beams(self):
        import itertools
        from frame_harness.build import node_table
        xyz=list(itertools.product((-.6,0,.6),(-.5,0,.5),(-.13,-.08,-.03,0)))
        part=dict(nodes=[['id','posX','posY','posZ']]+[[str(i),*p,dict(nodeWeight=1)] for i,p in enumerate(xyz)],beams=[['id1:','id2:'],['0','1',dict(beamSpring=1234)]])
        p=self.project();p['Components'][1].update(Representation='visual_only',VisualParentId='frame',MassPolicy='custom',CustomMassKg=2.)
        physical,_=representation.physical_project(p,module.read_geometry);moments=module.read_geometry(physical['Components'][0])[1]
        original=copy.deepcopy(part['beams']);report=representation.refit_existing_part(part,moments);nodes=node_table(part)
        masses=np.array([n['mass'] for n in nodes.values()]);positions=np.array([n['position'] for n in nodes.values()])
        self.assertTrue(report['accepted']);self.assertEqual(part['beams'],original);self.assertTrue((masses>0).all())
        self.assertAlmostEqual(sum(masses),22.,places=6);np.testing.assert_allclose((masses[:,None]*positions).sum(axis=0)/sum(masses),moments[1],atol=1e-5)
        r=positions-moments[1];inertia=sum(m*(v@v*np.eye(3)-np.outer(v,v)) for m,v in zip(masses,r))
        self.assertLess(np.linalg.norm(inertia-moments[2])/np.linalg.norm(moments[2]),1e-4)
    def test_carried_mass_never_reduces_sealed_host_node_mass(self):
        import itertools
        xyz=np.array(list(itertools.product((-1.,1.),repeat=3)))
        original=np.arange(1.,9.)
        part=dict(nodes=[['id','posX','posY','posZ']]+[[str(i),*p,dict(nodeWeight=m)] for i,(p,m) in enumerate(zip(xyz,original))],
                  beams=[['id1:','id2:'],['0','1',dict(beamSpring=1234)]])
        beams=copy.deepcopy(part['beams'])
        report=representation.refit_existing_part(part,None,[dict(mass=2.,center=[0,0,0],inertia=(4*np.eye(3)).tolist())])
        added=np.array([v[-1]['nodeWeight'] for v in part['nodes'][1:]])-original
        self.assertTrue(report['accepted']);self.assertTrue((added>0).all())
        self.assertAlmostEqual(added.sum(),2.);np.testing.assert_allclose(added@xyz,0,atol=1e-10)
        inertia=sum(m*(p@p*np.eye(3)-np.outer(p,p)) for m,p in zip(added,xyz))
        np.testing.assert_allclose(inertia,4*np.eye(3),atol=1e-10);self.assertEqual(part['beams'],beams)

    def test_custom_mass_is_partitioned_between_moving_members(self):
        import json,shutil
        from translating_rack import member_component
        box_geometry(self.root/'small',(1,1,1));box_geometry(self.root/'large',(2,1,1))
        whole=self.root/'whole';whole.mkdir();meshes=[]
        for name in ('small','large'):
            mesh=json.loads((self.root/name/'geometry.json').read_text())['Meshes'][0];mesh['File']=name+'.stl';meshes.append(mesh);shutil.copy2(self.root/name/'body.stl',whole/mesh['File'])
        module.write(whole/'geometry.json',dict(Meshes=meshes))
        parent=dict(Id='rack',Name='Rack',MassPolicy='custom',CustomMassKg=12.,GeometryDirectory=str(whole))
        p=dict(Components=[parent],JointWorkspace=dict(Members=[dict(Id=n,Name=n,ComponentId='rack',GeometryDirectory=str(self.root/n),BodyIds=[n],Selections=[]) for n in ('small','large')]))
        self.assertAlmostEqual(module.read_geometry(member_component(p,'rack','small'))[1][0],4.)
        self.assertAlmostEqual(module.read_geometry(member_component(p,'rack','large'))[1][0],8.)


if __name__=='__main__':unittest.main()
