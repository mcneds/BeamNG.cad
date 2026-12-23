import copy
import itertools
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np

from test_surface_components import sheet_geometry
from test_components import module
from frame_harness.build import beam_table, node_table
from frame_harness.projection import axial_columns
from frame_harness.torsion import columns as angular_columns, table as angular_table


def measured_frequency(parts):
    nodes={name:node for part in parts.values() for name,node in node_table(part).items()}
    index={name:i for i,name in enumerate(nodes)}
    xyz=np.array([node['position'] for node in nodes.values()])
    m=np.repeat(np.sqrt([node['options']['nodeWeight'] for node in nodes.values()]),3)
    matrix=np.zeros((len(m),len(m)))
    for part in parts.values():
        for (first,last),o in module.expand(part['beams']):
            a,b=index[first],index[last];ratio=o.get('beamPrecompression',1.)
            u=axial_columns(xyz,[[a,b]])[0][:,0]/m
            matrix+=o['beamSpring']*ratio*np.outer(u,u)
            for d in range(3):
                delta=np.zeros(len(m));delta[3*a+d]=1/m[3*a+d];delta[3*b+d]=-1/m[3*b+d]
                matrix+=o['beamSpring']*(1-ratio)*np.outer(delta,delta)
        for bar in angular_table(part):
            u=angular_columns(xyz,[[index[n] for n in bar['nodes']]])[:,0]/m
            matrix+=bar['options']['spring']*np.outer(u,u)
    return math.sqrt(np.linalg.eigvalsh(matrix)[-1])/(2*math.pi)


def frame():
    xyz=[[-.3,-.3,-.2],[.3,-.3,-.2],[-.3,.3,-.2],[.3,.3,-.12]]
    ids=['f'+str(i) for i in range(4)]
    return dict(nodes=[['id','posX','posY','posZ']]+[[n,*p,dict(nodeWeight=1.)] for n,p in zip(ids,xyz)],
                beams=[['id1:','id2:']]+[[a,b,dict(beamSpring=150000.,beamDamp=3.)] for a,b in itertools.combinations(ids,2)],
                torsionbars=[['id1:','id2:','id3:','id4:'],{'spring':500.,'damp':4.},[*ids]])


class MountedPanelTests(unittest.TestCase):
    def assembly(self, root):
        sheet_geometry(root/'cad',extent=(.4,.3))
        component=dict(Id='skin',Name='Skin',GeometryDirectory=str(root/'cad'),Template='panel',
                       Method='stiff_panel',Thickness=.002,SurfaceMassMode='thickness')
        positions=[[.15,.1,0],[-.15,.1,0],[0,-.1,0]]
        mounts={owner:[dict(Id=owner+str(i),Name='bolt',Status='resolved',ComponentId=owner,Position=p) for i,p in enumerate(positions)]
                for owner in ('frame','skin')}
        joins=[dict(Id='m'+str(i),Name='bolt',AnchorA=a['Id'],AnchorB=b['Id'],Template='breakable_fastener',
                    Spring=1000.,Damping=.3,Strength=10000.) for i,(a,b) in enumerate(zip(mounts['frame'],mounts['skin']))]
        panel,_=module.generate_component(component,mounts['skin'],root/'panel')
        return dict(frame=frame(),skin=panel),mounts['frame']+mounts['skin'],joins

    def test_true_planar_part_assembles_with_calibrated_frame_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            parts,anchors,connections=self.assembly(Path(tmp))
            # A sealed panel's angular restraints and prestressed axial block
            # must receive the same diagnostic projection.
            parts['skin']['torsionbars'].append(['skin_n5','skin_n4','skin_n3','skin_n6',
                                                 dict(spring=150.,damp=.006)])
            saved=copy.deepcopy(parts)
            with self.assertRaisesRegex(ValueError,'350 Hz'):
                module.attach(parts,anchors,connections,stiff_panel_owners={'skin'})
            self.assertEqual(parts,saved)
            groups,report=module.attach(parts,anchors,connections,True,{'skin'})
        self.assertEqual(parts['frame'],saved['frame'])
        audit=report['stiff_panel_truss_projection']['skin']
        scale=audit['scale']
        self.assertLess(scale,1.)
        angular=parts['skin']['torsionbars'][-1][-1]
        self.assertAlmostEqual(angular['spring'],150.*scale)
        self.assertAlmostEqual(angular['damp'],.006*scale)
        for before,after in zip(saved['skin']['beams'][1:],parts['skin']['beams'][1:-9]):
            self.assertEqual(before[:2],after[:2])
            for key in ('beamSpring','beamDamp'):
                self.assertAlmostEqual(after[2][key],scale*before[2][key])
            for key in ('beamPrecompression','beamDeform','beamStrength'):
                self.assertEqual(after[2][key],before[2][key])
        for _,_,o in parts['skin']['beams'][-9:]:
            self.assertEqual((o['beamSpring'],o['beamDamp'],o['beamStrength']),(1000.,.3,10000.))
        self.assertEqual(len(groups),3)
        self.assertEqual(report['expected_rank'],report['rank'])
        self.assertGreater(report['requested_maximum_frequency_hz'],350.01)
        self.assertAlmostEqual(report['maximum_frequency_hz'],measured_frequency(parts),places=6)
        self.assertLessEqual(report['maximum_frequency_hz'],350.01)
        self.assertFalse(report['stiff_panel_angular_projection'])

    def test_overspecified_fixed_stiffness_rejected_without_editing_source_or_mounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            parts,anchors,connections=self.assembly(Path(tmp));saved=copy.deepcopy(parts)
            connections[0]['Spring']=1.e9
            with self.assertRaisesRegex(ValueError,'before stiff-panel bracing'):
                module.attach(parts,anchors,connections,True,{'skin'})
            self.assertEqual(parts,saved)

    def test_existing_millihertz_tolerance_preserves_the_calibrated_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            parts,anchors,connections=self.assembly(Path(tmp))
            frame_part=parts['frame']
            factor=(350.004/measured_frequency({'frame':frame_part}))**2
            for row in frame_part['beams'][1:]:row[-1]['beamSpring']*=factor
            frame_part['torsionbars'][1]['spring']*=factor
            for mount in connections:mount['Spring']=.1
            original=copy.deepcopy(frame_part)
            _,report=module.attach(parts,anchors,connections,True,{'skin'})
            self.assertEqual(frame_part,original)
            fixed=report['stiff_panel_truss_projection']['skin']['fixed_terms_frequency_hz']
            self.assertGreater(fixed,350.)
            self.assertLessEqual(report['maximum_frequency_hz'],350.01)

    def test_small_legacy_projection_counts_frame_angular_terms(self):
        part=frame();factor=(351/measured_frequency({'frame':part}))**2
        for r in part['beams'][1:]:r[-1]['beamSpring']*=factor
        part['torsionbars'][1]['spring']*=factor
        saved=copy.deepcopy(part);parts={'frame':copy.deepcopy(part)}
        _,report=module.attach(parts,[],[],True)
        self.assertAlmostEqual(report['assembly_spring_scale'],(350/351)**2,places=9)
        self.assertAlmostEqual(measured_frequency(parts),350.,places=6)
        self.assertAlmostEqual(angular_table(parts['frame'])[0]['options']['spring'],saved['torsionbars'][1]['spring']*(350/351)**2)
        self.assertEqual(part,saved)


if __name__=='__main__':
    unittest.main()
