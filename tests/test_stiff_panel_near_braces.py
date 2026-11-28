import itertools
import unittest

import numpy as np

from test_components import module
from stiff_panel_braces import braced_edges
from frame_harness.build import node_table
from rigid_bracing import budget_connections


class PanelTrussTests(unittest.TestCase):
    def setUp(self):
        cube = np.array(list(itertools.product((-.12, .12), repeat=3)), dtype=float)
        self.p = np.vstack((cube, cube[0] + [.000012, .000011, .000017]))
        self.faces = np.array([[0,1,3], [0,3,2], [4,5,7], [4,7,6],
                               [8,1,5], [8,5,4], [2,3,7], [2,7,6]])
        self.edges = np.array(list(itertools.combinations(range(len(self.p)), 2)))
        self.mass = np.array([.012, .023, .017, .019, .012, .021, .014, .018, .013])
        self.mounts = [1, 3, 6]

    def test_native_rest_lengths_balance_without_a_short_synthetic_link(self):
        geometry, weights = self.p.copy(), self.mass.copy()
        edges,k,c,ratio,report = braced_edges(self.p,self.faces,self.mass,self.mounts,self.edges,.001)
        self.assertEqual(set(map(tuple,self.edges))-set(map(tuple,edges)), {(0,8)})
        self.assertEqual(report['rank'],3*len(self.p)-6)
        self.assertEqual(report['torsionbars'],0)
        self.assertLessEqual(report['final_step_eigenvalue'],report['step_limit']+1e-9)
        self.assertEqual(report['synthetic_braces_excluded'][0]['nodes'],[0,8])
        self.assertTrue(np.all(k>0) and np.all(c>=0) and np.all(ratio>0))
        a,b=edges.T
        native_rest_forces=(k*(1-ratio))[:,None]*(self.p[b]-self.p[a])
        balance=np.zeros_like(self.p)
        np.add.at(balance,a,native_rest_forces)
        np.add.at(balance,b,-native_rest_forces)
        np.testing.assert_allclose(balance,0.,atol=1e-8)
        np.testing.assert_array_equal(self.p,geometry)
        np.testing.assert_array_equal(self.mass,weights)

        nodes=[['id','posX','posY','posZ']]+[[str(i),*p,{'nodeWeight':w}] for i,(p,w) in enumerate(zip(self.p,self.mass))]
        beams=[['id1:','id2:']]+[[str(a),str(b),dict(beamSpring=s,beamDamp=d,beamPrecompression=r)]
                                for (a,b),s,d,r in zip(edges,k,c,ratio)]
        part=dict(nodes=nodes,beams=beams)
        assembled=budget_connections(part,node_table(part),[],limit=3.2)
        self.assertAlmostEqual(assembled['final_step_eigenvalue'],report['final_step_eigenvalue'],places=6)
        self.assertEqual(assembled['sealed_normal_preload_beams'],sum(ratio!=1.))
        self.assertLess(assembled['sealed_normal_preload_max_node_resultant_n'],1e-8)

    def test_keeps_short_collision_and_bolt_edges_at_their_cad_positions(self):
        for faces,mounts,tolerance in ((self.faces,self.mounts,0.),
                                      (np.vstack((self.faces,[0,8,5])),self.mounts,.001),
                                      (self.faces,[0,*self.mounts],.001)):
            with self.subTest(mounts=mounts,tolerance=tolerance):
                edges,_,_,_,report=braced_edges(self.p,faces,self.mass,mounts,self.edges,tolerance)
                np.testing.assert_array_equal(edges,self.edges)
                self.assertFalse(report['synthetic_braces_excluded'])

    def test_coplanar_sheet_has_transverse_stiffness_and_finite_large_fold_forces(self):
        p=np.array([[0.,0,0],[.3,0,0],[.25,.23,0],[0,.2,0],[.12,.1,0]])
        faces=np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4]])
        e=np.array(list(itertools.combinations(range(len(p)),2)))
        edges,k,_,ratio,review=braced_edges(p,faces,np.ones(len(p))*.005,[0,1,3],e,.001)
        a,b=edges.T
        rest=ratio*np.linalg.norm(p[a]-p[b],axis=1)
        def energy(x):
            lengths=np.linalg.norm(x[a]-x[b],axis=1)
            return .5*np.sum(k*(lengths-rest)**2)

        def forces(x):
            rel=x[b]-x[a]
            length=np.linalg.norm(rel,axis=1)
            result=np.zeros_like(x)
            axial=(k*(length-rest)/length)[:,None]*rel
            np.add.at(result,a,axial)
            np.add.at(result,b,-axial)
            return result

        for sign in [-1,1]:
            lifted=p.copy()
            lifted[4,2]+=sign*1e-4
            self.assertLess(sign*forces(lifted)[4,2],0)
        # A tip crossing the former hinge axis has no inverse arm or angle term.
        for offset in [-1e-8,0,1e-8]:
            folded=p.copy()
            folded[4]=[.12,offset,0.]
            result=forces(folded)
            self.assertTrue(np.isfinite(result).all())
            self.assertLess(np.abs(result).max(),1e5)
            self.assertGreaterEqual(energy(folded),energy(p))
        self.assertEqual(review['rank'],3*len(p)-6)


if __name__ == '__main__':
    unittest.main()
