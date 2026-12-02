"""Score the independent tire cases and repeat the road-wheel-angle replay."""
import argparse
import json
from pathlib import Path

import numpy as np

from compare import resolved_runs, series
from predict import read_tire_model
from run import checksum
from steering_replay import history_metrics, mean_during_hold, replay


def read(path):
    return json.loads(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('native', 'measured', 'reference', 'plant', 'model', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    protocol = args.native / 'protocol.json'
    spec = read(protocol)
    meta = read(args.native / 'reference.json')
    config = read(args.reference / 'index.json')
    quality = read(args.measured / 'quality.json')
    plant = np.load(args.plant)
    if (meta['archive_sha256'] != plant['source'][1]
        or meta['manifest_sha256'] != plant['source'][0]
        or meta['protocol_sha256'] != checksum(protocol)
        or meta['protocol_sha256'] not in config['input_sha256'].values()
        or any(checksum(p) != config['input_sha256'].get(p.name) for p in (args.plant, args.model))):
        raise ValueError('Prediction inputs or native archive do not match the sealed fixture')
    tires = ['nominal', *[name for name in read_tire_model(args.model) if name.startswith('firm_')]]
    limits = spec['diagnostic_limits']
    window = limits['report_yaw_window_s']
    yaw = 'yaw_rate_deg_s'
    levels = resolved_runs(config)
    args.output.mkdir(parents=True, exist_ok=False)
    cases = {}
    for case in spec['cases']:
        name = case['id']
        cases[name] = {}
        for rep in (1, 2):
            tag = f'{name}-{rep}'
            if quality[tag]['flags']:
                raise ValueError(f'Invalid recorded maneuver {tag}')
            actual = dict(np.load(args.measured / f'{tag}.npz'))
            forward = np.array([row['forward'] for row in read(args.native / tag / 'drive.json')['rows']])
            heading_yaw = np.degrees(np.gradient(np.unwrap(np.arctan2(-forward[:, 0], forward[:, 1])), actual['t']))
            raw_heading = {'t': actual['t'], yaw: heading_yaw}
            cases[name][str(rep)] = scores = {}
            traces = {'time_s': actual['t'], 'native_yaw_deg_s': actual[yaw]}
            for tire in tires:
                run = levels[f'matched-{tire}-{name}']
                if not run['usable'] or not run['converged']:
                    raise ValueError(f'Independent prediction did not converge for {name} {tire}')
                independent = series(args.reference / (run['id'] + '.csv'))
                coarse = replay(plant, case, actual, config, .001, ('wheel',), tire_case=tire)
                matched = replay(plant, case, actual, config, .0005, ('wheel',), tire_case=tire)
                refinement = history_metrics(matched, coarse, yaw, window)['rms']
                if refinement > .1 * limits['max_yaw_rate_rms_deg_s']:
                    raise ValueError(f'Yaw refinement failed for {tag} {tire}')
                speed_error = history_metrics(actual, independent, 'speed_m_s', window)
                scores[tire] = {
                    'independent': history_metrics(actual, independent, yaw, window),
                    'independent_speed_rms_m_s': speed_error['rms'],
                    'independent_speed_pass': speed_error['rms'] <= limits['max_speed_difference_rms_m_s'],
                    'wheel_replay': history_metrics(actual, matched, yaw, window),
                    'wheel_replay_from_heading': history_metrics(raw_heading, matched, yaw, window),
                    'wheel_replay_refinement_rms_deg_s': refinement,
                    'pre_release_yaw_deg_s': {
                        label: mean_during_hold(trace, yaw)
                        for label, trace in (('native', actual), ('independent', independent), ('wheel_replay', matched))
                    },
                }
                for key, trace in (('independent', independent), ('wheel_replay', matched)):
                    traces[f'{tire}_{key}'] = np.interp(actual['t'], trace['t'], trace[yaw])
            np.savez_compressed(args.output / f'{tag}.npz', **traces)
    receipt = dict(archive_sha256=meta['archive_sha256'], manifest_sha256=meta['manifest_sha256'],
                   protocol_sha256=meta['protocol_sha256'], model_sha256=checksum(args.model),
                   prediction_index_sha256=checksum(args.reference / 'index.json'), limits=limits, cases=cases)
    (args.output / 'comparison.json').write_text(json.dumps(receipt, indent=2, allow_nan=False), encoding='utf-8')


if __name__ == '__main__':
    main()
