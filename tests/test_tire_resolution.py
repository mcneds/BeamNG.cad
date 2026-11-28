import copy,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'beamng.cad/FramePipeline'),str(ROOT/'dependencies/cad-calibration/Test Harness')]
from tire_resolution import refine,DEFAULT_RAYS

class TireResolutionTests(unittest.TestCase):
    def options(self):return dict(numRays=16,nodeWeight=.1,hubNodeWeight=.08,radius=.28,hubRadius=.127,tireWidth=.18,hubWidth=.15,pressurePSI=12,wheelSideBeamSpring=10200,collision=True)

    def test_refinement_preserves_mass_inertia_and_all_authored_coefficients(self):
        o=self.options();saved=copy.deepcopy(o)
        for rays in (12,16,24,32):
            result,audit=refine(o,rays)
            self.assertAlmostEqual(2*rays*(result['nodeWeight']+result['hubNodeWeight']),32*(.1+.08))
            self.assertAlmostEqual(2*rays*(result['nodeWeight']*.28**2+result['hubNodeWeight']*.127**2),audit['spin_inertia_kg_m2'])
            self.assertEqual({k:v for k,v in result.items() if k not in ('numRays','nodeWeight','hubNodeWeight')},{k:v for k,v in o.items() if k not in ('numRays','nodeWeight','hubNodeWeight')})
            self.assertEqual(refine(result,rays)[0],result)
        self.assertEqual(o,saved)
        self.assertLess(refine(o,DEFAULT_RAYS)[1]['polygon_sagitta_m'],.0025)

    def test_invalid_resolution_and_mass_fail(self):
        for rays in (True,11,33,24.,float('nan')):
            with self.assertRaises(ValueError):refine(self.options(),rays)
        for value in (0,-1,float('nan')):
            with self.assertRaises(ValueError):refine(dict(self.options(),nodeWeight=value),24)

if __name__=='__main__':unittest.main()
