"""Replay producer-sensitive choices from the unchanged public Roadster package."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import zipfile

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'beamng.cad/FramePipeline'))
import components
from fixed_structure import attach
from rigid_bracing import point_constraint
from vehicle_templates import reaction_nodes


class RecordedNumericalSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture=ROOT/'tests/fixtures/benchmarks/analytic-roadster-v1/generated-baseline.zip'
        with zipfile.ZipFile(fixture) as archive:
            cls.part=json.loads(archive.read('vehicles/analytic_roadster_v1/analytic_roadster_v1.jbeam'))['analytic_roadster_v1']
        cls.rows=[row for row in cls.part['nodes'][1:] if isinstance(row,list)]

    def test_recorded_engine_reaction_tie(self):
        expected=self.part['mainEngine']['torqueReactionNodes:']
        for reverse in (False,True):
            rows=list(reversed(self.rows)) if reverse else self.rows
            for error in (-1e-13,1e-13):
                nodes={row[0]:dict(position=row[1:4],options=copy.deepcopy(row[-1])) for row in rows}
                # Restore equal mirrored source masses before the reaction-node
                # support floor, then perturb only its arithmetic tie.
                mass=nodes['engine_n6']['options']['nodeWeight']
                nodes['engine_n2']['options']['nodeWeight']=mass
                nodes['engine_n6']['options']['nodeWeight']=mass*(1.+error)
                graph=SimpleNamespace(nodes=nodes,drive_axes={'engine':[1.,0,0]},
                    groups={owner:[name for name in nodes if name.startswith(owner+'_')] for owner in ('engine','cvt')},
                    point=lambda name:np.array(nodes[name]['position']))
                with self.subTest(reverse=reverse,error=error):
                    self.assertEqual(reaction_nodes(graph,'engine','cvt'),expected)

    def test_recorded_fixed_attachment_cutoffs(self):
        parents=[row[0] for row in self.rows if 'frame_structure' in row[-1]['group']]
        for child in ('front_diff_n13','front_diff_n14'):
            expected=[row[1] for row in self.part['beams'][1:]
                      if isinstance(row,list) and row[0]==child and row[1] in parents]
            self.assertEqual(len(expected),4)
            for reverse in (False,True):
                for error in (-1e-14,1e-14):
                    rows=copy.deepcopy(list(reversed(self.rows)) if reverse else self.rows)
                    next(row for row in rows if row[0]==child)[2]+=error
                    part=dict(nodes=[self.part['nodes'][0],*rows],beams=[self.part['beams'][0]])
                    selected,_=attach(part,[child],parents[::-1] if reverse else parents)
                    with self.subTest(child=child,reverse=reverse,error=error):
                        self.assertEqual([row[1] for row in selected],expected)

    def test_recorded_spherical_axis_tie(self):
        expected=next(row[:4] for row in self.part['torsionbars'][1:]
                      if isinstance(row,list) and row[3]=='fr_halfshaft_outer')
        for reverse in (False,True):
            rows=list(reversed(self.rows)) if reverse else self.rows
            nodes={row[0]:row for row in rows}
            for error in (-1e-14,1e-14):
                xyz=np.array([nodes[name][1:4] for name in expected])
                xyz[expected.index('fr_upright_mass_4'),2]+=error
                mass=np.array([nodes[name][-1]['nodeWeight'] for name in expected])
                ids,_,_=point_constraint(xyz,mass)
                with self.subTest(reverse=reverse,error=error):
                    self.assertEqual([expected[i] for i in ids],expected)


if __name__=='__main__':unittest.main()
