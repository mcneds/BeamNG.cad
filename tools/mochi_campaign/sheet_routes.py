"""Bind measured front sheet or center skid plate weld paths to a frozen front-bay tube route library."""
import argparse
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from frame_load_path import edge, table
from frame_harness.build import node_table
from front_bay_modal_routes import reconstruct
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def weld_stations(panel, stations, sections):
    xyz = np.asarray(panel['xyz'])
    ends = np.array([row[:2] for row in panel['spans']])
    start = xyz[ends[:, 0]]
    vector = xyz[ends[:, 1]] - start
    length2 = np.sum(vector**2, axis=1)
    useful = length2 > 1.e-16
    start, vector, length2 = start[useful], vector[useful], length2[useful]
    radius = np.array([sections[row[2]]['radius_m'] for row in panel['spans']])[useful]
    axes = np.asarray(panel['axes'])
    uv = np.asarray(panel['uv'])
    result = {}
    for name, point in stations.items():
        fraction = np.clip(np.sum((point - start) * vector, axis=1) / length2, 0., 1.)
        on_weld = start + fraction[:, None] * vector
        distance = np.linalg.norm(on_weld - point, axis=1)
        i = int(np.argmin(distance))
        if distance[i] <= radius[i] + .018:
            result[name] = (uv[0] + axes @ (on_weld[i] - xyz[0]), float(distance[i]))
    return result


class SheetFootprint:
    def __init__(self, panel):
        triangles = np.asarray(panel['uv'])[np.asarray(panel['faces'])]
        self.low = triangles.min(axis=1)
        self.high = triangles.max(axis=1)
        self.origin = triangles[:, 0]
        self.inverse = np.linalg.inv((triangles[:, 1:] - self.origin[:, None]).transpose(0, 2, 1))

    def coverage(self, a, b):
        """Clip a source chord against each triangle and merge its covered intervals."""
        tol = 1.e-9
        use = np.all((self.low <= np.maximum(a, b) + tol) & (self.high >= np.minimum(a, b) - tol), axis=1)
        if not np.any(use):
            return 0., 1.
        inverse = self.inverse[use]
        at = np.einsum('fij,fj->fi', inverse, a - self.origin[use])
        along = (inverse @ (b - a))
        start = np.column_stack((at, 1. - at.sum(axis=1)))
        slope = np.column_stack((along, -along.sum(axis=1)))
        parallel = abs(slope) <= 1.e-14
        useful = ~np.any(parallel & (start < -tol), axis=1)
        start, slope, parallel = start[useful], slope[useful], parallel[useful]
        t = np.divide(-tol - start, slope, out=np.zeros_like(start), where=~parallel)
        begin = np.maximum(0., np.where(slope > 1.e-14, t, 0.).max(axis=1))
        end = np.minimum(1., np.where(slope < -1.e-14, t, 1.).min(axis=1))
        spans = sorted(zip(begin, end, strict=True))
        covered = 0.
        finish = 0.
        gap = 0.
        for low, high in spans:
            if high <= max(low, finish):
                continue
            if low > finish:
                gap = max(gap, low - finish)
            covered += high - max(low, finish)
            finish = high
        return covered, max(gap, 1. - finish)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("front-sheet", "skid-plate"))
    for field in ('original', 'audit', 'calibration', 'recipe', 'seed', 'library', 'output', 'receipt'):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    read = lambda path: json.loads(path.read_bytes())
    ref = args.original / 'reference.json'
    panel_path = args.calibration / 'welded-panels.json'
    spec, audit, recipe, seed, library, source = map(read, (ref, args.audit, args.recipe, args.seed,
                                                         args.library, panel_path))
    if (spec['archive_sha256'] != library['archive_sha256'] or checksum(ref) != library['original_fixture_sha256']
            or checksum(args.recipe) != library['recipe_sha256'] or checksum(args.seed) != library['fit_sha256']
            or checksum(args.audit) != recipe['audit_sha256']
            or {p['id'] for p in source['panels']} != set(spec['welded_components'])):
        raise ValueError('Sheet routes require the frozen original assembly and welded sheet scope')
    stock = read(args.original / 'fixture.jbeam')['cad_welded_mochi']
    native, _ = reconstruct(stock, recipe, seed)
    nodes = node_table(native)
    skid_plate = args.panel == 'skid-plate'
    y_min, y_max = (.245, 1.18) if skid_plate else (-.075, .75)
    points = {n: np.asarray(v['position']) for n, v in nodes.items() if ('__sh' in n or '_lower_inner_' in n or n in recipe['points']) and y_min <= v['position'][1] <= y_max}
    existing = {edge(row[:2]) for row in table(native, 'beams')}
    named = {tuple(row['nodes']): row for row in library['candidates'] if row['kind'] == 'axial'}
    retired={tuple(nodes_) for record in ('biaxial_route_retirement','weld_replacement','recent_route_retirement')
             for field in ('retired_rows','removed') for kind,nodes_ in recipe.get(record,{}).get(field,[]) if kind=='axial'}
    additions = {}
    counts = {}
    for p in source['panels']:
        if skid_plate:
            if p['name'] != 'Center Skid Plate':
                continue
        elif p.get('reference_model', 'membrane') not in ('membrane','shell') or min(row[1] for row in p['xyz']) > .43:
            continue
        attached = weld_stations(p, points, audit['sections'])
        datum = SheetFootprint(p)
        accepted, installed, measured = 0, 0, 0
        closest = None
        for a, b in combinations(sorted(attached), 2):
            ends = (a, b)
            span = np.linalg.norm(points[a] - points[b])
            if not .095 <= span <= .72 or (not skid_plate and min(points[a][1], points[b][1]) > .36) or ends in retired:
                continue
            u, d1 = attached[a]
            v, d2 = attached[b]
            length = np.linalg.norm(v - u)
            if length < .8 * span:
                continue
            covered, gap = datum.coverage(u, v)
            closest = max(closest or 0., float(covered))
            if covered < .97 or gap * length > .015:
                continue
            audit_row = dict(panel_id=p['id'], panel_name=p['name'], weld_endpoint_distance_m=[d1, d2],
                             projected_span_m=float(length), sheet_coverage=float(covered),
                             longest_uncovered_m=float(gap * length))
            if ends in named:
                named[ends].setdefault('welded_sheet_paths', []).append(audit_row)
                measured += 1
                continue
            if ends in existing:
                installed += 1
                continue
            if ends not in additions:
                masses = [nodes[n]['options']['nodeWeight'] for n in ends]
                capacity = STEP_LIMIT / (DT**2 * sum(1. / m for m in masses))
                additions[ends] = dict(kind='axial', nodes=ends, reference_rate=capacity,physical_front_path=True,
                                       cad_members=[], welded_sheet_paths=[])
            additions[ends]['welded_sheet_paths'].append(audit_row)
            accepted += 1
        counts[p['name']] = dict(attached_stations=len(attached), new_paths=accepted, existing_routes=measured,
                                 installed_beams=installed, highest_chord_coverage=closest)
    library['candidates'].extend(additions[k] for k in sorted(additions))
    library.update(parent_library_sha256=checksum(args.library), welded_panels_sha256=checksum(panel_path),
                   added_welded_sheet_rows=len(additions), measured_welded_sheet_rows=sum(
                       'welded_sheet_paths' in row for row in library['candidates']))
    args.output.write_text(json.dumps(library, indent=2, allow_nan=False), encoding='utf-8')
    args.receipt.write_text(json.dumps(dict(original_fixture_sha256=checksum(ref), panels_sha256=checksum(panel_path),
                                          library_sha256=checksum(args.output), added_rows=len(additions),
                                          source_panels=counts), indent=2, allow_nan=False), encoding='utf-8')
    print('New welded sheet routes', len(additions), counts)


if __name__ == '__main__':
    main()
