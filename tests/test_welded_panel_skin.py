import copy
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
from prepare_frame import write_dae
from welded_panel_skin import continuous_sheets, share_member_locators


class WeldedSheetSkinTests(unittest.TestCase):
    def test_adjacent_frame_patches_share_only_their_own_members_locators(self):
        names = ['car__diagonal_skin_0002','car__diagonal_skin_0004','car__rail_skin_0004']
        regions = [dict(mesh=mesh,nodes=list(nodes)) for mesh,nodes in zip(names,['abcd','bcde','defg'])]
        expected_regions = copy.deepcopy(regions)
        part = dict(nodes=[['id','posX','posY','posZ']]+[[n,0,0,0,dict(group=['frame'])] for n in 'abcdefg'],
                    flexbodies=[['mesh','[group]:']]+[[name,[name+'_group']] for name in names],
                    controller=[['fileName'],['cadSkin',dict(regions=regions)]])
        share_member_locators(part,dict(BodyIds=['diagonal','rail']),'car')
        group = 'car__diagonal_skin_nodes'
        self.assertEqual([r[1] for r in part['flexbodies'][1:]], [[group],[group],[names[2]+'_group']])
        self.assertEqual([r[0] for r in part['nodes'][1:] if group in r[-1]['group']],list('abcde'))
        self.assertEqual(regions,expected_regions)

    def test_welds_positions_preserves_uv_seam_and_tube_damage(self):
        panel = 'car__floor'
        patches = [panel+'_skin_0001', panel+'_skin_0002', 'car__tube_skin_0003']
        triangles = [[(0,0,0), (1,0,0), (0,1,0)], [(1,0,0), (1,1,0), (0,1,0)]]
        uvs = [[(0,0), (1,0), (0,1)], [(0.2,0), (0.8,1), (0.2,1)]]
        meshes = [(dict(Id=name, TextureCoordinates=uvs[i%2]), [triangles[i%2]]) for i,name in enumerate(patches)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'frame.dae'
            write_dae(path, meshes)
            dae = path.read_bytes()
        regions = [dict(mesh=name, nodes=list(n)) for name,n in zip(patches, ['abcd','bcde','efgh'])]
        nodes = [['id','posX','posY','posZ']]+[[n,0,0,0,dict(group=['frame'],nodeWeight=2)] for n in 'abcdefgh']
        part = dict(nodes=nodes, beams=[['id1:','id2:'], ['a','b',{'beamStrength':350}]],
                    flexbodies=[['mesh','[group]:']]+[[n,['frame']] for n in patches],
                    controller=[['fileName'], ['cadSkin',dict(regions=regions)]])
        beams = copy.deepcopy(part['beams'])
        root = ET.fromstring(continuous_sheets(part, dae, [dict(FrameAttachment='welded',BodyIds=['floor'])], 'car'))
        self.assertEqual(part['beams'], beams)
        self.assertEqual(part['controller'][1][1]['regions'], regions[-1:])
        self.assertEqual(part['flexbodies'][1:], [[patches[2],['frame']], [panel,[panel+'_sheet']]])
        self.assertEqual([r[0] for r in nodes[1:] if panel+'_sheet' in r[-1]['group']], list('abcde'))
        geometries = {g.get('name'): g for g in root.findall('.//{*}geometry')}
        self.assertEqual(set(geometries), {patches[2],panel})
        mesh = geometries[panel].find('{*}mesh')
        sources = {s.get('id'): s.find('{*}float_array').text.split() for s in mesh.findall('{*}source')}
        points = sources[panel+'-positions']
        self.assertEqual(len(points), 4*3)
        for i,tri in enumerate(mesh.findall('{*}triangles')):
            self.assertEqual(tri.get('material'), 'slot_0')
            indices = list(map(int,tri.findtext('{*}p').split()))
            tex = sources[tri.find("{*}input[@semantic='TEXCOORD']").get('source')[1:]]
            for corner,(v,t) in enumerate(zip(indices[::2], indices[1::2])):
                self.assertEqual(tuple(map(float,points[3*v:3*v+3])), triangles[i][corner])
                self.assertEqual(tuple(map(float,tex[2*t:2*t+2])), uvs[i][corner])
