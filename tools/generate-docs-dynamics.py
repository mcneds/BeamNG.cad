"""Export synthetic mathematics lessons by calling the production Python methods.

No CAD, native application, vehicle archive or measured tire data is read. The
output is a deliberately small public teaching fixture, not a qualification run.
Run with NumPy, SciPy and Numba installed; the website consumes committed JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for path in ('tools/mochi_campaign', 'beamng.cad/FramePipeline',
             'dependencies/cad-calibration/Vehicle Wizard',
             'dependencies/cad-calibration/Test Harness'):
    sys.path.insert(0, str(ROOT / path))

from dynamics import tire_force, table_forces, simulate, CHANNELS
from suspension_inertia import rigid_kinetic_mass
from vehicle_wizard.kinematics import Mechanism
from prepare import total


class TeachingArm:
    """Explicit mathematical inputs to the supported trailing-arm mechanism."""

    def __init__(self, x=0., y=.6):
        self.data = {'corners': {'RL': {'template': 'trailing_arm', 'links': []}},
                     'parameters': {'travel_m': .12}}
        self.points = {k: np.array(v, float) for k, v in {
            'hinge_inner': [x - .1, y - .6, 0], 'hinge_outer': [x + .1, y - .6, 0],
            'hub': [x, y, 0], 'hub_axis': [x + .1, y, 0],
            'shock_bottom': [x, y - .12, 0], 'shock_top': [x, y - .12, .45],
        }.items()}

    def corner_points(self, _corner):
        return {key: value.copy() for key, value in self.points.items()}


def examples():
    params = np.array([.9, 12., 10.])
    compact = []
    for load in (650., 1000., 1300.):
        for slip in (-.12, 0., .04, .12, .3):
            for angle in (-12., 0., 6., 12.):
                force = tire_force(slip, math.radians(angle), load, params)
                compact.append(dict(normalN=load, slip=slip, angleDeg=angle,
                                    forceN=list(force)))

    # Chosen magnitudes for explaining interpolation. These are not observations
    # and are deliberately NOT produced by characterize.curve or called fit.json.
    slip = np.array([0., .03, .06, .09, .12])
    angle = np.radians([0., 3., 6., 9., 12.])
    longitudinal = np.array([0., .32, .56, .68, .72])
    lateral = np.array([0., .28, .50, .64, .70])
    factors = np.array([[1., .9], [1.1, 1.]])
    table = np.zeros((2, 2, 2, 5, len(slip)))
    for axle in range(2):
        for speed in range(2):
            for load in range(2):
                table[axle, speed, load] = [slip, longitudinal * factors[speed, load],
                                           angle, lateral * factors[speed, load], np.full(5, .28)]
    tabulated = []
    for speed in (2., 3., 4.5, 6., 8.):
        for load in (500., 650., 825., 1000., 1300.):
            for k, a in ((0., 0.), (.045, 4.5), (-.06, 0.), (0., -9.), (.2, 15.)):
                force = table_forces(table, 0, speed, load, k, math.radians(a))
                tabulated.append(dict(speedMps=speed, normalN=load, slip=k, angleDeg=a,
                                      forceN=list(force)))

    arm = Mechanism(TeachingArm(), 'RL')
    solved = []
    for q in (0., .02, .04, .06):
        state, pose = arm.solve(q)
        residual = float(pose['hub'][2] - q)
        solved.append(dict(travelM=q, angleRad=float(state[0]), residualM=residual,
                           hub=pose['hub'].tolist(), springBottom=pose['shock_bottom'].tolist(),
                           springLengthM=float(np.linalg.norm(pose['shock_bottom'] - pose['shock_top']))))
    inertia = np.diag([6 * .6**2 / 12, 0, 6 * .6**2 / 12])
    derivative = np.zeros((4, 4)); derivative[1, 2] = -1 / .6; derivative[2, 1] = 1 / .6
    kinetic = rigid_kinetic_mass(6, [0, .3, 0], inertia, np.eye(4), derivative)
    assembled = total([(6., np.array([0., .3, 0.]), inertia),
                       (2., np.array([0., .6, 0.]), np.zeros((3, 3)))])
    assert abs(kinetic['kinetic_mass_kg'] - 2) < 1e-12
    assert max(abs(row['residualM']) for row in solved) < 1e-10
    return dict(
        kind='synthetic mathematical fixture; no measured tire or vehicle data',
        compact=dict(parameters=dict(mu=.9, kx=12., kyPerRad=10.), samples=compact),
        tabulated=dict(slip=slip.tolist(), angleRad=angle.tolist(),
                       longitudinal=longitudinal.tolist(), lateral=lateral.tolist(),
                       factors=factors.tolist(), samples=tabulated),
        linkage=solved,
        kinetic=kinetic,
        parallelAxis=dict(massKg=assembled[0], centerM=assembled[1].tolist(),
                          inertiaKgM2=assembled[2].tolist()),
    )


def reduced_example():
    """A symmetric, fabricated four-hinge plant passed to the actual integrator."""
    xy = [(x, y) for y in (-1., 1.) for x in (.7, -.7)]
    rod_inertia = np.diag([6 * .6**2 / 12, 0, 6 * .6**2 / 12])
    # A hypothetical uniform 2 kg, 0.28 m radius disk has physical centroidal
    # moments. Keep these in total body moments and in the wheel-hop reduction.
    wheel_spin = .5 * 2 * .28**2
    wheel_inertia = np.diag([wheel_spin, wheel_spin / 2, wheel_spin / 2])
    wheel_hop_kinetic = 6 / 3 + 2 + wheel_spin / .6**2
    components = [(168., np.array([0., 0., .4]), np.diag([50., 70., 90.]))]
    for x, y in xy:
        components.extend([(6., np.array([x, y - .3, 0.]), rod_inertia),
                           (2., np.array([x, y, 0.]), wheel_inertia)])
    mass, center, inertia = total(components)
    properties = np.r_[mass, center, inertia.ravel()]
    hubs = np.array([[x, y, 0.] for x, y in xy])
    balance = np.vstack([np.ones(4), hubs[:, :2].T])
    loads = np.linalg.lstsq(balance, mass * np.r_[1., center[:2]], rcond=None)[0]
    corners = np.array([[*hubs[i], .8, 20000., 1000., (loads[i] - 5) * 9.81 / .8,
                         .45, .08, .08, 600., 5., wheel_hop_kinetic, 5., wheel_spin, wheel_spin] for i in range(4)])
    grid = np.zeros((4, 25, 9, 5))
    for i, (x, y) in enumerate(xy):
        mech = Mechanism(TeachingArm(x, y), 'RL')
        for j, q in enumerate(np.linspace(-.12, .12, 25)):
            _, pose = mech.solve(float(q))
            grid[i, j, :, :] = [*pose['hub'][:2], 0., 0., np.linalg.norm(pose['shock_bottom'] - pose['shock_top'])]
    tire = np.tile([.9, 12., 10., 90000., 150., .18, .025, .275, .28], (2, 1))
    engine = np.array([[0., 15.], [1800., 24.], [3000., 24.], [4000., 0.]])
    # One launch event keeps the lesson within a forward-motion case. Stopping
    # through zero speed requires a separate low-speed tire/contact assessment.
    events = np.array([[0., 0., 0., 1.], [.4, 0., .4, 0.]])
    selected = ['t', 'speed_m_s', 'pitch_deg', 'FL_wheel_travel_mm', 'FL_normal_load_N']
    cols = [CHANNELS.index(name) for name in selected]
    results = []
    steps = []
    change = None
    # Keep the predeclared teaching-fixture limits while reducing the step.
    # They are not the campaign's maneuver-convergence gate.
    limits = np.array([.02, .05, .2, 2.])
    for dt in (.001, .0005, .00025, .000125, .0000625, .00003125):
        out, travel, _ = simulate(properties, corners, grid, engine, tire, events, 0., False,
                                  0, 2., dt, False, np.zeros(6), np.zeros((1, 1, 1, 1, 1)), center)
        if not np.isfinite(out).all() or len(out) != 51 or travel > .12:
            raise ValueError('Synthetic example left its stated domain')
        results.append(out)
        steps.append(dt)
        if len(results) > 1:
            change = np.max(np.abs(results[-1][:, cols] - results[-2][:, cols]), axis=0)
            if max(change[1:] / limits) <= 1:
                break
    else:
        raise ValueError(f'Synthetic trace refinement did not meet its limits: {change}')
    return dict(
        kind='actual simulate output from an explicitly synthetic four-hinge plant',
        massKg=float(mass), centerM=center.tolist(), channels=selected,
        trace=results[-1][:, cols].tolist(), timestepS=steps[-1], coarseTimestepS=steps[-2],
        attemptedTimestepsS=steps, maxRefinementChange=change.tolist(), refinementLimits=limits.tolist(),
        inputs=dict(armLengthM=.6, armMassKg=6., wheelMassKg=2., bodyMassKg=168.,
                    bodyCentroidInertiaKgM2=[50., 70., 90.], springNpm=20000., damperNsPm=1000.,
                    brakeTorqueNm=600., wheelSpinInertiaKgM2=wheel_spin,
                    wheelCentroidalInertiaKgM2=wheel_inertia.tolist(), wheelHopKineticKg=wheel_hop_kinetic,
                    tireParameters=tire[0].tolist(), engineTorqueTable=engine.tolist(),
                    eventColumns=['time_s', 'steer', 'throttle', 'brake'], events=events.tolist()),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    data = examples()
    data['reduced'] = reduced_example()
    sources = ['tools/mochi_campaign/dynamics.py', 'tools/mochi_campaign/prepare.py',
               'beamng.cad/FramePipeline/suspension_inertia.py',
               'dependencies/cad-calibration/Vehicle Wizard/vehicle_wizard/kinematics.py',
               'tools/generate-docs-dynamics.py']
    data['sourceSha256'] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(f'Wrote synthetic teaching fixture: {args.output}')
    print('Reduced trace refinement maxima:', data['reduced']['maxRefinementChange'])


if __name__ == '__main__':
    main()
