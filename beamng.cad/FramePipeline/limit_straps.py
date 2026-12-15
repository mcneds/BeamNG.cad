"""Suspension straps between explicitly owned, coincident CAD and physics points."""
import hashlib
import json
import math
from pathlib import Path


def number(value, field):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'Limit strap requires a finite {field}')
    return value


def compile_rows(project, nodes, owners):
    straps = project.get('LimitStraps', [])
    if not straps:
        return []
    components = {c['Id']: c for c in project['Components']}
    anchors = {a['Id']: a for a in project['Anchors']}
    if len(anchors) != len(project['Anchors']):
        raise ValueError('Duplicate mount anchor ID')
    ids, pairs, rows = set(), set(), []

    def endpoint(strap, side):
        owner = strap.get('Owner' + side)
        anchor = anchors.get(strap.get('Anchor' + side))
        if (owner not in components or components[owner].get('Representation') == 'visual_only'
                or not anchor or anchor.get('ComponentId') != owner):
            raise ValueError('Limit strap mount has a missing or incorrect physical owner')
        if (anchor.get('Status') != 'resolved' or anchor.get('GeneratedSource')
                or anchor.get('CoordinateSpace') != 'component' or not anchor.get('ComponentReference')
                or not anchor.get('References')):
            raise ValueError('Repair the limit strap CAD reference before generation')
        component = components[owner]
        reference = anchor['ComponentReference']
        bodies = anchor.get('BodyReferences') or []
        if len(bodies) != len(anchor['References']):
            raise ValueError('Limit strap mount has incomplete CAD ownership')
        for body in bodies:
            if body is not None:
                key = hashlib.sha256((reference + '|' + body).encode()).hexdigest()[:24]
                if 'body_' + key not in (component.get('BodyIds') or []):
                    raise ValueError('Limit strap mount body is outside the assigned physical owner')
            elif not any(reference in (s.get('Reference'), s.get('ComponentReference'))
                         for s in component.get('Selections') or []):
                folder = component.get('GeometryDirectory')
                if not folder or not any(m.get('ComponentReference') == reference for m in
                        json.loads((Path(folder)/'geometry.json').read_text(encoding='utf-8-sig'))['Meshes']):
                    raise ValueError('Limit strap datum is outside the assigned physical owner')
        point = anchor.get('Position')
        if not isinstance(point, list) or len(point) != 3:
            raise ValueError('Limit strap mount requires a resolved CAD position')
        for coordinate in point:
            number(coordinate, 'mount coordinate')
        matches = [n for n, component in owners.items() if component == owner
                   and math.dist(nodes[n]['position'], point) <= 1e-8]
        if len(matches) != 1:
            raise ValueError(f'Limit strap mount {anchor["Id"]} requires exactly one coincident physical node on {owner}')
        return matches[0]

    for strap in straps:
        identity = strap.get('Id')
        if not isinstance(identity, str) or not identity.strip() or identity in ids:
            raise ValueError('Missing or duplicate limit strap ID')
        ids.add(identity)
        a, b = endpoint(strap, 'A'), endpoint(strap, 'B')
        pair = tuple(sorted((a, b)))
        if strap['OwnerA'] == strap['OwnerB'] or pair in pairs:
            raise ValueError('Limit straps need distinct owners and unique mount pairs')
        pairs.add(pair)
        span = math.dist(nodes[a]['position'], nodes[b]['position'])
        length = number(strap.get('TautLengthM'), 'taut length')
        spring = number(strap.get('StiffnessNPerM'), 'tensile stiffness')
        damping = number(strap.get('ExtensionDampingNsPerM', 0), 'extension damping')
        if span <= 0 or length <= 0 or length + 1e-12 < span or spring <= 0 or damping < 0:
            raise ValueError('Invalid limit strap length, stiffness or damping')
        # Drive measures limit spring force from the beam rest length, even
        # when a nonzero long bound delays engagement. Set both to taut length.
        rows.append([a, b, dict(name='limit_strap_' + identity, beamType='|BOUNDED',
                    beamPrecompression=1, beamPrecompressionTime=0,
                    precompressionRange=max(0, length-span), beamSpring=0, beamDamp=0,
                    beamShortBound=1, longBoundRange=0, boundZone=0, beamLimitSpring=spring,
                    beamLimitDamp=0, beamLimitDampRebound=damping, beamStrength='FLT_MAX',
                    beamDeform='FLT_MAX', breakGroup='')])
    return rows
