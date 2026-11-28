import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
import coilover_visuals as cv
import vehicle_revisions as r
from prepare_frame import write_stl


class CoiloverVisualTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.component=dict(Id='shock',Name='Coilover',MvpRole='fl_spring_damper',AppearanceCoilover=dict(HousingMount='top',Pieces=[]))
        self.points={'a':[.2,.1,.8],'b':[.4,.2,.4],'roll':[.6,.1,.5],'other':[0,0,0]}
        self.part=dict(nodes=[['id','posX','posY','posZ']]+[[n,*p,dict(nodeWeight=2,group=['shock_structure'])] for n,p in self.points.items()],
            beams=[['id1:','id2:'],['a','b',dict(beamSpring=17000,beamDamp=300,beamType='|BOUNDED')]],
            flexbodies=[['mesh','[group]:','nonFlexMaterials'],['old',['shock_structure'],[]]])
        self.manifest=dict(model='fixture_aaaaaaaa',vehicle_directory='vehicles/fixture_aaaaaaaa',kind='exported_vehicle',version=1,
            mass_allocations={'shock':{'a':1,'b':1}},template_definition={'hardpoints':{'FL':dict(shock_top=self.points['a'],shock_bottom=self.points['b'])}},
            wheels={'FL':dict(coilover_spring=dict(crossover_compression_m=.19))},
            component_parts={'shock':'fixture_aaaaaaaa'},component_meshes={'shock':['old']},render_bindings={'shock':['shock_structure']},nodes={},expected_dry_mass_kg=8)
        for index,kind in enumerate(cv.KINDS):
            folder=self.root/kind;folder.mkdir();tri=np.array([[[.2,.1,.7],[.22,.1,.7],[.2,.1,.6]]])
            # Source export convention is SolidWorks Y-up.
            sw=tri[:,:,[0,2,1]]*np.array([1,1,-1]);write_stl(folder/'part.stl',sw)
            record=dict(Id=kind,File='part.stl',AppearanceGroups=[dict(StartTriangle=0,TriangleCount=1,Appearance=dict(BaseColor=[index/3,.3,.6,1],Roughness=.3,Metallic=.5))])
            (folder/'geometry.json').write_text(json.dumps(dict(Meshes=[record])))
            self.component['AppearanceCoilover']['Pieces'].append(dict(Kind=kind,BodyIds=[kind],GeometryDirectory=str(folder)))
        self.project=dict(Identity=dict(id='a'*32,namespace='fixture_aaaaaaaa'),Components=[self.component])
        self.key='vehicles/fixture_aaaaaaaa/fixture_aaaaaaaa.jbeam'
        self.assets={self.key:r.canonical({'fixture_aaaaaaaa':self.part}),'vehicles/fixture_aaaaaaaa/fixture_aaaaaaaa.dae':b'<COLLADA/>','vehicles/fixture_aaaaaaaa/main.materials.json':b'{}',
            'vehicles/fixture_aaaaaaaa/base.pc':b'{}','vehicles/fixture_aaaaaaaa/info.json':b'{}','vehicles/fixture_aaaaaaaa/info_base.json':b'{}'}
        r.package_revision(self.root/'baseline',self.project,self.manifest,self.assets,{},'','fixture')
        self.project['LastBuildReceipt']=str(self.root/'baseline/static_frame_build.json')

    def tearDown(self):self.temp.cleanup()

    def spring_fit(self, mode):
        value=self.component['AppearanceCoilover']
        value['Procedure']=dict(Enabled=True)
        origin=np.array(self.points['a'])
        axis=np.array(self.points['b'])-origin;axis/=np.linalg.norm(axis)
        at=lambda station:(origin+station*axis).tolist()
        main=dict(mean_diameter_m=.08,wire_diameter_m=.006,turns=4,winding='right',
                  appearance=dict(BaseColor=[.8,.1,.2,1],Roughness=.35,Metallic=.4))
        fit=dict(mode=mode,housing_seat=at(.07),shaft_seat=at(.38),housing_seat_normal=axis.tolist(),
                 shaft_seat_normal=(-axis).tolist(),main=main)
        if mode=='dual':
            fit.update(axis_point=origin.tolist(),axis_direction=(-axis).tolist(),tender_side='housing',
                       separator_housing_seat=at(.22),separator_shaft_seat=at(.24),
                       housing_datum=at(.06),separator_datum=at(.22),tender=main|dict(turns=3,winding='left'))
            folder=self.root/'separator';folder.mkdir()
            item=dict(Id='separator',File='part.stl')
            self.separator=np.array([[[.2,.1,.7],[.22,.1,.7],[.2,.1,.6]]])
            write_stl(folder/'part.stl',self.separator[:,:,[0,2,1]]*np.array([1,1,-1]))
            (folder/'geometry.json').write_text(json.dumps(dict(Meshes=[item])))
            value['Pieces'].append(dict(Kind='separator',BodyIds=['separator'],GeometryDirectory=str(folder)))
            self.component['CoiloverSpring']=dict(Mode='dual_rate',CrossoverCompressionM=.19)
        self.write_fit(fit)
        return fit,origin,axis

    def write_fit(self,fit):
        (self.root/'housing'/'spring-fit.json').write_text(json.dumps(fit))

    def export_combined_fit(self,fit):
        value=self.component['AppearanceCoilover']
        fit_directory=self.root/'fit';fit_directory.mkdir()
        (fit_directory/'spring-fit.json').write_text(json.dumps(fit))
        value['FitGeometryDirectory']=str(fit_directory)
        hardware=next(piece for piece in value['Pieces'] if piece['Kind']=='housing')
        value['Pieces']=[hardware|dict(Kind='body')]+[piece for piece in value['Pieces'] if piece['Kind'] in ('separator','spring')]

    def render(self):
        return cv.render(self.component,self.part,self.manifest,['shock_structure'],'test')

    def assert_contacts(self,mesh,contacts):
        start,end=map(np.asarray,(contacts['start'],contacts['end']))
        vector=end-start;span=np.linalg.norm(vector)
        axial=(mesh-start)@(vector/span)
        np.testing.assert_allclose([axial.min(),axial.max()],[0,span],atol=1e-10)

    def test_rigid_pieces_use_opposing_mounts_and_preserve_authored_vertices(self):
        for mount in ('top','bottom'):
            self.component['AppearanceCoilover']['HousingMount']=mount
            meshes,names,props,flex,source,contract=cv.render(self.component,self.part,self.manifest,['shock_structure'],'test')
            self.assertEqual(len(props),2);self.assertEqual(len(flex),1)
            self.assertEqual(props[0][2],contract[mount]);self.assertEqual(props[0][3],props[1][2])
            for (record,vertices),row in zip(meshes,props):
                restored=vertices+np.array(self.points[row[2]])
                np.testing.assert_allclose(restored,[[[.2,.1,.7],[.22,.1,.7],[.2,.1,.6]]],atol=1e-7)
            self.assertEqual(contract['housing_mount'],mount)

    def test_repeated_visual_packaging_preserves_physics_and_removes_old_props(self):
        before=r.load_baseline(self.project['LastBuildReceipt'])[3]
        for index in range(2):
            output=self.root/str(index);r.replace_appearance(self.project,['shock'],output)
            self.project['LastBuildReceipt']=str(output/'static_frame_build.json')
            _,manifest,assets,after=r.load_baseline(self.project['LastBuildReceipt']);self.assertEqual(before,after)
            part=json.loads(assets[self.key])['fixture_aaaaaaaa']
            self.assertEqual(len(part['props']),3);self.assertEqual(len(part['flexbodies']),2)
            self.assertNotIn('old',str(part['flexbodies']));self.assertEqual(len(manifest['component_meshes']['shock']),3)
            self.assertEqual(len([n for n in json.loads(assets['vehicles/fixture_aaaaaaaa/main.materials.json']) if n.startswith('cad_appearance_')]),3)

    def test_dual_fit_shifts_separator_and_seats_and_ignores_authored_spring(self):
        _,origin,axis=self.spring_fit('dual')
        meshes,names,props,flex,source,binding=self.render()
        results={item['Id']:mesh for item,mesh in meshes}
        self.assertEqual(len(props),3)
        self.assertEqual(len(flex),2)
        self.assertNotIn('test_spring_0',names)
        separator_row=next(row for row in props if row[1]=='test_separator_0')
        self.assertEqual(separator_row[2],binding['top'])
        np.testing.assert_allclose(results['test_separator_0']+origin,self.separator+.03*axis,atol=1e-7)
        result=binding['spring_fit']
        self.assertAlmostEqual(result['separator_shift_m'],.03)
        for kind,stations in [('main_spring',(.27,.38)),('tender_spring',(.07,.25))]:
            contacts=result['contacts'][kind]
            np.testing.assert_allclose([contacts['start'],contacts['end']],origin+np.array(stations)[:,None]*axis,atol=1e-10)
            self.assert_contacts(results[binding['meshes'][kind][0]],contacts)
        self.assertEqual(source['spring_fit']['tender']['winding'],'left')

    def test_visual_separator_spacing_is_independent_of_packaged_crossover(self):
        _,origin,axis=self.spring_fit('dual')
        self.component['AppearanceCoilover']['Procedure']['SeparatorDatumDistanceM']=.17
        *_,source,binding=self.render()
        result=binding['spring_fit']
        self.assertAlmostEqual(result['crossover_m'],.19)
        self.assertAlmostEqual(result['separator_shift_m'],.01)
        self.assertAlmostEqual(source['spring_fit']['separator_datum_distance_m'],.17)
        np.testing.assert_allclose(result['contacts']['main_spring']['start'],origin+.25*axis,atol=1e-9)
        self.component['CoiloverSpring']['CrossoverCompressionM']=.18
        with self.assertRaisesRegex(ValueError,'Regenerate physics'):
            self.render()

    def test_single_fit_uses_reviewed_axis_and_applies_render_alignment(self):
        fit,_,_=self.spring_fit('single')
        with self.assertRaisesRegex(ValueError,'Spring mode changed'):
            self.render()
        self.manifest.pop('wheels')
        rotation=np.array([[0.,-1,0],[1,0,0],[0,0,1]])
        translation=np.array([.12,-.03,.06])
        transform=np.eye(4);transform[:3,:3]=rotation;transform[:3,3]=translation
        self.component['AppearanceTransform']=transform.ravel().tolist()
        original={key:fit[key] for key in ('housing_seat','shaft_seat')}
        for key,p in original.items():
            fit[key]=(rotation.T@(np.asarray(p)-translation)).tolist()
        for key in ('housing_seat_normal','shaft_seat_normal'):
            fit[key]=(rotation.T@fit[key]).tolist()
        self.write_fit(fit)

        meshes,names,props,flex,_,binding=self.render()
        self.assertEqual(len(props),2)
        self.assertEqual(len(flex),1)
        self.assertNotIn('test_spring_0',names)
        contacts=binding['spring_fit']['contacts']['main_spring']
        np.testing.assert_allclose(contacts['start'],original['housing_seat'],atol=1e-10)
        np.testing.assert_allclose(contacts['end'],original['shaft_seat'],atol=1e-10)
        self.assert_contacts(meshes[-1][1],contacts)

        fit['shaft_seat_normal']=[1,0,0]
        self.write_fit(fit)
        with self.assertRaisesRegex(ValueError,'perpendicular'):
            self.render()

    def test_combined_dual_fit_uses_cad_hardware_and_infers_inverted_mount(self):
        fit,_,axis=self.spring_fit('dual')
        midpoint=(np.asarray(self.points['a'])+self.points['b'])/2
        for name in ('housing_seat','shaft_seat','separator_housing_seat','separator_shaft_seat','housing_datum','separator_datum','axis_point'):
            fit[name]=(2*midpoint-fit[name]).tolist()
        for name in ('housing_seat_normal','shaft_seat_normal','axis_direction'):
            fit[name]=(-np.asarray(fit[name])).tolist()
        self.export_combined_fit(fit)

        meshes,names,props,flex,_,binding=self.render()
        self.assertEqual(binding['housing_mount'],'bottom')
        self.assertEqual([row[1:3] for row in props],[['test_separator_0','b']])
        self.assertEqual({row[0] for row in flex},{'test_body_0','test_main_spring_0','test_tender_spring_0'})
        self.assertNotIn('test_spring_0',names)
        results={item['Id']:(item,mesh) for item,mesh in meshes}
        hardware,vertices=results['test_body_0']
        self.assertEqual(hardware['AppearanceGroups'][0]['Appearance']['BaseColor'],[0,.3,.6,1])
        np.testing.assert_allclose(vertices,[[[.2,.1,.7],[.22,.1,.7],[.2,.1,.6]]],atol=1e-7)
        np.testing.assert_allclose(results['test_separator_0'][1]+self.points['b'],self.separator-.03*axis,atol=1e-7)
        for name,contacts in binding['spring_fit']['contacts'].items():
            self.assert_contacts(results[binding['meshes'][name][0]][1],contacts)

    def test_combined_single_fit_needs_no_rigid_roll_node(self):
        fit,_,_=self.spring_fit('single')
        self.export_combined_fit(fit)
        self.manifest.pop('wheels')
        self.part['nodes']=self.part['nodes'][:3]
        meshes,_,props,flex,_,binding=self.render()
        self.assertEqual(props,[])
        self.assertNotIn('roll',binding)
        self.assertEqual({row[0] for row in flex},{'test_body_0','test_main_spring_0'})
        self.assert_contacts(meshes[-1][1],binding['spring_fit']['contacts']['main_spring'])

    def test_appearance_replacement_requires_current_crossover_and_keeps_physics(self):
        self.spring_fit('dual')
        baseline=r.load_baseline(self.project['LastBuildReceipt'])[3]
        self.component['CoiloverSpring']['CrossoverCompressionM']=.20
        output=self.root/'styled'
        with self.assertRaisesRegex(ValueError,'Regenerate physics'):
            r.replace_appearance(self.project,['shock'],output)
        self.assertFalse(output.exists())
        self.component['CoiloverSpring']['CrossoverCompressionM']=.19

        r.replace_appearance(self.project,['shock'],output)
        _,manifest,assets,after=r.load_baseline(output/'static_frame_build.json')
        self.assertEqual(baseline,after)
        self.assertEqual(manifest['coilover_render']['shock']['spring_fit']['mode'],'dual')
        self.assertIn('spring_fit',manifest['coilover_inputs']['shock'])
        part=json.loads(assets[self.key])['fixture_aaaaaaaa']
        self.assertEqual(len(part['props']),4)
        self.assertEqual(len(part['flexbodies']),3)
        self.assertNotIn('old',str(part['flexbodies']))

    def test_fit_inputs_hash_texture_bytes_without_recording_source_path(self):
        fit,_,_=self.spring_fit('single')
        texture=self.root/'donor.png';texture.write_bytes(b'original fixture bytes')
        fit['main']['appearance']['TextureFile']=str(texture)
        self.write_fit(fit)
        _,source,_=cv.inputs(self.component)
        texture.write_bytes(b'edited fixture bytes')
        _,updated,_=cv.inputs(self.component)
        self.assertNotEqual(source,updated)
        self.assertNotIn(str(texture),str(source))
        self.assertIn('texture_sha256',source['spring_fit']['main']['appearance'])

    def test_rejects_overlapping_turns_and_ignores_disabled_procedure(self):
        fit,_,_=self.spring_fit('dual')
        fit['main']['turns']=90
        self.write_fit(fit)
        with self.assertRaisesRegex(ValueError,'turns overlap'):
            self.render()
        self.component['AppearanceCoilover']['Procedure']['Enabled']=False
        _,names,_,_,_,binding=self.render()
        self.assertIn('test_spring_0',names)
        self.assertNotIn('test_separator_0',names)
        self.assertNotIn('spring_fit',binding)

    def test_partial_or_duplicate_assignment_is_rejected(self):
        pieces=self.component['AppearanceCoilover']['Pieces'];original=copy.deepcopy(pieces)
        pieces.pop()
        with self.assertRaisesRegex(ValueError,'all three'):cv.inputs(self.component)
        self.component['AppearanceCoilover']['Pieces']=original
        original[1]['GeometryDirectory']=original[0]['GeometryDirectory']
        with self.assertRaisesRegex(ValueError,'more than one'):cv.inputs(self.component)

    def test_incomplete_legacy_assignment_packs_existing_cad_spring(self):
        appearance=self.component['AppearanceCoilover']
        appearance['Pieces']=[piece for piece in appearance['Pieces'] if piece['Kind']=='housing']
        self.component['GeometryDirectory']=str(self.root/'spring')
        self.assertFalse(cv.active(self.component))
        baseline=r.load_baseline(self.project['LastBuildReceipt'])[3]
        output=self.root/'native'
        r.replace_appearance(self.project,['shock'],output)
        _,manifest,assets,after=r.load_baseline(output/'static_frame_build.json')
        self.assertEqual(baseline,after)
        self.assertNotIn('shock',manifest.get('coilover_render',{}))
        part=json.loads(assets[self.key])['fixture_aaaaaaaa']
        self.assertNotIn('props',part)
        self.assertEqual(len(part['flexbodies']),2)
        spring=assets['vehicles/fixture_aaaaaaaa/appearance_shock.dae']
        self.assertIn(b'0.6666666666666666 0.3 0.6 1',spring)

    def test_old_projects_keep_combined_mesh_and_visual_fields_do_not_invalidate_physics(self):
        import components
        baseline=copy.deepcopy(self.project);baseline['Components'][0].pop('AppearanceCoilover')
        self.assertFalse(cv.active(baseline['Components'][0]));self.assertEqual(components.fingerprint(self.project),components.fingerprint(baseline))

    def test_missing_or_ambiguous_hardpoints_fail_without_changing_baseline(self):
        original=copy.deepcopy(self.part);bad=copy.deepcopy(self.manifest);bad['mass_allocations']['shock']={}
        with self.assertRaisesRegex(ValueError,'uniquely resolve'):cv.contract(self.component,self.part,bad,['shock_structure'])
        self.assertEqual(self.part,original)

    def test_generic_replacement_removes_old_coilover_props(self):
        cv.replace_rows(self.part,[],[['constant','housing','a','b','roll']],[])
        cv.replace_rows(self.part,['housing','old'],[],[['replacement',['shock_structure'],[]]])
        self.assertEqual(self.part['props'],[cv.PROP_HEADER]);self.assertEqual(len(self.part['flexbodies']),2)


if __name__=='__main__':unittest.main()
