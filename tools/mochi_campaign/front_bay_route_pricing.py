"""Search an entire CAD route library and retain an independently verified compact graph."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import eigh
from scipy.sparse.linalg import splu
from scipy.special import logsumexp, softmax

from distributed_rail_fit import archive_part, damping_control, fixtures, largest, spring_columns, step_matrix
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_port_compare import cad_frame
from front_bay_joint_depth import JointDepthFit, work_training
from front_bay_modal_routes import reconstruct
from front_bay_port_compliance import attachment_work, original_attachment_loads
from front_bay_rack_transfer import (RackSupportTransfer, RackTransfer, add_longitudinal_rail_loads,
                                     add_lower_pivot_loads, attainable_rack_work, declared_rack_loads,
                                     rack_cad_reactions, rack_cad_work)
from front_bay_section_transfer import (BRANCHES, FRONT_BAY_CUTS_M, CadPanelSections, SectionTransfer,
                                        cad_fixture, cad_tube_operator, cut_balance, native_flux, native_operator)
from front_bay_transfer_refine import TransferFit, interface_force_target, measured_interface
from front_bay_support_impedance import SupportImpedance, original_support_target, support_coordinates, support_work
from passive_frame_coordinates import condense_unloaded
from rail_cross_sections import matrix
from rail_fixture_mass_bound import moments
from rail_span_screen import DT, STEP_LIMIT
from run import checksum


def link_key(row):
    return row['kind'], tuple(row['nodes'])


def compact_solution(problem, x, mass, incoming, group):
    """Remove weak trial rows so long as the exact training checks survive."""
    base_loss, _, _ = problem.objective(problem.fit.changed(x), x)
    trials = []
    for level in (1.e-3, 3.e-4, 1.e-4, 1.e-5, 0.):
        keep = x.copy()
        eligible = group[incoming:]
        remove = np.unique(eligible[keep[eligible] <= level])
        keep[remove] = 0.
        K = problem.fit.changed(keep)
        margin = problem.fit.original(K)
        step = problem.spectrum(keep, mass, add_cuts=False)
        loss, _, _ = problem.objective(K, keep)
        active = int(np.sum(keep[eligible] > 0.))
        trials.append(dict(threshold=level, active_library_rows=active, step=step,
                           original_margin=margin, loss=float(loss)))
        if step <= STEP_LIMIT and margin <= 1. and loss <= base_loss + max(1.e-7, .002 * base_loss):
            return keep, trials
    raise ValueError('The unpruned route solution failed its exact training replay')


class WeakDepthFit(TransferFit):
    def partitioned_compliance(self, compliance, strain):
        """Focus added stiffness on the softest measured depth directions."""
        i = self.primary_modes
        primary = self.primary_weight
        secondary = 1. - primary
        head = compliance[:i, :i]
        tail = compliance[i:, i:]
        a, A = eigh(.5 * (head + head.T))
        b, B = eigh(.5 * (tail + tail.T))
        log_head = np.log(a)
        log_tail = np.maximum(0., np.log(b))
        unit = .32
        pooled = log_tail**2 / unit
        mixed = .5 * (compliance[:i, i:] + compliance[i:, :i].T)
        value = .5 * primary * np.mean(log_head**2)
        value += .5 * secondary * (unit * (logsumexp(pooled) - np.log(len(pooled))) + np.mean(mixed**2))
        slope = -primary * np.mean((strain[:, :i] @ A)**2 * (log_head / a)[None, :], axis=1)
        slope -= secondary * np.sum((strain[:, i:] @ B)**2 * (softmax(pooled) * log_tail / b)[None, :], axis=1)
        slope -= secondary * np.sum((strain[:, :i] @ mixed) * strain[:, i:], axis=1) / mixed.size
        return value, slope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('original', 'archive', 'audit', 'calibration', 'interface', 'library', 'recipe',
                 'seed', 'output_recipe', 'output_seed'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--iterations', type=int, default=12)
    parser.add_argument('--transfer-kg', type=float, default=1.25)
    parser.add_argument('--primary-weight', type=float, default=.86)
    parser.add_argument('--work-tolerance', type=float, default=.075)
    parser.add_argument('--center-original-work', type=float, default=0.)
    parser.add_argument('--prioritize-soft-depth', action='store_true')
    parser.add_argument('--force-closure-weight', type=float, default=0.)
    parser.add_argument('--section-transfer-weight', type=float, default=0.)
    parser.add_argument('--section-receipt', type=Path)
    parser.add_argument('--anchored-port-weight', type=float, default=0.)
    parser.add_argument('--rack-manifest', type=Path)
    parser.add_argument('--rack-rail-ports', type=Path)
    parser.add_argument('--rack-lateral-rail-loads', action='store_true')
    parser.add_argument('--rack-lower-pivot-loads', action='store_true',
                        help='Include reciprocal work with the original lower-pivot forces')
    parser.add_argument('--rack-transfer-weight', type=float, default=0.)
    parser.add_argument('--rack-fore-aft-emphasis', type=float, default=4.)
    parser.add_argument('--rack-support-weight', type=float, default=0.)
    parser.add_argument('--rack-attainable-work', action='store_true')
    parser.add_argument('--support-impedance-weight', type=float, default=0.)
    parser.add_argument('--fit-rack-fasteners', action='store_true',
                        help='Retain the declared rack fasteners and fit their eligible frame-side rates')
    parser.add_argument('--rate-targets', type=Path)
    parser.add_argument('--retain-sheet-rate-fraction', type=float, default=0.,
                        help='Keep this fraction of the funded sheet chords and their three-axis support rates')
    parser.add_argument('--condense-fasteners', action='store_true',
                        help='Fix and condense unloaded interior fasteners for original-only calibration')
    args = parser.parse_args()
    if (args.iterations < 1 or not 0. <= args.transfer_kg < np.inf or not 0. < args.primary_weight <= 1.
            or not 0. < args.work_tolerance <= .10 or not 0. <= args.center_original_work < np.inf
            or not 0. <= args.force_closure_weight < np.inf or not 0. <= args.section_transfer_weight < np.inf
            or not 0. <= args.retain_sheet_rate_fraction <= 1. or not 0. <= args.anchored_port_weight < np.inf
            or not 0. <= args.rack_transfer_weight < np.inf or not 0. < args.rack_fore_aft_emphasis < np.inf
            or not 0. <= args.rack_support_weight < np.inf or not 0. <= args.support_impedance_weight < np.inf):
        parser.error('Invalid route search limits')
    if bool(args.rack_manifest) != bool(args.rack_transfer_weight):
        parser.error('Rack transfer fitting requires the declared manifest and a positive weight')
    if args.rack_rail_ports and not args.rack_manifest:
        parser.error('Longitudinal cross work requires the declared rack loads')
    if args.rack_lateral_rail_loads and not args.rack_rail_ports:
        parser.error('Lateral rail loads require measured rack rail ports')
    if args.rack_lower_pivot_loads and not args.rack_manifest:
        parser.error('Lower-pivot cross work requires the declared rack loads')
    if args.rack_support_weight and not args.rack_manifest:
        parser.error('Rack support reactions require the declared rack loads')
    if args.rack_attainable_work and not args.rack_manifest:
        parser.error('A feasible rack work target requires the declared rack loads')
    if args.fit_rack_fasteners and (not args.rack_manifest or not args.condense_fasteners):
        parser.error('Rack fastener fitting requires the declared rack loads and passive condensation')
    if args.condense_fasteners and args.force_closure_weight:
        parser.error('Measured force closure requires the full static coordinate roster')
    if args.section_receipt and not args.section_transfer_weight:
        parser.error('A section receipt requires positive section-transfer weight')
    load = lambda path: json.loads(path.read_bytes())
    original_path = args.original / 'reference.json'
    source = checksum(args.archive)
    spec, recipe, seed, library = map(load, (original_path, args.recipe, args.seed, args.library))
    if (not source == spec['archive_sha256'] == recipe['archive_sha256'] == seed['archive_sha256']
            == library['archive_sha256']
            or checksum(args.recipe) != seed['prototype_sha256']
            or checksum(args.audit) != recipe['audit_sha256']
            or checksum(args.seed) != library['fit_sha256'] or checksum(args.recipe) != library['recipe_sha256']
            or checksum(original_path) != library['original_fixture_sha256']
            or checksum(args.interface) != recipe['connected_block']['interface_sha256']
            or set(recipe['points']) != set(recipe['added_mass_kg']) or seed['mass_floor_crossings']):
        raise ValueError('The route library does not match the original-only candidate and interface')
    sealed = archive_part(args.archive, 'mochi_pickup_test')
    controlled, damping = damping_control(sealed)
    if damping != seed['damping_control'] or seed.get('frame_damping_changes'):
        raise ValueError('The route library requires the sealed damping settings')
    stock = load(args.original / 'fixture.jbeam')['cad_welded_mochi']
    frame, _ = reconstruct(stock, recipe, seed)
    full, _ = reconstruct(controlled, recipe, seed)
    full_static, chassis = matrix(frame)
    K = full_static
    rack_forces = None
    rack_receipt = None
    if args.rack_manifest:
        if checksum(args.rack_manifest) != spec['manifest_sha256']:
            raise ValueError('Rack transfer requires the original fixture manifest')
        rack_forces, rack_fixture, rack_stages, rack_receipt = declared_rack_loads(
            sealed, load(args.rack_manifest), spec, chassis)
        rack_receipt.update(manifest_sha256=spec['manifest_sha256'], fore_aft_emphasis=args.rack_fore_aft_emphasis)
        if args.rack_rail_ports:
            rail = load(args.rack_rail_ports)
            if (rail['archive_sha256'] != source or rail['manifest_sha256'] != spec['manifest_sha256']
                    or rail['original_fixture_sha256'] != checksum(original_path)):
                raise ValueError('The measured rail ports differ from the original rack fixture')
            locations = {n: np.asarray(row['position']) for n, row in node_table(sealed).items()}
            rack_forces, rack_fixture, components = add_longitudinal_rail_loads(
                rack_forces, rack_fixture, rack_stages, chassis, locations, rail,
                include_lateral=args.rack_lateral_rail_loads)
            rack_receipt.update(components=components, rail_ports_sha256=checksum(args.rack_rail_ports),
                                lateral_rail_loads=args.rack_lateral_rail_loads)
        if args.rack_lower_pivot_loads:
            rack_forces, rack_stages, components = add_lower_pivot_loads(
                rack_forces, rack_fixture, rack_stages, chassis, rack_receipt['components'])
            rack_receipt.update(components=components, lower_pivot_loads=True)
    step, order = step_matrix(full)
    old_nodes = node_table(sealed)
    nodes = node_table(full)
    new_points = set(recipe['points'])
    if (new_points.intersection(old_nodes) or not new_points <= set(chassis)
            or any(nodes[n]['options'].get('collision') or nodes[n]['options'].get('selfCollision')
                   or recipe['added_mass_kg'][n] < .05 for n in new_points)):
        raise ValueError('The prototype station roster does not preserve the sealed frame and mass floors')
    positions = {n: np.asarray(row['position']) for n, row in nodes.items()}
    points = {n: positions[n] for n in chassis}
    all_old = {link_key(row): row['rate'] for row in seed['rates']}
    condensed = None
    lift = None
    names = chassis
    if args.condense_fasteners:
        retained_rack_fasteners = {n for n in rack_receipt['rack_nodes'] if '__mount_fastener_' in n} if args.fit_rack_fasteners else set()
        retain = np.array(['__mount_fastener_' not in n or n in retained_rack_fasteners for n in chassis])
        if rack_receipt is not None:
            rack_receipt['adjustable_fastener_nodes'] = sorted(retained_rack_fasteners)
        if args.section_transfer_weight or rack_forces is not None:
            K, condensed, lift = condense_unloaded(K, chassis, retain, return_lift=True, load_cases=rack_forces)
        else:
            K, condensed = condense_unloaded(K, chassis, retain)
        names = condensed.pop('active_names')
        important = set(spec['supports'])
        important.update(n for r in spec['test_cases'] for n in r['sites'])
        important.update(n for s in spec['levels'] for n in s['forces'])
        if not important <= set(names):
            raise ValueError('An original fixture load, observation or support is on a passive coordinate')
    active_names = set(names)
    old = {k: rate for k, rate in all_old.items() if set(k[1]) <= active_names}
    if any(('axial', tuple(pair)) in old for pair in recipe.get('protected_rack_links', ())):
        raise ValueError('The original seed permits changes to a protected rack link')
    new = {link_key(row): row for row in library['candidates']}
    if len(new) != len(library['candidates']) or set(all_old).intersection(new):
        raise ValueError('Duplicate library or installed rate row')
    if any(not set(ends) <= active_names for _, ends in new):
        raise ValueError('An eligible library row attaches to a condensed passive coordinate')
    keys = [*old, *new]
    old_count = len(old)
    mass = np.array([nodes[n]['options']['nodeWeight'] for n in chassis])
    sealed_mass = np.array([old_nodes[n]['options']['nodeWeight'] if n in old_nodes else 0. for n in chassis])
    floor = np.array([recipe['added_mass_kg'][n] if n in new_points
                      else min(old_nodes[n]['options']['nodeWeight'],
                               .30 if old_nodes[n]['options'].get('collision') else .05) for n in chassis])
    xyz = np.array([points[n] for n in chassis])
    if np.max(abs(moments(xyz) @ (mass - sealed_mass))) > 1.e-7 or np.any(mass < floor - 1.e-9):
        raise ValueError('Seed does not obey sealed mass moments and native floors')
    B = spring_columns(keys, points, names)
    H = spring_columns(keys, positions, order).multiply(
        np.repeat([DT * nodes[n]['options']['nodeWeight']**-.5 for n in order], 3)[:, None])
    capacity = 1. / np.asarray(H.power(2).sum(axis=0)).ravel()
    existing_group = grouped_pairs(list(old), positions)
    incoming_group = grouped_pairs(list(new), positions)
    shift = int(existing_group.max()) + 1
    group = np.r_[existing_group, shift + incoming_group]
    scales = np.full(shift, np.inf)
    initial = np.array(list(old.values()))
    np.minimum.at(scales, existing_group, capacity[:old_count] / initial)
    delta = np.r_[initial * scales[existing_group], capacity[old_count:]]
    lower = np.r_[-.98 / scales, np.zeros(int(incoming_group.max()) + 1)]
    rate_target_receipt = None
    targeted = None
    if args.rate_targets:
        target = load(args.rate_targets)
        if (target['seed_sha256'] != checksum(args.seed) or target['recipe_sha256'] != checksum(args.recipe)
                or target['original_fixture_sha256'] != checksum(original_path)
                or not 0. < target['weight'] < np.inf):
            raise ValueError('The directional rate targets do not match the frozen original inputs')
        lookup = {key: i for i, key in enumerate(old)}
        target_keys = [link_key(row) for row in target['rows']]
        gains = np.array([row['increase'] for row in target['rows']])
        if (not target_keys or len(set(target_keys)) != len(target_keys) or not set(target_keys) <= lookup.keys()
                or np.any(~np.isfinite(gains)) or np.any(gains <= 0.)):
            raise ValueError('Rate targets require distinct existing rows and positive increments')
        ids = np.array([lookup[key] for key in target_keys], dtype=int)
        targeted = (group[ids], delta[ids] / gains, target['weight'])
        rate_target_receipt = dict(sha256=checksum(args.rate_targets), rows=target['rows'], weight=target['weight'])
    if args.retain_sheet_rate_fraction:
        sheet = recipe.get('sheet_path_prototype', {})
        retained = {(kind, tuple(ends)) for family in ('diagonals', 'support_links')
                    for kind, ends in sheet.get(family, ())}
        if not retained or not retained <= old.keys():
            raise ValueError('The funded sheet paths do not match the adjustable native rates')
        groups = np.unique([g for key, g in zip(old, existing_group) if key in retained])
        lower[groups] = np.maximum(lower[groups], (args.retain_sheet_rate_fraction - 1.) / scales[groups])
    free, loads, _, _ = measured_interface(args.interface, K, points, chassis, source,
                                            checksum(original_path), seed['cad_interface_reference_fit_sha256'],
                                            .03, preserve_order=True, active_names=names if condensed else None)
    training, desired, limits, work = work_training(args.original, spec, args.audit, args.calibration, names)
    force_target = None
    if args.force_closure_weight:
        cad = cad_frame(args.audit, args.calibration, spec['welded_components'])
        force_target = interface_force_target(full, cad, points, names, free, loads)
    section = None
    receipt = None
    if args.section_transfer_weight or args.anchored_port_weight or rack_forces is not None or args.support_impedance_weight:
        cad = cad_frame(args.audit, args.calibration, spec['welded_components'],
                        panel_observer=CadPanelSections.attach if args.section_transfer_weight else None)
    if args.section_transfer_weight:
        U_cad, F_cad = cad_fixture(cad, spec, training[-1])
        tubes = cad_tube_operator(cad)
        components = cad['section_panels']
        from_cad, cad_balance = cut_balance(tubes + components.sheet + components.weld,
                                            U_cad, F_cad, cad['positions'], 6)
        native, precompressed = native_operator(frame, points, chassis)
        if precompressed.intersection(keys):
            raise ValueError('A free sectional rate uses a precompressed tangent')
        raw_free, raw_force, *_ = fixtures(spec | {'levels': training[-1]}, chassis)
        raw_U = np.zeros_like(raw_force)
        raw_U[raw_free] = splu(full_static[raw_free][:, raw_free].tocsc()).solve(raw_force[raw_free])
        from_native, native_balance = cut_balance(native, raw_U, full_static @ raw_U, xyz, 3)
        reduced = native @ lift if lift is not None else native
        flux, _ = native_flux(keys, points, names, B)
        section = SectionTransfer(reduced, flux, from_cad, training[0], B, group, delta)
        receipt = dict(cuts_m=FRONT_BAY_CUTS_M, branches=BRANCHES, cases=[r['id'] for r in training[-1]],
                       cad=from_cad.tolist(), initial_native=from_native.tolist(),
                       cad_components={key: (operator @ U_cad).reshape(from_cad.shape).tolist()
                                       for key, operator in (('tubes', tubes), ('sheet_facets', components.sheet),
                                                             ('weld_transport', components.weld))},
                       static_equilibrium_error={'cad': cad_balance, 'native': native_balance},
                       original_fixture_sha256=checksum(original_path), source_archive_sha256=source,
                       component_order=['Fx_N', 'Fy_N', 'Fz_N', 'Mx_Nm', 'My_Nm', 'Mz_Nm'])
    attachment_basis = None
    attachment_receipt = None
    if args.anchored_port_weight:
        original_free = training[0]
        attachment_basis, attachment_receipt = original_attachment_loads(cad, spec, names, original_free)

        def attachment_score(tangent):
            factor = splu(tangent[original_free][:, original_free].tocsc())
            return attachment_work(factor, attachment_basis, B[original_free])

        start_error, _, start_eigenvalue = attachment_score(K)
        attachment_receipt.update(initial_loss=start_error, initial_native_to_cad=start_eigenvalue.tolist())
        print('Original anchored attachment work loss', start_error, 'eigenvalue range',
              start_eigenvalue[0], start_eigenvalue[-1], flush=True)
    rack = None
    support = None
    if rack_forces is not None:
        rack_target = rack_cad_work(cad, rack_fixture, rack_stages)
        fit_target = rack_target
        if args.rack_attainable_work:
            fit_target, bound = attainable_rack_work(full, chassis, rack_forces, spec, rack_target)
            rack_receipt.update(calibration_work_target=fit_target.tolist(), attainable_bound=bound)
        rack_free = training[0]
        rack_load = rack_forces if lift is None else lift.T @ rack_forces
        rack_offset = np.zeros_like(rack_target) if condensed is None else np.asarray(condensed['passive_load_work_offset'])
        rack = RackTransfer(rack_load[rack_free], fit_target, rack_offset, args.rack_fore_aft_emphasis,
                            pivot_loads=args.rack_lower_pivot_loads)
        full_rack_free = fixtures(spec, chassis)[0]

        def rack_score(tangent):
            factor = splu(tangent[rack_free][:, rack_free].tocsc())
            return rack.evaluate(factor, B[rack_free])

        def check_rack_work(full_tangent, observed):
            factor = splu(full_tangent[full_rack_free][:, full_rack_free].tocsc())
            normalized = rack_forces[full_rack_free] / rack.scale
            exact = normalized.T @ factor.solve(normalized)
            if not np.allclose(exact, observed, rtol=1.e-7, atol=1.e-8):
                raise ValueError('Reduced rack work disagrees with the uncondensed fixture')
            return float(np.max(abs(exact - observed)))

        rack_initial, _, initial_work = rack_score(K)
        rack_receipt.update(initial_loss=rack_initial, initial_work=initial_work.tolist(),
                            cad_work=rack_target.tolist(), initial_replay_difference=check_rack_work(full_static, initial_work))
        ratio_to_cad = np.diag(fit_target) / np.diag(rack_target)
        print('Declared rack loss', rack_initial, 'initial native / CAD', initial_work.diagonal() * ratio_to_cad, flush=True)
    if args.rack_support_weight:
        rack_pins = np.array([3 * names.index(n) + axis for n in spec['supports'] for axis in range(3)])
        full_rack_pins = np.array([3 * chassis.index(n) + axis for n in spec['supports'] for axis in range(3)])
        expected_reactions = rack_cad_reactions(cad, rack_fixture, rack_stages)
        support = RackSupportTransfer(rack_load, expected_reactions, rack_free, rack_pins)

        def support_score(tangent, full_tangent):
            factor = splu(tangent[rack_free][:, rack_free].tocsc())
            loss, _, observed = support.evaluate(tangent, factor, B)
            exact_solve = splu(full_tangent[full_rack_free][:, full_rack_free].tocsc())
            exact = full_tangent[full_rack_pins][:, full_rack_free] @ exact_solve.solve(rack_forces[full_rack_free])
            exact -= rack_forces[full_rack_pins]
            if not np.allclose(exact, observed, rtol=1.e-7, atol=1.e-6):
                raise ValueError('Reduced rack reactions differ from the uncondensed support forces')
            return loss, observed.tolist()

        loss, observed = support_score(K, full_static)
        rack_receipt['support_reactions'] = dict(weight=args.rack_support_weight, initial_loss=loss,
                                                initial_reaction_n=observed, cad_reaction_n=expected_reactions.tolist())
        print('Declared rack support reaction loss', loss, flush=True)
    impedance = None
    impedance_receipt = None
    if args.support_impedance_weight:
        basis, stiffness, impedance_receipt = original_support_target(cad, full, chassis, spec)
        pin_free, pin_fixed = support_coordinates(spec, names)
        exact_free, exact_fixed = support_coordinates(spec, chassis)
        impedance = SupportImpedance(basis, stiffness, pin_free, pin_fixed)
        cad_stiffness = np.asarray(impedance_receipt['cad'])

        def impedance_score(tangent, full_tangent):
            factor = splu(tangent[pin_free][:, pin_free].tocsc())
            loss, _, observed = impedance.evaluate(tangent, factor, B)
            exact_factor = splu(full_tangent[exact_free][:, exact_free].tocsc())
            exact, _ = support_work(full_tangent, exact_factor, exact_free, exact_fixed, impedance.basis)
            if not np.allclose(exact, observed, rtol=1.e-7, atol=1.e-8):
                raise ValueError('Reduced support impedance differs from the uncondensed response')
            root = np.linalg.cholesky(stiffness)
            physical_work = root @ exact @ root.T
            return loss, eigh(physical_work, cad_stiffness, eigvals_only=True).tolist()

        loss, modes = impedance_score(K, full_static)
        impedance_receipt.update(initial_loss=loss, initial_native_to_cad=modes)
        print('Original support impedance loss', loss, 'native / CAD', modes, flush=True)
    fit_type = WeakDepthFit if args.prioritize_soft_depth else TransferFit
    response = fit_type(K, B, H.multiply(np.sqrt(delta)), step, group, delta, lower,
                        training, desired, limits, work, free, loads, True,
                        force_target=force_target, force_weight=args.force_closure_weight,
                        primary_modes=7, primary_weight=args.primary_weight,
                        training_work_tolerance=args.work_tolerance,
                        section_transfer=section, section_weight=args.section_transfer_weight,
                        attachment_basis=attachment_basis, attachment_weight=args.anchored_port_weight,
                        rack_transfer=rack, rack_weight=args.rack_transfer_weight,
                        support_transfer=support, support_weight=args.rack_support_weight,
                        support_impedance=impedance, impedance_weight=args.support_impedance_weight)
    design = JointDepthFit(response, order, chassis, mass, floor, xyz, args.transfer_kg,
                           centering=args.center_original_work, rate_targets=targeted)
    if section is not None:
        free_rows, applied, _, _ = training

        def sectional_score(K, x):
            factor = splu(K[free_rows][:, free_rows].tocsc())
            return section.objective(factor, factor.solve(applied[free_rows]), x)

        start = np.zeros(len(lower))
        initial_section, slope = sectional_score(K, start)
        tested = np.argsort(abs(slope))[-3:]
        comparisons = []
        for i in tested:
            perturbation = start.copy()
            perturbation[i] = 1.e-7
            forward = sectional_score(response.changed(perturbation), perturbation)[0]
            back = sectional_score(response.changed(-perturbation), -perturbation)[0]
            observed = (forward - back) / (2. * perturbation[i])
            comparisons.append(dict(rate_group=int(i), adjoint=float(slope[i]), difference=float(observed)))
            if not np.isclose(slope[i], observed, rtol=3.e-3, atol=1.e-7):
                raise ValueError('The cut-wrench gradient disagrees with a centered difference')
        receipt.update(initial_loss=float(initial_section), gradient_checks=comparisons)
        print('Original section loss', initial_section, 'equilibrium residuals', cad_balance, native_balance, flush=True)
    print('Pricing original-only routes', len(new), 'existing eligible rates', len(old), flush=True)
    x, fitted_mass, history = design.search(args.iterations)
    x, prune = compact_solution(design, x, fitted_mass / mass - 1., old_count, group)
    if attachment_basis is not None:
        attachment_loss, _, attachment_eigenvalue = attachment_score(response.changed(x))
        attachment_receipt.update(fitted_loss=attachment_loss, fitted_native_to_cad=attachment_eigenvalue.tolist())
        print('Fitted anchored attachment work loss', attachment_loss, flush=True)
    value = np.r_[initial, np.zeros(len(new))] + delta * x[group]
    if np.any(value[:old_count] <= 0.) or np.any(value[old_count:] < 0.):
        raise ValueError('Pricing produced a negative or zero retained native rate')
    if rate_target_receipt is not None:
        rate_target_receipt.update(initial_rate=initial[ids].tolist(), fitted_rate=value[ids].tolist())
    selected = [new[key] for key, v in zip(keys[old_count:], value[old_count:]) if v > 0.]
    all_old.update(zip(keys[:old_count], map(float, value[:old_count])))
    rates = all_old | {key: float(v) for key, v in zip(keys[old_count:], value[old_count:]) if v > 0.}
    fitted_rows = [dict(kind=kind, nodes=ends, rate=rate) for (kind, ends), rate in rates.items()]
    geometry = dict(recipe, new_rows=recipe['new_rows'] + selected,
                    added_mass_kg={n: float(v) for n, v in zip(chassis, fitted_mass) if n in new_points},
                    mass_changes_kg={n: float(v) for n, v in zip(chassis, fitted_mass - sealed_mass)
                                     if n not in new_points and abs(v) > 1.e-12})
    candidate = dict(seed, rates=fitted_rows)
    candidate.pop('results', None)
    candidate.pop('joint_depth_fit', None)
    if rack is not None or impedance is not None:
        piece, _ = reconstruct(stock, geometry, candidate)
        rack_matrix, exact_names = matrix(piece)
        if exact_names != chassis:
            raise ValueError('Rack transfer replay changed the coordinate roster')
    if rack is not None:
        rack_loss, _, fitted_work = rack_score(response.changed(x))
        rack_receipt.update(fitted_loss=rack_loss, fitted_work=fitted_work.tolist(),
                            fitted_replay_difference=check_rack_work(rack_matrix, fitted_work))
        print('Fitted declared rack loss', rack_loss, 'native / CAD', fitted_work.diagonal() * ratio_to_cad, flush=True)
        if support is not None:
            loss, observed = support_score(response.changed(x), rack_matrix)
            rack_receipt['support_reactions'].update(fitted_loss=loss, fitted_reaction_n=observed)
            print('Fitted rack support reaction loss', loss, flush=True)
    if impedance is not None:
        loss, modes = impedance_score(response.changed(x), rack_matrix)
        impedance_receipt.update(fitted_loss=loss, fitted_native_to_cad=modes)
        print('Fitted support impedance loss', loss, 'native / CAD', modes, flush=True)
    if section is not None:
        piece, _ = reconstruct(stock, geometry, candidate)
        exact, exact_names = matrix(piece)
        if exact_names != chassis:
            raise ValueError('Section transfer replay changed the coordinate roster')
        exact_operator, _ = native_operator(piece, points, chassis)
        exact_U = np.zeros_like(raw_force)
        exact_U[raw_free] = splu(exact[raw_free][:, raw_free].tocsc()).solve(raw_force[raw_free])
        actual, balance = cut_balance(exact_operator, exact_U, exact @ exact_U, xyz, 3)
        section_loss, _ = sectional_score(response.changed(x), x)
        contrast_error = (section.contrast(actual).reshape(section.target.shape) / section.normalizer
                          - section.target)
        exact_loss = float(.5 * np.mean(contrast_error**2))
        if abs(exact_loss - section_loss) > 1.e-8:
            raise ValueError('Section transfer differs after exact native reconstruction')
        receipt.update(fitted_native=actual.tolist(), fitted_loss=exact_loss, fitted_equilibrium_error=balance)
        print('Reconstructed section loss', exact_loss, flush=True)
    rebuilt, _ = reconstruct(controlled, geometry, candidate)
    matrix_full, names_full = step_matrix(rebuilt)
    k6 = float(largest(matrix_full, 6)[0][-1])
    k1 = float(largest(matrix_full, 1)[0][-1])
    if names_full != order or max(k1, k6) > STEP_LIMIT or abs(k6 - prune[-1]['step']) > 2.e-8:
        raise ValueError('Compact route assembly disagrees with the exact timestep')
    if checksum(args.archive) != source:
        raise ValueError('The sealed archive changed during the original-only search')
    args.output_recipe.write_text(json.dumps(geometry, indent=2, allow_nan=False), encoding='utf-8')
    candidate.update(prototype_sha256=checksum(args.output_recipe), assembled_step=k6,
                     route_pricing_fit=dict(history=history, pruning=prune, library_sha256=checksum(args.library),
                                            source_fit_sha256=checksum(args.seed), source_recipe_sha256=checksum(args.recipe),
                                            original_fixture_sha256=checksum(original_path),
                                            original_only=True, transfer_budget_kg=args.transfer_kg,
                                            primary_weight=args.primary_weight, work_tolerance=args.work_tolerance,
                                            center_original_work=args.center_original_work,
                                            prioritizes_soft_depth=args.prioritize_soft_depth,
                                            force_closure_weight=args.force_closure_weight,
                                            section_transfer_weight=args.section_transfer_weight,
                                            retained_sheet_rate_fraction=args.retain_sheet_rate_fraction,
                                            anchored_port_weight=args.anchored_port_weight,
                                            anchored_port_work=attachment_receipt,
                                            rack_transfer_weight=args.rack_transfer_weight,
                                            declared_rack_work=rack_receipt,
                                            support_impedance_weight=args.support_impedance_weight,
                                            original_support_impedance=impedance_receipt,
                                            targeted_native_rates=rate_target_receipt,
                                            passive_condensation=condensed,
                                            rejected_proposals=dict(design.rejections),
                                            selected_rows=[[r['kind'], r['nodes']] for r in selected]))
    args.output_seed.write_text(json.dumps(candidate, indent=2, allow_nan=False), encoding='utf-8')
    if args.section_receipt:
        receipt.update(frozen_fit_sha256=checksum(args.output_seed), frozen_recipe_sha256=checksum(args.output_recipe))
        args.section_receipt.write_text(json.dumps(receipt, indent=2, allow_nan=False), encoding='utf-8')
    print('Compact library rows', len(selected), 'exact assembled step', k6, flush=True)


if __name__ == '__main__':
    main()
