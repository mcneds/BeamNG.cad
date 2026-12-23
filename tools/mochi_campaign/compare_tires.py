"""Compare an independent idealized tire model with sealed BeamNG carriage data."""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from dynamics import tire_force
from predict import read_tire_model


AXLES = ('FL', 'RL')
PROTOCOL = Path(__file__).with_name('protocol.json')
GRAVEL_ANGLE_DEG = [0, 5, 10, 15, 20, 25, 30, 45]
GRAVEL_FY_LBF = [0, 50, 57, 56, 66, 65, 61, 54]
GRAVEL_LOAD_LBF = 185
GRAVEL_SOURCE = 'https://etd.auburn.edu/handle/10415/1350 (Krueger, Figure 2.23; approximate graph readout)'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def classify_windows(campaign, fit, inputs):
    expected_archive = json.loads(PROTOCOL.read_bytes())['baseline_sha256']
    eligible = {
        (entry['axle'], entry['speed'], json.dumps(entry['condition'], sort_keys=True))
        for entry in fit['eligibility'] if entry['eligible']
    }
    for folder, speeds in (('tire-03', (3, 6)), ('tire-torque-02', (3, 6)), ('tire-validation-02', (4,))):
        for axle in AXLES:
            for speed in speeds:
                directory = campaign/folder/f'{axle}-{speed}'
                setup = directory/'setup.json'
                trace = directory/'tire.json'
                if json.loads(setup.read_bytes())['archive_sha256'] != expected_archive:
                    raise ValueError(f'Unexpected archive for {directory}')
                for path in (setup, trace):
                    inputs[str(path.relative_to(campaign))] = digest(path)
                for index, row in enumerate(json.loads(trace.read_bytes())['windows'], 1):
                    condition = row['condition']
                    kind = condition['kind']
                    key = axle, speed, json.dumps(condition, sort_keys=True)
                    if kind == 'free':
                        group = 'free_roll'
                    elif speed == 4 and kind in ('pure', 'holdout'):
                        group = f'4_m_s_{kind}'
                    elif kind == 'holdout':
                        group = '3_and_6_m_s_combined'
                    elif key in eligible:
                        group = 'accepted_pure'
                    else:
                        continue
                    if not row['fz'] > 0:
                        raise ValueError(f'Nonpositive measured load in {directory}, window {index}')
                    yield dict(folder=folder, axle=axle, nominal_speed_m_s=speed,
                               target_load_N=condition['load'], window=index, group=group,
                               axis='lateral' if condition['alpha'] else 'longitudinal',
                               speed_m_s=row['speed'], load_N=row['fz'], slip_ratio=row['kappa'],
                               slip_angle_deg=row['alpha'], native_Fx_N=row['fx'], native_Fy_N=row['fy'],
                               native_hub_height_m=row['hub_height'],
                               native_effective_rolling_radius_m=row['rolling_radius'])


def evaluate(windows, cases):
    residuals = defaultdict(list)
    predictions = []
    for row in windows:
        axle = AXLES.index(row['axle'])
        for name, case in cases.items():
            params = np.asarray(case[axle])
            load = row['load_N']
            fx, fy = tire_force(row['slip_ratio'], np.radians(row['slip_angle_deg']), load, params)
            if row['group'] != 'free_roll':
                residuals[name, row['axle'], row['group']].append(
                    [(fx-row['native_Fx_N'])/load, (fy-row['native_Fy_N'])/load]
                )
            predictions.append(dict(row, case=name, model_Fx_N=fx, model_Fy_N=fy,
                                    model_static_hub_height_m=params[8]-load/params[3],
                                    model_effective_rolling_radius_m=params[7]))
    for (name, axle, group), errors in list(residuals.items()):
        if group.startswith('4_m_s_'):
            residuals[name, axle, '4_m_s_all'].extend(errors)
    metrics = []
    for (name, axle, group), errors in sorted(residuals.items()):
        x, y = np.sqrt(np.mean(np.square(errors), axis=0))
        metrics.append(dict(case=name, axle=axle, group=group, windows=len(errors),
                            rms_fx_over_load=float(x), rms_fy_over_load=float(y)))
    return predictions, metrics


def draw_plot(out, windows, cases, gravel):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(11, 8), layout='constrained')
    blue, orange = '#235990', '#b65029'
    radial_ax, gravel_ax, axial_ax, lateral_ax = axes.flat
    load = np.linspace(550, 1050, 100)
    for case, style, label in [('firm_reference', '-', 'Idealized 55 kN/m'),
                               ('firm_soft_radial', '--', 'Sensitivity 40–100 kN/m'),
                               ('firm_stiff_radial', '--', None)]:
        p = cases[case][0]
        radial_ax.plot(load, 1000*(p[8]-load/p[3]), style, color=blue, label=label)
    for axle, marker in zip(AXLES, ('o', 's')):
        rows = [r for r in windows if r['group'] == 'free_roll' and r['axle'] == axle
                and r['folder'] != 'tire-torque-02']
        radial_ax.scatter([r['load_N'] for r in rows], [1000*r['native_hub_height_m'] for r in rows],
                          color=orange, marker=marker, label=f'BeamNG {axle}', s=20)
    radial_ax.set(xlabel='Vertical load (N)', ylabel='Hub height above flat surface (mm)', title='Free-rolling hub height')
    angle = np.linspace(0, 45, 100)
    gravel_ax.plot(angle, [-tire_force(0, np.radians(a), 1, gravel)[1] for a in angle],
                   color=blue, label='Idealized gravel proxy')
    gravel_ax.scatter(GRAVEL_ANGLE_DEG, np.array(GRAVEL_FY_LBF)/GRAVEL_LOAD_LBF,
                      color=orange, s=24, label='Dunlop KT 821, 10 psi, 823 N')
    gravel_ax.set(xlabel='Absolute slip angle (degrees)', ylabel='Absolute lateral force / load',
                  title='Independent gravel analog')
    for ax, mode, key, label in [(axial_ax, 'longitudinal', 'Fx', 'Longitudinal slip (%)'),
                                 (lateral_ax, 'lateral', 'Fy', 'Slip angle (degrees)')]:
        lateral = mode == 'lateral'
        x = np.linspace(-12, 12, 160)
        c = cases['firm_reference'][0]
        y = [tire_force(0, np.radians(v), 1, c)[1] if lateral else tire_force(v/100, 0, 1, c)[0]
             for v in x]
        ax.plot(x, y, color=blue, label='Idealized firm reference')
        for axle, marker in zip(AXLES, ('o', 's')):
            rows = [r for r in windows if r['group'] == 'accepted_pure' and r['axle'] == axle
                    and r['nominal_speed_m_s'] == 3 and r['target_load_N'] == 650 and r['axis'] == mode]
            xs = [r['slip_angle_deg'] if lateral else r['slip_ratio']*100 for r in rows]
            ys = [r[f'native_{key}_N']/r['load_N'] for r in rows]
            ax.scatter(xs, ys, color=orange, marker=marker, label=f'BeamNG {axle}', s=18, alpha=.75)
        ax.set(xlabel=label, ylabel=f'{key} / vertical load', title=f'Pure {mode} · 3 m/s, 650 N')
    for ax in axes.flat:
        ax.grid(alpha=.22)
        ax.legend(fontsize=8)
    fig.suptitle('Mochi idealized tire reference and BeamNG Small Grid carriage')
    fig.savefig(out, dpi=165)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('model', 'campaign', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    all_cases = read_tire_model(args.model)
    required = {'firm_reference', 'firm_soft_radial', 'firm_stiff_radial', 'gravel_proxy'}
    if required - all_cases.keys():
        parser.error(f'The model needs these comparison cases: {sorted(required - all_cases.keys())}')
    gravel = np.asarray(all_cases.pop('gravel_proxy')[0])
    fit_path = args.campaign/'tire-final/fit.json'
    fit = json.loads(fit_path.read_bytes())
    inputs = {args.model.name: digest(args.model), 'tire-final/fit.json': digest(fit_path),
              PROTOCOL.name: digest(PROTOCOL), Path(__file__).name: digest(Path(__file__)),
              'dynamics.py': digest(Path(__file__).with_name('dynamics.py'))}
    windows = list(classify_windows(args.campaign, fit, inputs))
    if sum(row['group'] == 'accepted_pure' for row in windows) != sum(row['eligible'] for row in fit['eligibility']):
        raise ValueError('Accepted pure-slip window count differs from the frozen tire fit')
    predictions, metrics = evaluate(windows, all_cases)
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output/'wheel-force-comparison.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=list(predictions[0]))
        writer.writeheader()
        writer.writerows(predictions)
    gravel_values = np.array(GRAVEL_FY_LBF)/GRAVEL_LOAD_LBF
    gravel_predicted = [-tire_force(0, np.radians(a), 1, gravel)[1] for a in GRAVEL_ANGLE_DEG]
    summary = dict(input_sha256=inputs, native_radial_fit=fit['radial'],
                   native_virtual_law_screens=fit['validation_screens'],
                   firm_vs_native_normalized_rms=metrics,
                   free_roll=[r for r in predictions if r['case'] == 'firm_reference' and r['group'] == 'free_roll'],
                   gravel_analog=dict(source=GRAVEL_SOURCE, angle_deg=GRAVEL_ANGLE_DEG,
                                     digitized_force_over_load=gravel_values.tolist(),
                                     idealized_force_over_load=gravel_predicted,
                                     rms_over_load=float(np.sqrt(np.mean((gravel_values-gravel_predicted)**2)))))
    (args.output/'wheel-force-summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    draw_plot(args.output/'wheel-force-comparison.png', windows, all_cases, gravel)
    print(len(windows), 'native windows;', len(predictions), 'idealized comparisons')


if __name__ == '__main__':
    main()
