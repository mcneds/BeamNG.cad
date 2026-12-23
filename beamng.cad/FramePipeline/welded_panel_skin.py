"""Keep a continuous flexbody across the calibrated render cells of a welded sheet."""
from copy import deepcopy
import xml.etree.ElementTree as ET

import numpy as np

from frame_attachments import welded


def share_member_locators(part, frame, model):
    """Use the same interpolation nodes on either side of each CAD member's render cuts."""
    controller = next((r[1] for r in part.get('controller', [])[1:] if r[0] == 'cadSkin'), None)
    if controller is None:
        return
    members = {model+'__'+body: [] for body in frame.get('BodyIds', [])}
    for region in controller['regions']:
        member, separator, _ = region['mesh'].rpartition('_skin_')
        if separator and member in members:
            members[member].append(region)
    nodes = {r[0]: r[-1] for r in part['nodes'][1:] if isinstance(r, list)}
    flex = {r[0]: r for r in part['flexbodies'][1:] if isinstance(r, list)}
    for member, regions in members.items():
        if len(regions) < 2:
            continue
        group = member+'_skin_nodes'
        for name in sorted({n for region in regions for n in region['nodes']}):
            nodes[name]['group'].append(group)
        for region in regions:
            flex[region['mesh']][1] = [group]


def join_geometry(library, scene, name, patches, geometries, scene_nodes, tag):
    """The sealed frame skin writer emits world-space triangles with optional UVs."""
    geometry = ET.SubElement(library, tag('geometry'), id=name+'-mesh', name=name)
    mesh = ET.SubElement(geometry, tag('mesh'))
    positions, primitives = [], []
    node = deepcopy(scene_nodes[patches[0]])
    node.attrib.update(id=name, name=name)
    node.find(tag('instance_geometry')).set('url', '#'+name+'-mesh')
    scene.append(node)
    offset = 0
    for patch in patches:
        original = geometries[patch]
        old = original.find(tag('mesh'))
        position_id = old.find(tag('vertices')).find(tag('input')).get('source')[1:]
        for source in old.findall(tag('source')):
            if source.get('id') == position_id:
                points = np.fromstring(source.findtext(tag('float_array')), sep=' ').reshape(-1, 3)
                positions.append(points)
            else:
                mesh.append(source)
        for primitive in old.findall(tag('triangles')):
            inputs = primitive.findall(tag('input'))
            vertex = next(i for i in inputs if i.get('semantic') == 'VERTEX')
            vertex.set('source', '#'+name+'-vertices')
            width = 1+max(int(i.get('offset', 0)) for i in inputs)
            indices = np.fromstring(primitive.findtext(tag('p')), dtype=int, sep=' ').reshape(-1, width)
            column = int(vertex.get('offset', 0))
            indices[:, column] += offset
            primitives.append((primitive, indices, column))
        offset += len(points)
        library.remove(original)
        scene.remove(scene_nodes[patch])

    # The partitioner writes both sides of a cut independently to ten significant
    # digits. Weld coincident positions while keeping UV indices and material slots.
    points, remap = np.unique(np.concatenate(positions).round(9), axis=0, return_inverse=True)
    source = ET.SubElement(mesh, tag('source'), id=name+'-positions')
    ET.SubElement(source, tag('float_array'), id=name+'-array', count=str(points.size)).text = ' '.join(
        format(x, '.10g') for x in points.flat)
    accessor = ET.SubElement(ET.SubElement(source, tag('technique_common')), tag('accessor'),
                             source='#'+name+'-array', count=str(len(points)), stride='3')
    for axis in 'XYZ':
        ET.SubElement(accessor, tag('param'), name=axis, type='float')
    vertices = ET.SubElement(mesh, tag('vertices'), id=name+'-vertices')
    ET.SubElement(vertices, tag('input'), semantic='POSITION', source='#'+name+'-positions')
    for primitive, indices, column in primitives:
        indices[:, column] = remap[indices[:, column]]
        primitive.find(tag('p')).text = ' '.join(map(str, indices.flat))
        mesh.append(primitive)


def continuous_sheets(part, dae, components, model):
    bodies = [body for c in components if welded(c) for body in c['BodyIds']]
    controller = next((r[1] for r in part.get('controller', [])[1:] if r[0] == 'cadSkin'), None)
    if not bodies or controller is None:
        return dae
    regions = controller['regions']
    root = ET.fromstring(dae)
    namespace = root.tag.split('}')[0][1:]
    ET.register_namespace('', namespace)
    def tag(local):
        return '{'+namespace+'}'+local
    library = root.find(tag('library_geometries'))
    scene = root.find('.//'+tag('visual_scene'))
    geometries = {g.get('name'): g for g in library.findall(tag('geometry'))}
    scene_nodes = {n.get('name'): n for n in scene.findall(tag('node'))}
    nodes = {row[0]: row[-1] for row in part['nodes'][1:] if isinstance(row, list)}
    replaced = set()
    sheets = []
    for body in bodies:
        name = model+'__'+body
        matches = [r for r in regions if r['mesh'].startswith(name+'_skin_')]
        if not matches:
            raise ValueError('Calibrated skin lacks welded panel '+body)
        patches = [r['mesh'] for r in matches]
        join_geometry(library, scene, name, patches, geometries, scene_nodes, tag)
        group = name+'_sheet'
        for n in sorted({n for r in matches for n in r['nodes']}):
            nodes[n]['group'].append(group)
        sheets.append([name, [group]])
        replaced.update(patches)
    part['flexbodies'] = [r for r in part['flexbodies'] if not isinstance(r, list) or r[0] not in replaced]+sheets
    controller['regions'] = [r for r in regions if r['mesh'] not in replaced]
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
