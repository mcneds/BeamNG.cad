"""Compile reviewed frame-cut ownership into native BeamNG break groups."""
from collections import defaultdict
import re


def _edge(nodes):
    return tuple(sorted(nodes))


def _bar(nodes):
    return min(tuple(nodes), tuple(reversed(nodes)))


def _keys(rows, size):
    if not isinstance(rows, list):
        raise ValueError('Expected a list of frame constraints')
    result = []
    for row in rows:
        if (not isinstance(row, list) or len(row) != size or
                any(not isinstance(n, str) or not n for n in row) or len(set(row)) != size):
            raise ValueError('Invalid node names in frame fracture path')
        result.append((_edge if size == 2 else _bar)(row))
    if len(result) != len(set(result)):
        raise ValueError('Duplicate constraint in frame fracture path')
    return result


def validate(paths):
    if not isinstance(paths, list) or not paths:
        raise ValueError('Expected at least one reviewed frame fracture path')
    names, claimed, angular = set(), set(), set()
    for path in paths:
        if not isinstance(path, dict) or set(path) != {'id', 'body_id', 'trigger', 'followers', 'torsionbars'}:
            raise ValueError('Invalid frame fracture path fields')
        name = path['id']
        if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9_-]+', name) or name in names:
            raise ValueError('Invalid or repeated frame fracture path ID')
        if not isinstance(path['body_id'], str) or not path['body_id']:
            raise ValueError('Frame fracture path needs its source CAD body ID')
        if not isinstance(path['followers'], list) or not path['followers']:
            raise ValueError('Frame fracture group needs dependent beams')
        edges = set(_keys([path['trigger'], *path['followers']], 2))
        bars = set(_keys(path['torsionbars'], 4))
        if claimed & edges or angular & bars:
            raise ValueError('Two fracture paths claim the same constraint')
        names.add(name)
        claimed.update(edges)
        angular.update(bars)


def apply(part, namespace, chassis, bodies, paths):
    validate(paths)
    prefix = namespace + '__'
    chassis = set(chassis)
    beams, incident = defaultdict(list), defaultdict(set)
    defaults = {}
    for row in part['beams'][1:]:
        if isinstance(row, dict):
            defaults.update(row)
            continue
        options = defaults | (row[2] if len(row) > 2 else {})
        beams[_edge(row[:2])].append((row, options))
    cascading, angular_rows, duplicate_bars = set(), set(), set()
    defaults = {}
    for row in part.get('torsionbars', [])[1:]:
        if isinstance(row, dict):
            defaults.update(row)
            continue
        if isinstance(row, list):
            nodes = row[:4]
            key = _bar(nodes)
            if key in angular_rows:
                duplicate_bars.add(key)
            angular_rows.add(key)
            options = defaults | (row[4] if len(row) > 4 else {})
            if options.get('breakGroup') and options.get('breakGroupType', 0) == 0:
                cascading.add(_bar(nodes))
            for pair in zip(nodes, nodes[1:]):
                incident[_edge(pair)].add(_bar(nodes))

    reserved = {prefix + 'frame_cut_' + path['id'] for path in paths}
    for section in ('nodes', 'beams', 'torsionbars', 'triangles', 'props'):
        for entry in part.get(section, [])[1:]:
            options = entry if isinstance(entry, dict) else (entry[-1] if entry and isinstance(entry[-1], dict) else {})
            groups = options.get('breakGroup', [])
            if isinstance(groups, str):
                groups = [groups]
            if groups and reserved.intersection(groups):
                raise ValueError('Frame fracture group name already in use')
    changes, reports = [], []
    for path in paths:
        group = prefix + 'frame_cut_' + path['id']
        if path['body_id'] not in bodies:
            raise ValueError('Unknown frame CAD body: ' + path['body_id'])
        edges = [[prefix + n for n in pair] for pair in [path['trigger'], *path['followers']]]
        expected = {_bar([prefix + n for n in row]) for row in path['torsionbars']}
        affected = set()
        for i, pair in enumerate(edges):
            key = _edge(pair)
            if not chassis.issuperset(pair) or len(beams[key]) != 1:
                raise ValueError('Frame fracture edge missing, duplicated or outside chassis: ' + str(pair))
            row, options = beams[key][0]
            if options.get('breakGroup') or (i == 0 and not options.get('cadFrameTear')):
                raise ValueError('Frame fracture path overlaps an existing group or lacks a tear trigger')
            affected.update(incident[key])
            changes.append((row, group, int(i != 0)))
        if any(not chassis.issuperset(bar) for bar in affected):
            raise ValueError('Frame fracture path would release an angular support outside the chassis')
        if affected & duplicate_bars:
            raise ValueError('Ambiguous duplicate torsion bars on fracture path')
        if affected & cascading:
            raise ValueError('Dependent torsion bar triggers another break group')
        if affected != expected:
            raise ValueError('Consecutive support beams would release a different set of torsion bars')
        reports.append(dict(id=path['id'], body_id=path['body_id'], break_group=group,
                            followers=len(edges)-1, torsionbars=len(affected)))
    for row, group, kind in changes:
        if len(row) == 2:
            row.append({})
        row[2].update(breakGroup=group, breakGroupType=kind)
    return reports
