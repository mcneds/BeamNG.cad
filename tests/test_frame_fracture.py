import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'beamng.cad' / 'FramePipeline'))
from frame_fracture import apply


class FrameFractureTests(unittest.TestCase):
    def setUp(self):
        self.nodes = ['car__' + n for n in 'abcde']
        a,b,c,d,e = self.nodes
        self.part = dict(beams=[['id1:', 'id2:'], {'beamSpring': 1800},
                                [a,b,{'cadFrameTear': True}], [b,c], [d,e]],
                         torsionbars=[['id1:', 'id2:', 'id3:', 'id4:'], [a,b,c,d]])
        self.path = dict(id='span', body_id='tube', trigger=['b','a'], followers=[['b','c']],
                         torsionbars=[list('dcba')])

    def compile(self):
        return apply(self.part, 'car', self.nodes, {'tube'}, [self.path])

    def test_emit_native_dependency_without_changing_intact_stiffness(self):
        report = self.compile()
        self.assertEqual(report[0]['torsionbars'], 1)
        trigger, follower, neighbor = self.part['beams'][2:]
        self.assertEqual((trigger[2]['breakGroupType'], follower[2]['breakGroupType']), (0,1))
        self.assertEqual(trigger[2]['breakGroup'], follower[2]['breakGroup'])
        self.assertEqual(len(neighbor), 2)
        self.assertEqual(self.part['beams'][1], {'beamSpring': 1800})

    def test_reject_collateral_release_before_any_edits(self):
        for mode in ('missing', 'outside', 'cascade', 'collision', 'overlap', 'duplicate'):
            with self.subTest(mode=mode):
                self.setUp()
                if mode == 'missing': self.path['torsionbars'] = []
                if mode == 'outside': self.nodes.remove('car__d')
                if mode == 'cascade': self.part['torsionbars'][1].append({'breakGroup':'bolt'})
                if mode == 'collision': self.part['beams'][-1].append({'breakGroup':'car__frame_cut_span'})
                if mode == 'overlap': self.part['beams'][3].append({'breakGroup':'other'})
                if mode == 'duplicate': self.part['beams'].append(self.part['beams'][3][:])
                original = copy.deepcopy(self.part)
                with self.assertRaises(ValueError):
                    self.compile()
                self.assertEqual(self.part, original)
