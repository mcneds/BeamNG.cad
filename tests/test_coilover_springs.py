import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
from coilover_springs import rates,crossover_beam
from components import coilover_mass_materials


class CoiloverSpringTests(unittest.TestCase):
    def test_project_materials_follow_body_ids_and_native_measures(self):
        records=[dict(Id='hardware',Body='Hardware',BodyKind='solid',MassKg=99.,NativeUnitDensityProperties=[0,0,0,.002]+[0]*8),
                 dict(Id='spring',Body='Spring',BodyKind='surface',NativeUnitDensityProperties=[0,0,0,.1]+[0]*8)]
        source=dict(Meshes=records)
        settings=dict(MvpRole='fl_spring_damper',CoiloverMassMaterials=[dict(BodyId='spring',Material='steel'),dict(BodyId='hardware',Material='aluminum_6061')])
        result=coilover_mass_materials(settings,source)
        self.assertAlmostEqual(result['Meshes'][0]['MassKg'],5.4)
        self.assertEqual(result['Meshes'][1]['DensityKgM3'],7850.)
        self.assertIsNone(result['Meshes'][1]['MassKg'])
        self.assertEqual(coilover_mass_materials(settings,result),result)
        self.assertEqual(records[0]['MassKg'],99.)
        self.assertIs(coilover_mass_materials(settings|dict(MassPolicy='custom'),source),source)
        self.assertIs(coilover_mass_materials({},source),source)
        with self.assertRaisesRegex(ValueError,'body assignment'):
            coilover_mass_materials(settings,dict(Meshes=records[:1]))
        with self.assertRaisesRegex(ValueError,'native CAD area or volume'):
            coilover_mass_materials(settings,dict(Meshes=[records[0]|dict(NativeUnitDensityProperties=None),records[1]]))

    def settings(self):return dict(Mode='dual_rate',MainRateNPerM=30000,TenderRateNPerM=15000,CrossoverCompressionM=.01)
    def test_series_rate_and_crossover_are_independent_of_preload(self):
        law=rates(self.settings(),.45,.08);beam=crossover_beam(law)
        self.assertAlmostEqual(law['initial_rate_n_m'],10000);self.assertEqual(law['final_rate_n_m'],30000)
        self.assertEqual(beam['beamType'],'|SUPPORT');self.assertEqual(beam['beamSpring'],20000)
        self.assertAlmostEqual(beam['beamPrecompression']*.45,.44)
        self.assertEqual(beam['beamDamp'],0)
    def test_disabled_legacy_and_invalid_settings(self):
        self.assertIsNone(rates(None,.45,.08));self.assertIsNone(rates(dict(Mode='auto'),.45,.08))
        for key,value in [('Mode','unknown'),('MainRateNPerM',float('nan')),('TenderRateNPerM',0),
                          ('CrossoverCompressionM',0),('CrossoverCompressionM',.45),('CrossoverCompressionM',.46)]:
            settings=self.settings();settings[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):rates(settings,.45,.08)

    def test_crossover_after_soft_bump_stop_preserves_the_authored_threshold(self):
        settings=self.settings()|dict(TenderRateNPerM=10000,CrossoverCompressionM=.089)
        law=rates(settings,.45,np.float64(.042))
        self.assertAlmostEqual(law['initial_rate_n_m'],7500)
        self.assertEqual(law['crossover_compression_m'],.089)
        self.assertEqual(law['nominal_bump_stop_compression_m'],.042)
        self.assertIs(law['crossover_after_nominal_bump_stop'],True)
        self.assertAlmostEqual(.45*crossover_beam(law)['beamPrecompression'],.45-.089)
        self.assertFalse(rates(settings,.45,.089)['crossover_after_nominal_bump_stop'])
    def test_actual_generator_uses_one_extra_passive_beam_without_added_nodes_or_mass(self):
        import components as c
        from test_vehicle_template_graph import fixture
        from vehicle_templates import generate
        project,frame,spec,cad=fixture('primary')
        with patch.object(c,'read_geometry',side_effect=cad):
            baseline=generate(project,frame,spec)
            changed=copy.deepcopy(project);comp=next(v for v in changed['Components'] if v['MvpRole']=='fl_spring_damper')
            comp['CoiloverSpring']=self.settings()|dict(CrossoverCompressionM=.089)
            dual=generate(changed,frame,spec)
        self.assertEqual(baseline[0].nodes,dual[0].nodes)
        self.assertEqual(len(dual[1]['beams']),len(baseline[1]['beams'])+1)
        self.assertAlmostEqual(dual[2]['FL']['spring_n_m'],10000)
        wheel=dual[2]['FL'];law=wheel['coilover_spring']
        self.assertEqual(law['final_rate_n_m'],30000)
        self.assertEqual(law['crossover_compression_m'],.089)
        self.assertTrue(law['crossover_after_nominal_bump_stop'])
        self.assertAlmostEqual(law['nominal_bump_stop_compression_m'],.08*baseline[3]['FL']['motion_ratio'])
        for corner in ('FR','RL','RR'):self.assertEqual(baseline[2][corner],dual[2][corner])
    def test_physical_setting_invalidates_project_fingerprint(self):
        import components
        project=dict(Components=[dict(Id='s')]);before=components.fingerprint(project)
        project['Components'][0]['CoiloverSpring']=self.settings()
        self.assertNotEqual(components.fingerprint(project),before)


if __name__=='__main__':unittest.main()
