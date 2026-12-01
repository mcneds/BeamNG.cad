"""Jointly fit native spring rates and their supporting chassis masses."""
import argparse
import json
from pathlib import Path
from collections import Counter

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, diags, eye, hstack, vstack

from distributed_rail_fit import (
    archive_part, damping_control, fixtures, largest, read_cad_scores, spring_columns, step_matrix,
)
from fit_cross_section_vehicle import grouped_pairs
from frame_harness.build import node_table
from frame_port_compare import relative
from front_bay_modal_routes import reconstruct
from front_bay_transfer_refine import TransferFit, measured_interface
from rail_cross_sections import matrix
from rail_fixture_mass_bound import moments
from rail_span_screen import DT, PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION, STEP_LIMIT
from run import checksum


def work_training(original, spec, audit, calibration, names):
    expected = read_cad_scores(original, spec, audit, calibration)
    training = fixtures(spec | {'levels': [r for r in spec['levels'] if r['id'].endswith('+1')]}, names)
    tests = {r['id']: r for r in spec['test_cases']}
    rack = tests['rack_lateral']['sites']
    pivots = sorted({n for key, test in tests.items() if not key.startswith('rack_') for n in test['sites']})
    field = np.array([relative(expected[r['id']], tests[r['id'].rsplit('_', 1)[0]], rack, pivots)
                      for r in training[-1]])
    work = np.array([sum(np.dot(f, expected[r['id']][n]) for n, f in r['forces'].items()) / 1000.
                     for r in training[-1]])
    limit = np.maximum(PORT_ERROR_FLOOR_MM, PORT_ERROR_FRACTION * np.linalg.norm(field, axis=1))
    return training, field, limit, work


class JointDepthFit:
    def __init__(self, fit, step_order, chassis, masses, floors, xyz, transfer,
                 design_step=STEP_LIMIT - .00025, centering=0., rate_targets=None):
        self.fit = fit
        self.rates = len(fit.lower)
        self.masses = len(masses)
        self.transfer = transfer
        self.mass = masses
        self.floors = floors / masses - 1.
        self.index = np.array([step_order.index(n) for n in chassis])
        self.cap = design_step
        self.centering = centering
        self.rate_targets = rate_targets
        self.spectral_rows = []
        self.spectral_limits = []
        self.rejections = Counter()

        # Variables are rate deltas, relative mass deltas and their magnitudes,
        # followed by the magnitudes of the latest rate update.
        n, m = self.rates, self.masses
        Z = lambda rows, width: csr_matrix((rows, width))
        M = eye(m, format='csr')
        R = eye(n, format='csr')
        self.mass_rows = vstack([
            hstack((Z(m, n), M, -M, Z(m, n))),
            hstack((Z(m, n), -M, -M, Z(m, n))),
            hstack((Z(1, n + m), csr_matrix(masses.reshape(1, -1)), Z(1, n))),
        ], format='csr')
        self.mass_limits = np.r_[np.zeros(2 * m), 2. * transfer]
        self.moments = moments(xyz) * masses
        self.equal = hstack((Z(10, n), csr_matrix(self.moments), Z(10, m + n)), format='csr')
        self.rate_rows = vstack([
            hstack((R, Z(n, 2 * m), -R)),
            hstack((-R, Z(n, 2 * m), -R)),
            hstack((Z(1, n + 2 * m), csr_matrix(np.ones((1, n))))),
        ], format='csr')

    def spectrum(self, x, mass, add_cuts=True):
        assembly = self.fit.step + self.fit.H.multiply(x[self.fit.group]) @ self.fit.H.T
        inverse = np.ones(assembly.shape[0] // 3)
        inverse[self.index] = 1. / np.sqrt(1. + mass)
        inv = np.repeat(inverse, 3)
        normalized = assembly.multiply(inv[:, None]).multiply(inv[None, :]).tocsc()
        values, modes = largest(normalized, 6)
        if add_cuts:
            # The Rayleigh constraints are affine in rates and physical masses.
            for v in modes[:, values > self.cap - .024].T * inv:
                strain = np.bincount(self.fit.group, weights=(self.fit.H.T @ v)**2, minlength=self.rates)
                point = np.sum(v.reshape(-1, 3)**2, axis=1)[self.index]
                row = csr_matrix(np.r_[strain, -self.cap * point, np.zeros(self.masses + self.rates)])
                limit = float(self.cap * (v @ v) - v @ (self.fit.step @ v))
                self.spectral_rows.append(row)
                self.spectral_limits.append(limit)
        return float(values[-1])

    def proposal(self, x, mass, grad, value, derivative, trust):
        n, m = self.rates, self.masses
        original = hstack((csr_matrix(derivative), csr_matrix((len(value), 2 * m + n))))
        bounds = list(zip(np.maximum(self.fit.lower, x - .09 * trust), np.minimum(1., x + .09 * trust)))
        reach = np.minimum(.12, .20 / self.mass) * trust
        bounds.extend(zip(np.maximum(self.floors, mass - reach), mass + reach))
        bounds.extend([(0., None)] * (m + n))
        steps = np.r_[x, -x, 1.10 * trust]
        objective = np.r_[grad / max(np.linalg.norm(grad, np.inf), 1.e-12),
                          np.zeros(m), self.mass * 1.e-4, np.full(n, .00005)]
        solved = linprog(objective,
                         A_ub=vstack([self.mass_rows, self.rate_rows, original, *self.spectral_rows], format='csc'),
                         b_ub=np.r_[self.mass_limits, steps, 1. - 1.e-7 - value + derivative @ x,
                                    self.spectral_limits],
                         A_eq=self.equal, b_eq=np.zeros(10), bounds=bounds, method='highs-ipm',
                         options={'time_limit': 20., 'primal_feasibility_tolerance': 1.e-9})
        if solved.status in (1, 2):
            self.rejections['linear_time_limit' if solved.status == 1 else 'linear_infeasible'] += 1
            return None
        if not solved.success:
            raise ValueError('Joint rate and mass proposal failed: ' + solved.message)
        # Near-zero springs can have normalized lower bounds below the LP's
        # absolute tolerance. Apply the exact box before testing either gate.
        return np.clip(solved.x[:n], self.fit.lower, 1.), solved.x[n:n + m]

    def search(self, iterations):
        x = np.zeros(self.rates)
        mass = np.zeros(self.masses)
        K = self.fit.K
        peak = self.spectrum(x, mass)
        margin = self.fit.original(K)
        if peak > self.cap or margin > 1. + 1.e-8:
            raise ValueError(f'Joint fit requires a feasible original seed (step {peak:.7f}, original {margin:.7f})')
        loss, grad, work = self.objective(K, x)
        history = [dict(loss=float(loss), step=peak, original_margin=margin, transfer_kg=0.,
                        interface_work=work.tolist())]
        trust = 1.
        for i in range(iterations):
            value, J = self.fit.original_jacobian(K, x)
            proposal = self.proposal(x, mass, grad, value, J, trust)
            if proposal is not None:
                ahead, moved = proposal
                for fraction in (1., .5, .25, .125, .0625, .03125):
                    trial_x = x + fraction * (ahead - x)
                    trial_mass = mass + fraction * (moved - mass)
                    step = self.spectrum(trial_x, trial_mass)
                    if step > self.cap:
                        self.rejections['assembled_step'] += 1
                        continue
                    tangent = self.fit.changed(trial_x)
                    error = self.fit.original(tangent)
                    if error > 1.:
                        self.rejections['original_fixture'] += 1
                        continue
                    trial_loss, slope, work = self.objective(tangent, trial_x)
                    if trial_loss >= loss - 1.e-10:
                        self.rejections['objective'] += 1
                        continue
                    x, mass, K, loss, grad = trial_x, trial_mass, tangent, trial_loss, slope
                    shift = float(.5 * np.sum(abs(mass * self.mass)))
                    history.append(dict(iteration=i, loss=float(loss), step=step, original_margin=error,
                                        transfer_kg=shift, interface_work=work.tolist()))
                    print(f'Accepted {i}: loss {loss:.6f}, step {step:.7f}, original {error:.7f}, mass {shift:.5f} kg',
                          flush=True)
                    trust = min(2., trust * 1.16)
                    break
                else:
                    trust *= .55
            else:
                trust *= .55
            if trust < .001:
                break
        physical = self.mass * (1. + mass)
        if (np.max(abs(self.moments @ mass)) > 1.e-7 or np.any(mass < self.floors - 1.e-9)
                or .5 * np.sum(abs(mass * self.mass)) > self.transfer + 1.e-8):
            raise ValueError('Joint fit violates chassis mass moments or floors')
        print('Rejected proposals', dict(self.rejections), flush=True)
        return x, physical, history

    def objective(self, K, x):
        loss, gradient, work = self.fit.transfer(K, x)
        if self.centering:
            value, derivative = self.fit.original_jacobian(K, x)
            stages = len(self.fit.work)
            error = value[stages:2 * stages]
            loss += .5 * self.centering * np.mean(error**2)
            gradient += self.centering * (error @ derivative[stages:2 * stages]) / stages
        if self.rate_targets is not None:
            groups, conversion, weight = self.rate_targets
            remaining = np.maximum(0., 1. - conversion * x[groups])
            loss += .5 * weight * np.mean(remaining**2)
            np.add.at(gradient, groups, -weight * conversion * remaining / len(groups))
        return loss, gradient, work


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('original', 'archive', 'audit', 'calibration', 'interface', 'recipe', 'seed',
                  'output_recipe', 'output_seed'):
        parser.add_argument(field, type=Path)
    parser.add_argument('--iterations', type=int, default=70)
    parser.add_argument('--transfer-kg', type=float, default=1.)
    parser.add_argument('--work-tolerance', type=float, default=.075)
    parser.add_argument('--primary-weight', type=float, default=.90)
    parser.add_argument('--axial-only', action='store_true')
    parser.add_argument('--design-step', type=float, default=STEP_LIMIT - .00025)
    parser.add_argument('--center-original-work', type=float, default=0.)
    parser.add_argument('--retain-library-rate-fraction', type=float, default=0.,
                        help='Retain this fraction of seed rates on the added long axial paths')
    a = parser.parse_args()
    if (a.iterations < 1 or not 0. <= a.transfer_kg < np.inf or not 0. < a.work_tolerance <= .10
            or not 0. < a.primary_weight <= 1. or not 0. < a.design_step <= STEP_LIMIT
            or not 0. <= a.center_original_work < np.inf or not 0. <= a.retain_library_rate_fraction <= 1.):
        parser.error('Invalid joint fit limits')
    load = lambda p: json.loads(p.read_bytes())
    original_path = a.original / 'reference.json'
    spec, recipe, seed = map(load, (original_path, a.recipe, a.seed))
    source = checksum(a.archive)
    interface_digest = checksum(a.interface)
    if (not spec['archive_sha256'] == recipe['archive_sha256'] == seed['archive_sha256'] == source
            or checksum(a.recipe) != seed['prototype_sha256'] or checksum(a.audit) != recipe['audit_sha256']
            or recipe['points'] or recipe['added_mass_kg'] or seed['mass_floor_crossings']
            or interface_digest != recipe['connected_block']['interface_sha256']):
        raise ValueError('Joint fit inputs differ from the guarded graph or interface')
    sealed = archive_part(a.archive, 'mochi_pickup_test')
    controlled, damping = damping_control(sealed)
    if damping != seed['damping_control'] or seed.get('frame_damping_changes'):
        raise ValueError('Joint fit requires the guarded damping policy')
    raw = load(a.original / 'fixture.jbeam')['cad_welded_mochi']
    part, _ = reconstruct(raw, recipe, seed)
    whole, _ = reconstruct(controlled, recipe, seed)
    K, names = matrix(part)
    points = {n: np.asarray(v['position']) for n, v in node_table(part).items()}
    step, step_order = step_matrix(whole)
    physical = node_table(whole)
    original = node_table(sealed)
    seed_rates = {(r['kind'], tuple(r['nodes'])): r['rate'] for r in seed['rates']}
    keys = [key for key in seed_rates if not a.axial_only or key[0] == 'axial']
    rates = np.array([seed_rates[key] for key in keys])
    normalized = spring_columns(keys, {n: np.asarray(v['position']) for n, v in physical.items()}, step_order)
    normalized = normalized.multiply(np.repeat([DT * physical[n]['options']['nodeWeight']**-.5
                                                  for n in step_order], 3)[:, None])
    cap = 1. / np.asarray(normalized.power(2).sum(axis=0)).ravel()
    groups = grouped_pairs(keys, {n: np.asarray(v['position']) for n, v in physical.items()})
    scale = np.full(int(groups.max()) + 1, np.inf)
    np.minimum.at(scale, groups, cap / rates)
    delta = rates * scale[groups]
    lower = -.98 / scale
    if a.retain_library_rate_fraction:
        library = {(row['kind'], tuple(row['nodes'])) for row in recipe['new_rows']
                   if 'original_lower_gate_sensitivity' in row}
        if not library:
            raise ValueError('The graph has no measured axial library to retain')
        keep = np.unique(np.asarray([g for k, g in zip(keys, groups) if k in library], dtype=int))
        lower[keep] = np.maximum(lower[keep], (a.retain_library_rate_fraction - 1.) / scale[keep])
    base = np.array([original[n]['options']['nodeWeight'] for n in names])
    masses = np.array([physical[n]['options']['nodeWeight'] for n in names])
    floors = np.minimum(base, [.30 if original[n]['options'].get('collision') else .05 for n in names])
    xyz = np.array([points[n] for n in names])
    if np.max(abs(moments(xyz) @ (masses - base))) > 1.e-7 or np.any(masses < floors - 1.e-9):
        raise ValueError('Joint fit seed contradicts the guarded chassis mass policy')
    free, loads, _, _ = measured_interface(a.interface, K, points, names, source,
                                            checksum(original_path), seed['cad_interface_reference_fit_sha256'],
                                            .03, preserve_order=True)
    train, field, limit, work = work_training(a.original, spec, a.audit, a.calibration, names)
    fit = TransferFit(K, spring_columns(keys, points, names), normalized.multiply(np.sqrt(delta)), step,
                      groups, delta, lower, train, field, limit, work, free, loads, True,
                      primary_modes=7, primary_weight=a.primary_weight, training_work_tolerance=a.work_tolerance)
    joint = JointDepthFit(fit, step_order, names, masses, floors, xyz, a.transfer_kg,
                          a.design_step, a.center_original_work)
    x, combined_mass, history = joint.search(a.iterations)
    final_rates = rates + delta * x[groups]
    if np.any(final_rates <= 0.):
        raise ValueError('Joint fit violates the positive spring-rate floor')
    seed_rates.update(zip(keys, map(float, final_rates)))
    out = dict(recipe, mass_changes_kg={n: float(v) for n, v in zip(names, combined_mass - base) if abs(v) > 1.e-12})
    output = dict(seed, rates=[dict(kind=k, nodes=ends, rate=v) for (k, ends), v in seed_rates.items()])
    output.pop('results', None)
    rebuilt, _ = reconstruct(controlled, out, output)
    recovered, order = step_matrix(rebuilt)
    k6 = float(largest(recovered, 6)[0][-1])
    k1 = float(largest(recovered, 1)[0][-1])
    if (order != step_order or max(k1, k6) > STEP_LIMIT or abs(k6 - history[-1]['step']) > 2.e-8
            or checksum(a.archive) != source):
        raise ValueError('Joint candidate did not replay against the untouched assembly')
    a.output_recipe.write_text(json.dumps(out, indent=2, allow_nan=False), encoding='utf-8')
    output.update(prototype_sha256=checksum(a.output_recipe), assembled_step=k6,
                  joint_depth_fit=dict(history=history, seed_sha256=checksum(a.seed),
                                       recipe_sha256=checksum(a.recipe), original_fixture_sha256=checksum(original_path),
                                       interface_sha256=interface_digest, axial_only=a.axial_only,
                                       transfer_budget_kg=a.transfer_kg, training_work_tolerance=a.work_tolerance,
                                       eligible_rate_rows=len(keys), primary_weight=a.primary_weight,
                                       design_step=a.design_step, center_original_work=a.center_original_work))
    output['joint_depth_fit']['retain_library_rate_fraction'] = a.retain_library_rate_fraction
    output['joint_depth_fit']['rejected_proposals'] = dict(joint.rejections)
    a.output_seed.write_text(json.dumps(output, indent=2, allow_nan=False), encoding='utf-8')


if __name__ == '__main__':
    main()
