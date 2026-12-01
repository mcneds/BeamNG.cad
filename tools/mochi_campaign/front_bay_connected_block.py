"""Replace experimental front-frame paths with a connected CAD interface block."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh
from scipy.sparse.linalg import splu

from distributed_rail_fit import (
    archive_part, damping_control, largest, read_cad_scores, spring_columns, step_matrix,
)
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_load_path import edge, table
from frame_port_compare import cad_frame
from front_bay_corridor import make_routes, path_distance, source_spans
from front_bay_modal_routes import reconstruct
from front_bay_paths import allowed_routes
from front_bay_transfer_refine import measured_interface
from front_bay_weld_replacement import retired_routes
from rail_cross_sections import matrix
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def section_routes(part, frame, points, sections, full_depth=False):
    """Keep longer routes on the measured weld network across the interface."""
    at = np.array([points[n] for section in sections for n in section])
    owner = np.repeat(np.arange(len(sections)), [len(s) for s in sections])
    assigned = {}
    for name, point in points.items():
        distance = np.linalg.norm(at - point, axis=1)
        near = int(np.argmin(distance))
        if distance[near] <= .16:
            assigned[name] = int(owner[near])
    for i, section in enumerate(sections):
        assigned.update(dict.fromkeys(section, i))
    spans = source_spans(frame, full_depth=True)
    local = {n: p for n, p in points.items() if n in assigned}
    routes, matched = allowed_routes(part, frame, spans, local, include_angular=True)
    if full_depth:
        deeper, _, _ = make_routes(frame, part, local, full_depth=True)
        routes.update(deeper)
    names, path = path_distance(local, matched, frame, spans)
    xyz = np.array([local[n] for n in names])
    d = np.linalg.norm(xyz[:, None] - xyz[None, :], axis=2)
    existing = {edge(row[:2]) for row in table(part, 'beams')}
    for a, b in zip(*np.nonzero(np.triu((d >= .115) & (d <= 1.38) & (path <= np.maximum(1.25 * d, d + .34)), 1))):
        key = edge((names[a], names[b]))
        if key not in existing:
            routes['axial', key] = sorted({spans[matched[n]]['member'] for n in key})
    across = {key: members for key, members in routes.items()
              if len({assigned[n] for n in key[1]}) > 1}
    return across, assigned


def select_block(routes, assigned, sections, stock, part, whole, free, loads, count, depth_bands=(), depth_quota=0):
    K, native_names = matrix(part)
    nodes = node_table(whole)
    points = {n: np.asarray(v['position']) for n, v in nodes.items()}
    step, names = step_matrix(whole)
    _, step_modes = largest(step, 24)
    keys = sorted(routes)
    native = spring_columns(keys, points, native_names)[free]
    H = spring_columns(keys, points, names).multiply(
        np.repeat([DT * nodes[n]['options']['nodeWeight']**-.5 for n in names], 3)[:, None])
    capacity = STEP_LIMIT / np.asarray(H.power(2).sum(axis=0)).ravel()
    U = splu(K[free][:, free].tocsc()).solve(loads)
    response = loads.T @ U
    w, V = eigh(.5 * (response + response.T))
    strain = native.T @ (U @ (V / np.sqrt(w)))
    i, j = np.triu_indices(len(w))
    symmetry = np.where(i == j, 1., np.sqrt(2.))
    group = grouped_pairs(keys, points)
    group_count = int(group.max()) + 1
    block = np.zeros((group_count, len(i)))
    np.add.at(block, group, capacity[:, None] * strain[:, i] * strain[:, j] * symmetry)
    spectral = np.bincount(group, weights=capacity * np.mean((H.T @ step_modes)**2, axis=1))
    station_sets = [set() for _ in range(group_count)]
    depth_membership = np.zeros((group_count, len(depth_bands)), dtype=bool)
    for (kind, ends), g in zip(keys, group):
        station_sets[g].update(assigned[n] for n in ends)
        if depth_quota:
            axis = ends if kind == 'axial' else ends[1:3]
            ends_z = [points[n][2] for n in axis]
            center_y = float(np.mean([points[n][1] for n in axis]))
            if min(ends_z) <= .26 and max(ends_z) >= .32 and abs(ends_z[1] - ends_z[0]) >= .22:
                for i, (low, high) in enumerate(depth_bands):
                    depth_membership[g, i] |= low <= center_y < high

    # All measured station groups must be connected by the chosen routes.
    # The greedy correction then spans several load patterns in that graph.
    residual = np.diag(np.log(w))[i, j] * symmetry
    initial = float(np.linalg.norm(residual))
    norm = np.linalg.norm(block, axis=1)
    normalizer = np.maximum(norm, 1.e-12) * (1. + 12. * spectral)
    component = np.arange(len(sections))
    anchored = {}
    touched = set().union(*station_sets)
    for station in set(component) - touched:
        peers = []
        for row in table(stock, 'beams'):
            a, b = row[:2]
            if a in assigned and b in assigned and row[-1]['beamSpring'] > 0.:
                ends = {assigned[a], assigned[b]}
                if station in ends and touched.intersection(ends):
                    peers.append((row[-1]['beamSpring'], edge((a, b)), min(touched.intersection(ends))))
        if not peers:
            raise ValueError(f'Interface section {station} has neither measured routes nor an authored anchor')
        _, link, peer = max(peers)
        component[station] = component[peer]
        anchored[int(station)] = dict(beam=link, section=int(peer))
    selected = {}
    depth_count = np.zeros(len(depth_bands), dtype=int)
    for _ in range(count):
        projection = (block @ residual) / normalizer
        if selected:
            projection[list(selected)] = -np.inf
        unfilled = depth_count < depth_quota
        connected = len(set(component)) == 1
        if unfilled.any():
            projection[~np.any(depth_membership[:, unfilled], axis=1)] = -np.inf
        elif not connected:
            joins = [len(set(component[list(s)])) > 1 for s in station_sets]
            projection[~np.array(joins)] = -np.inf
        g = int(np.argmax(projection))
        if connected and not unfilled.any() and projection[g] <= 1.e-8:
            break
        if not np.isfinite(projection[g]):
            raise ValueError('Measured route library cannot connect all sections and required depth bands')
        ids = sorted(station_sets[g])
        component[np.isin(component, component[ids])] = component[ids[0]]
        weight = max(0., float(block[g] @ residual)) / max(norm[g]**2, 1.e-18)
        take = min(.065, weight)
        selected[g] = take
        depth_count += depth_membership[g]
        residual -= take * block[g]
    if len(set(component)) != 1 or np.any(depth_count < depth_quota):
        raise ValueError('The selected routes do not span the CAD interface and its depth bands')
    chosen = [dict(kind=kind, nodes=ends, reference_rate=float(capacity[k]), cad_members=routes[kind, ends],
                   coupled_sections=sorted(station_sets[group[k]]), selection_scale=selected[group[k]])
              for k, (kind, ends) in enumerate(keys) if group[k] in selected]
    return chosen, dict(candidate_rows=len(keys), chosen_groups=len(selected),
                        initial_log_work_residual=initial, linearized_log_work_residual=float(np.linalg.norm(residual)),
                        section_count=len(sections), retained_authored_anchors=anchored,
                        cross_depth_route_groups_by_band=depth_count.tolist(),
                        cad_interface_directions=loads.shape[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('original', 'archive', 'audit', 'calibration', 'interface', 'review', 'recipe', 'seed',
                 'output_recipe', 'output_seed'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--groups', type=int, default=55)
    parser.add_argument('--retire', type=int, default=150)
    parser.add_argument('--retirement-work-limit', type=float, default=.005)
    parser.add_argument('--rank-after-retirement', action='store_true',
                        help='Select new routes against the partial graph left by retirement')
    parser.add_argument('--compliance-fraction', type=float, default=.03)
    parser.add_argument('--depth-groups-per-band', type=int, default=0,
                        help='Require upper-to-lower measured paths in each longitudinal interface band')
    parser.add_argument('--activate-selected-routes', action='store_true',
                        help='Seed the block with its selected relative rates under the exact assembled cap')
    args = parser.parse_args()
    if (args.groups < 10 or args.retire < 0 or not 0. < args.compliance_fraction <= 1.
            or not 0. < args.retirement_work_limit <= .25 or args.depth_groups_per_band < 0):
        parser.error('Use enough groups to connect the sections and a valid compliance fraction')
    load = lambda p: json.loads(p.read_bytes())
    original_path = args.original / 'reference.json'
    spec, review, recipe, seed = map(load, (original_path, args.review, args.recipe, args.seed))
    source = checksum(args.archive)
    if (not spec['archive_sha256'] == recipe['archive_sha256'] == seed['archive_sha256'] == source
            or checksum(args.recipe) != seed['prototype_sha256'] or checksum(args.audit) != recipe['audit_sha256']
            or checksum(original_path) != review['original_fixture_sha256']
            or checksum(args.interface) != review['basis_sha256']):
        raise ValueError('The CAD interface and spring graph have different provenance')
    if recipe['points'] or recipe['added_mass_kg'] or seed['mass_floor_crossings']:
        raise ValueError('The connected block requires the existing authored point roster and guarded masses')
    stock = load(args.original / 'fixture.jbeam')['cad_welded_mochi']
    native, damping = damping_control(archive_part(args.archive, 'mochi_pickup_test'))
    if damping != seed['damping_control'] or seed.get('frame_damping_changes'):
        raise ValueError('The candidate damping differs from the guarded seed')
    part, _ = reconstruct(stock, recipe, seed)
    whole, _ = reconstruct(native, recipe, seed)
    K, names = matrix(part)
    points = {n: np.asarray(v['position']) for n, v in node_table(part).items()}
    free, loads, _, _ = measured_interface(args.interface, K, points, names, source,
                                            checksum(original_path), checksum(args.seed), args.compliance_fraction)
    frame = cad_frame(args.audit, args.calibration, spec['welded_components'])
    structural = {n: q for n, q in points.items() if '__sh' in n or ('__mount_' in n and 'fastener' not in n)}
    sections = review['sections']
    depth_bands = [r['y_m'] for r in review.get('depth_bands', [])] if args.depth_groups_per_band else []
    if args.depth_groups_per_band and not depth_bands:
        raise ValueError('Full-depth selection requires the measured interface bands')
    routes, assigned = section_routes(part, frame, structural, sections, full_depth=bool(depth_bands))
    chosen, stats = select_block(routes, assigned, sections, stock, part, whole, free, loads, args.groups,
                                 depth_bands, args.depth_groups_per_band)
    target = read_cad_scores(args.original, spec, args.audit, args.calibration)
    train = spec | {'levels': [r for r in spec['levels'] if r['id'].endswith('+1')]}
    members = {m for r in chosen for m in r['cad_members']}
    removed, removed_work, released = retired_routes(recipe, seed, part, train, target, members,
                                                       args.retire, whole, args.retirement_work_limit)
    keep = lambda row: (row['kind'], tuple(row['nodes'])) not in removed
    reduced = dict(recipe, new_rows=[r for r in recipe['new_rows'] if keep(r)])
    seed_rates = [r for r in seed['rates'] if keep(r)]
    if args.rank_after_retirement:
        reduced_seed = dict(seed, rates=seed_rates)
        partial, _ = reconstruct(stock, reduced, reduced_seed)
        partial_assembly, _ = reconstruct(native, reduced, reduced_seed)
        chosen, stats = select_block(routes, assigned, sections, stock, partial, partial_assembly,
                                     free, loads, args.groups, depth_bands, args.depth_groups_per_band)
    amended = dict(reduced, new_rows=reduced['new_rows'] + chosen,
                   connected_block=dict(stats, original_fixture_sha256=checksum(original_path),
                                        source_fit_sha256=checksum(args.seed), interface_sha256=checksum(args.interface),
                                        retired_rows=sorted(removed), retired_work_fraction=removed_work,
                                        retirement_work_limit=args.retirement_work_limit,
                                        ranks_after_retirement=args.rank_after_retirement,
                                        cross_depth_y_bands_m=depth_bands,
                                        retired_mean_top_mode_step_release=released, added_rows=len(chosen),
                                        new_row_keys=[[r['kind'], r['nodes']] for r in chosen]))
    candidate = dict(seed, rates=seed_rates,
                     cad_interface_reference_fit_sha256=checksum(args.seed))
    candidate.pop('results', None)
    # The exact step and original-fixture repair remain the final checks of a seed.
    scales = (1., .5, .25, .125, .0625, .004, .001) if args.activate_selected_routes else (.004, .001, .0001)
    for scale in scales:
        candidate['rates'] = seed_rates + [
            dict(kind=r['kind'], nodes=r['nodes'], rate=scale * r['reference_rate'] *
                 (max(r['selection_scale'], .001) if args.activate_selected_routes else 1.)) for r in chosen]
        trial, _ = reconstruct(native, amended, candidate)
        S, _ = step_matrix(trial)
        peak = float(largest(S, 6)[0][-1])
        if peak <= STEP_LIMIT:
            break
    else:
        raise ValueError('The connected block cannot enter the step cap at positive rates')
    amended['connected_block']['seed_selected_route_factor'] = scale if args.activate_selected_routes else None
    if checksum(args.archive) != source:
        raise ValueError('The sealed assembly changed during the block experiment')
    args.output_recipe.write_text(json.dumps(amended, indent=2, allow_nan=False), encoding='utf-8')
    candidate.update(prototype_sha256=checksum(args.output_recipe), assembled_step=peak)
    args.output_seed.write_text(json.dumps(candidate, indent=2, allow_nan=False), encoding='utf-8')
    print('Connected sections', len(sections), 'new rows', len(chosen), 'retired rows', len(removed),
          'seed assembled step', peak, flush=True)


if __name__ == '__main__':
    main()
