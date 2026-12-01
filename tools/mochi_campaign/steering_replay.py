"""Diagnose step steering with measured speed, rack and road-wheel angle replay."""
import argparse
import json
from pathlib import Path

import numpy as np

from compare import resolved_runs, series
from dynamics import CHANNELS, geometry, simulate
from run import checksum


CORNERS = ('FL', 'FR', 'RL', 'RR')
STAGES = {
    'shared_controller': (),
    'speed': (),
    'speed_rack': ('rack',),
    'speed_wheel': ('wheel',),
    'speed_wheel_loaded': ('wheel','load'),
    'speed_wheel_front_lateral_soft': ('wheel','front_soft'),
    'speed_wheel_rear_lateral_soft': ('wheel','rear_soft'),
    'speed_wheel_front_fast': ('wheel','front_fast'),
    'speed_wheel_rear_slow': ('wheel','rear_slow'),
}


def history_metrics(actual, predicted, channel, window):
    t = actual['t']
    mask = (t >= max(window[0], predicted['t'][0])) & (t <= min(window[1], predicted['t'][-1]))
    if np.count_nonzero(mask) < 2:
        raise ValueError(f'No common samples for {channel}')
    error = np.interp(t[mask], predicted['t'], predicted[channel]) - actual[channel][mask]
    return dict(rms=float(np.sqrt(np.mean(error**2))), peak=float(np.max(abs(error))),
                peak_time_s=float(t[mask][np.argmax(abs(error))]),
                mean=float(np.mean(error)), samples=len(error))


def mean_during_hold(trace, key):
    active = (trace['t'] >= 3) & (trace['t'] < 4)
    return float(np.mean(trace[key][active]))


def angle_summary(measured, grid):
    samples = (measured['t'] >= 3) & (measured['t'] < 4)
    rack_target = -.022 * measured['applied_steer']
    result = {}
    for i, corner in enumerate(CORNERS[:2]):
        travel = measured[f'{corner}_wheel_travel_mm'][samples] / 1000
        actual = measured[f'{corner}_steer_rad'][samples]
        cases = {'target': rack_target[samples], 'measured': measured['rack_m'][samples]}
        solved = {label: np.array([geometry(grid, i, h, rack)[0][2]
                                   for h, rack in zip(travel, values)])
                  for label, values in cases.items()}
        result[corner] = dict(actual_deg=float(np.degrees(actual.mean())),
                              at_commanded_rack_deg=float(np.degrees(solved['target'].mean())),
                              at_measured_rack_deg=float(np.degrees(solved['measured'].mean())))
    result['rack'] = dict(target_mm=float(np.mean(rack_target[samples])*1000),
                          mean_mm=mean_during_hold(measured, 'rack_m')*1000,
                          left_mm=mean_during_hold(measured, 'rack_left_m')*1000,
                          right_mm=mean_during_hold(measured, 'rack_right_m')*1000)
    return result


def replay(plant, case, measured, config, dt, inputs, *, tire_case='nominal'):
    t = np.ascontiguousarray(measured['t'])
    wheel_angles = np.ascontiguousarray(np.column_stack([measured[f'{c}_steer_rad'] for c in CORNERS]))
    normal_load = None
    if 'load' in inputs:
        # Five points at the native 25 Hz recording rate. Suppress the
        # instantaneous contact spikes before reusing this diagnostic channel.
        normal_load = np.column_stack([np.convolve(np.pad(measured[f'{c}_normal_load_N'],2,mode='edge'),
                                                        np.ones(5)/5,mode='valid') for c in CORNERS])
    tires = np.array(config['tire_inputs'][tire_case])
    for axle, label in enumerate(('front_soft','rear_soft')):
        if label in inputs:
            tires[axle,2] *= .75
    relaxation = np.array([.5 if 'front_fast' in inputs else 1.,
                            2. if 'rear_slow' in inputs else 1.])
    out, travel, _ = simulate(
        plant['matched'], plant['corners'], plant['grid'], plant['engine'],
        tires, np.array(case['inputs']), case['speed'],
        True, 0, case['duration'], dt, True, np.array(config['warp']),
        np.zeros((1,1,1,1,1)), plant['matched'][1:4],
        t, measured['speed_m_s'], measured['rack_m'] if 'rack' in inputs else None,
        wheel_angles if 'wheel' in inputs else None,
        entry_band=case.get('entry_band_m_s',.25),entry_hold=case.get('entry_hold_s',.35),
        measured_normal_load=normal_load,lateral_relaxation_scale=relaxation)
    if not len(out) or out[-1, 0] < case['duration']-.041 or travel > .12 or not np.isfinite(out).all():
        raise ValueError(f"Replay left the solver domain for {case['id']}")
    return dict(zip(CHANNELS, out.T))


def plot_replays(results, measured_dir, output):
    import matplotlib.pyplot as plt

    fig, panels = plt.subplots(2, 2, figsize=(9.2,6.4), sharex=True)
    for ax, tag in zip(panels.flat, (tag for tag in results if tag.endswith('-1'))):
        measured = np.load(measured_dir/f'{tag}.npz')
        ax.plot(measured['t'],measured['yaw_rate_deg_s'],color='#222222',label='BeamNG')
        for key, label, color, style in (
            ('shared_controller','Independent model','#a8521b','--'),
            ('speed','Measured speed','#4564a0',':'),
            ('speed_wheel','Measured speed and wheel angles','#007f78','-.'),
        ):
            modeled = np.load(output/f'{tag}-{key}.npz')
            ax.plot(modeled['t'],modeled['yaw_rate_deg_s'],style,color=color,label=label)
        _, direction, speed, _ = tag.replace('-', '_').split('_')
        ax.set_title(f'{direction.capitalize()} step at {speed} m/s')
        ax.set_xlim(0,7)
        ax.axvspan(1,4,color='#292929',alpha=.05)
        ax.grid(alpha=.18)
    for ax in panels[:,0]:
        ax.set_ylabel('Yaw rate (deg/s)')
    for ax in panels[-1]:
        ax.set_xlabel('Time from maneuver start (s)')
    handles, labels = panels[0,0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='lower center', ncol=4, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0,.07,1,1))
    fig.savefig(output/'steering-yaw.png',dpi=155)
    plt.close(fig)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for path in ('native', 'measured', 'reference', 'plant', 'output'):
        cli.add_argument(path, type=Path)
    args = cli.parse_args()
    load = lambda file: json.loads(file.read_bytes())
    spec = load(args.native/'protocol.json')
    meta = load(args.native/'reference.json')
    plant = np.load(args.plant)
    config = load(args.reference/'index.json')
    limits = spec['diagnostic_limits']
    window = limits['report_yaw_window_s']
    quality = load(args.measured/'quality.json')
    if (meta['archive_sha256'] != plant['source'][1] or meta['manifest_sha256'] != plant['source'][0]
        or meta['protocol_sha256'] != checksum(args.native/'protocol.json')
        or meta['protocol_sha256'] not in config['input_sha256'].values()
        or config['input_sha256'].get(args.plant.name) != checksum(args.plant)):
        raise ValueError('Native and independent runs do not share the same sealed inputs')
    args.output.mkdir(parents=True,exist_ok=False)
    selected = resolved_runs(config)
    results = {}
    for case in spec['cases']:
        name = case['id']
        run = selected[f'matched-nominal-{name}']
        if not run['usable'] or not run['converged']:
            raise ValueError(f'Independent reference did not converge for {name}')
        virtual = series(args.reference/(run['id']+'.csv'))
        for rep in (1, 2):
            tag = f'{name}-{rep}'
            if quality[tag]['flags']:
                raise ValueError(f"Invalid {tag} recording: {quality[tag]['flags']}")
            measured = dict(np.load(args.measured/(tag+'.npz')))
            forward = np.array([row['forward'] for row in load(args.native/tag/'drive.json')['rows']])
            direct_yaw = np.degrees(np.gradient(np.unwrap(np.arctan2(-forward[:,0],forward[:,1])),measured['t']))
            native_heading = {'t':measured['t'],'yaw_rate_deg_s':direct_yaw}
            speeds = history_metrics(measured, virtual, 'speed_m_s', window)
            result = dict(angles=angle_summary(measured, plant['grid']),
                          speed_match=speeds,
                          raw_speed_pass=speeds['rms']<=limits['max_speed_difference_rms_m_s'],
                          native_pre_release_yaw_deg_s=mean_during_hold(measured,'yaw_rate_deg_s'),
                          native_pre_release_speed_m_s=mean_during_hold(measured,'speed_m_s'),
                          native_pre_release_pedals={ctrl: mean_during_hold(measured,'applied_'+ctrl) for ctrl in ('throttle','brake')},
                          stages={})
            for stage, inputs in STAGES.items():
                predicted = virtual
                convergence = None
                if stage != 'shared_controller':
                    coarse = replay(plant, case, measured, config, .001, inputs)
                    predicted = replay(plant, case, measured, config, .0005, inputs)
                    convergence = history_metrics(predicted, coarse, 'yaw_rate_deg_s', window)['rms']
                    if convergence > .1 * limits['max_yaw_rate_rms_deg_s']:
                        raise ValueError(f'Replay yaw failed time refinement for {tag} {stage}')
                yaw = history_metrics(measured, predicted,'yaw_rate_deg_s', window)
                result['stages'][stage] = dict(yaw_rate_error_deg_s=yaw,
                    yaw_rms_pass=yaw['rms']<=limits['max_yaw_rate_rms_deg_s'],
                    yaw_peak_pass=yaw['peak']<=limits['max_yaw_rate_peak_deg_s'],
                    pre_release_yaw_deg_s=mean_during_hold(predicted,'yaw_rate_deg_s'),
                    pre_release_speed_m_s=mean_during_hold(predicted,'speed_m_s'),
                    pre_release_pedals={ctrl: mean_during_hold(predicted,ctrl) for ctrl in ('throttle','brake')},
                    yaw_refinement_rms_deg_s=convergence)
                np.savez_compressed(args.output/f'{tag}-{stage}.npz',**predicted)
                if stage == 'speed_wheel':
                    result['direct_heading_yaw_check_deg_s'] = history_metrics(
                        native_heading,predicted,'yaw_rate_deg_s',window)
                    result['yaw_reader_difference_deg_s'] = history_metrics(
                        native_heading,measured,'yaw_rate_deg_s',window)
            results[tag] = result
    (args.output/'diagnosis.json').write_text(json.dumps(dict(protocol_sha256=meta['protocol_sha256'],
        archive_sha256=meta['archive_sha256'], limits=limits, results=results),indent=2,allow_nan=False))
    plot_replays(results,args.measured,args.output)


if __name__=='__main__':
    main()
