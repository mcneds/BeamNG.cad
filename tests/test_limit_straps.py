import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if '--native' not in sys.argv:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'beamng.cad/FramePipeline'))
from limit_straps import compile_rows


def pins():
    nodes = {'pinA': {'position': [0, 0, 0]}, 'pinB': {'position': [.4, 0, 0]}}
    owners = {'pinA': 'ownerA', 'pinB': 'ownerB'}
    return nodes, owners


def analytic(row):
    a, b, options = row
    assert (a, b) == ('pinA', 'pinB')
    assert options['beamType'] == '|BOUNDED'
    assert options['beamLimitSpring'] == 20000 and options['beamPrecompression'] == 1
    assert options['beamShortBound'] == 1
    assert all(options[key] == 0 for key in ('beamSpring', 'beamDamp', 'boundZone', 'beamLimitDamp', 'beamLimitDampRebound'))
    # The limit gates force, but the spring acts from the rest length.
    assert options['beamPrecompressionTime'] == 0
    rest = .4 + options['precompressionRange']
    engagement = rest + options['longBoundRange']
    assert abs(engagement - .45) < 1e-8
    for span, expected in ((.30, 0), (.42, 0), (.45, 0), (.4501, 2), (.46, 200)):
        force = options['beamLimitSpring'] * (span - rest) if span > engagement else 0
        assert abs(force - expected) < 1e-8


def example():
    nodes, owners = pins()
    anchors = [dict(Id=n, ComponentId=o, CoordinateSpace='component', ComponentReference=o,
                    References=[n], BodyReferences=[None], Status='resolved', Position=nodes[n]['position']) for n, o in owners.items()]
    strap = dict(Id='strap', AnchorA='pinA', AnchorB='pinB', OwnerA='ownerA', OwnerB='ownerB',
                 TautLengthM=.45, StiffnessNPerM=20000)
    return dict(Components=[dict(Id=o, Selections=[dict(Reference=o)]) for o in owners.values()], Anchors=anchors, LimitStraps=[strap])


class LimitStrapTests(unittest.TestCase):
    def test_force_law_and_extension_damping(self):
        project = example()
        analytic(compile_rows(project, *pins())[0])
        project['LimitStraps'][0].update(ExtensionDampingNsPerM=123, TautLengthM=.4)
        options = compile_rows(project, *pins())[0][2]
        self.assertEqual(options['precompressionRange'], 0)
        self.assertEqual((options['beamLimitDamp'], options['beamLimitDampRebound'], options['longBoundRange']), (0, 123, 0))

    def test_reject_invalid_settings_and_references(self):
        for changes in (dict(OwnerA='ownerB'), dict(OwnerA='missing'), dict(AnchorA='missing'), dict(Id=' '),
                        dict(TautLengthM=.399), dict(TautLengthM=math.inf), dict(StiffnessNPerM=math.nan),
                        dict(StiffnessNPerM=0), dict(ExtensionDampingNsPerM=-1), dict(ExtensionDampingNsPerM=math.inf)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                project=example()
                project['LimitStraps'][0].update(changes)
                compile_rows(project, *pins())
        for changes in (dict(Status='needs_repair'), dict(Position=[0, .001, 0]), dict(References=[]), dict(BodyReferences=['unassigned']),
                        dict(GeneratedSource='auto_connect'), dict(Position=[math.nan, 0, 0])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                project=example()
                project['Anchors'][0].update(changes)
                compile_rows(project, *pins())

    def test_later_duplicate_or_reversed_pair_is_atomic(self):
        for changes in ({}, dict(Id='another',OwnerB='ownerA',OwnerA='ownerB',AnchorB='pinA',AnchorA='pinB')):
            project=example()
            project['LimitStraps'].append(project['LimitStraps'][0] | changes)
            output=['existing']
            with self.assertRaises(ValueError):
                output.extend(compile_rows(project, *pins()))
            self.assertEqual(output, ['existing'])

    def test_complete_generator_preserves_existing_physics(self):
        import components
        from test_vehicle_template_graph import fixture
        from vehicle_templates import generate
        project, frame, spec, cad = fixture('primary')
        with patch.object(components, 'read_geometry', side_effect=cad):
            graph, base, *_ = generate(project, frame, spec)
            empty = generate(project | dict(LimitStraps=[]), frame, spec)[1]
            self.assertEqual(base, empty)
            authored = example()
            strap = authored['LimitStraps'][0]
            for side, anchor, owner in zip('AB', authored['Anchors'], ('frame', 'fl_upright')):
                n = next(n for n, o in graph.owners.items() if o == owner)
                anchor.update(ComponentId=owner, Position=list(map(float,graph.nodes[n]['position'])))
                strap['Owner'+side]=owner
                next(c for c in project['Components'] if c['Id']==owner)['Selections']=[dict(Reference=anchor['ComponentReference'])]
            strap['TautLengthM'] = math.dist(*(a['Position'] for a in authored['Anchors']))+.05
            project.update(Anchors=authored['Anchors'], LimitStraps=[strap])
            part = generate(project, frame, spec)[1]
            row = part['beams'].pop()
            self.assertEqual(row[2]['longBoundRange'], 0)
            self.assertAlmostEqual(row[2]['precompressionRange'], .05, delta=1e-8)
            self.assertEqual(part, base)


if __name__ == '__main__':
    if '--native' in sys.argv:
        folder = Path(sys.argv[-1])
        project = json.loads((folder/'fixture.SLDASM.beamng-project.json').read_text(encoding='utf-8-sig'))
        rows = compile_rows(project, *pins())
        assert len(rows) == 1 and rows[0][2]['name'] == 'limit_strap_' + project['LimitStraps'][0]['Id']
        analytic(rows[0])
        (folder/'strap.jbeam').write_text(json.dumps({'fixture': {'beams': [['id1:', 'id2:'], *rows]}}, indent=2))
        print('PASS bundled strap row and analytic force checks')
    else:
        unittest.main()
