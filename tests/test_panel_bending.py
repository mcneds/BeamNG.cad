import sys,unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'beamng.cad/FramePipeline'))
import components
from panel_bending import hinges,screen
from rigid_bracing import gradient


class PlateHingeTests(unittest.TestCase):
    def test_two_triangles_have_the_expected_plate_rigidity_and_no_rigid_restraint(self):
        xyz=np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0]],float);faces=[[0,1,2],[1,3,2]]
        result=hinges(xyz,faces,np.ones(4),100.)
        self.assertEqual(len(result),1);ids,options=result[0]
        self.assertAlmostEqual(options['spring'],300.)
        g=gradient(xyz[ids]);np.testing.assert_allclose(g.sum(axis=0),0,atol=1e-7)
        np.testing.assert_allclose(np.cross(xyz[ids],g).sum(axis=0),0,atol=1e-7)
        double=hinges(xyz,faces,np.ones(4),800.)
        self.assertAlmostEqual(double[0][1]['spring']/options['spring'],8.)
    def test_high_plate_stiffness_is_explicitly_projected_before_native_loading(self):
        xyz=np.array([[0,0,0],[.1,0,0],[0,.1,0],[.1,.1,0]],float)
        masses=np.ones(4)*.01;result=hinges(xyz,[[0,1,2],[1,3,2]],masses,1e5)
        _,_,report=screen(xyz,masses,[[0,1],[1,2],[2,3]],np.ones(3)*1e5,np.ones(3),result)
        self.assertLess(report['retention'],1);self.assertLessEqual(report['final_step_eigenvalue'],2.5)

    def test_sliver_hinge_does_not_collapse_panel_axial_stiffness(self):
        xyz=np.array([[0,0,0],[.3,0,0],[.001,.001,0],[.29,-.001,0]],float)
        masses=np.ones(4)*.004
        edges=[[0,1],[1,2],[0,2],[0,3],[1,3]]
        spring=np.full(len(edges),300.)
        damping=np.full(len(edges),.2)
        result=hinges(xyz,[[0,1,2],[1,0,3]],masses,25.)
        unbounded=result[0][1]['spring']
        axial,axial_damping,report=screen(xyz,masses,edges,spring,damping,result)
        np.testing.assert_array_equal(axial,spring)
        np.testing.assert_array_equal(axial_damping,damping)
        self.assertLess(result[0][1]['spring'],unbounded*.001)
        self.assertGreater(result[0][1]['spring'],0.)
        self.assertEqual(report['isolated_hinge_caps'],1)
        self.assertLessEqual(report['final_step_eigenvalue'],2.5)


    def test_already_screened_panel_retains_its_damping_and_hinge(self):
        xyz=np.array([[0,0,0],[.1,0,0],[0,.1,0],[.1,.1,0]],float)
        masses=np.ones(4)*.02
        edges=[[0,1],[2,3]]
        spring=np.full(len(edges),200.)
        damping=np.full(len(edges),18.)
        torsions=[([2,0,1,3],dict(spring=1e-6,damp=1e-6))]
        original=torsions[0][1].copy()
        actual_spring,actual_damping,report=screen(xyz,masses,edges,spring,damping,torsions)
        self.assertGreater(report['requested_step_eigenvalue'],1.25)
        self.assertLessEqual(report['requested_step_eigenvalue'],2.5)
        np.testing.assert_array_equal(actual_spring,spring)
        np.testing.assert_array_equal(actual_damping,damping)
        self.assertEqual(torsions[0][1],original)

    def test_panel_with_no_bending_can_use_the_whole_axial_budget(self):
        xyz=np.array([[0,0,0],[.1,0,0]],float)
        spring=np.array([200.])
        damping=np.array([60.])
        actual_spring,actual_damping,report=screen(xyz,np.ones(2)*.02,[[0,1]],spring,damping,[])
        np.testing.assert_array_equal(actual_spring,spring)
        self.assertLess(actual_damping[0],damping[0])
        self.assertAlmostEqual(report['final_step_eigenvalue'],2.5,places=10)


if __name__=='__main__':unittest.main()
