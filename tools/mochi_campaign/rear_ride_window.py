"""Compare rear wheel travel over bumps and after obstacle exit against a paired flat-road recording."""
import argparse
import json
from pathlib import Path

import numpy as np


def trajectory(raw, measured, case, repeat, corner, nodes):
    key = f'{case}-{repeat}'
    rows = json.loads((raw / key / 'drive.json').read_bytes())['rows']
    travel = np.load(measured / f'{key}.npz')[f'{corner}_wheel_travel_mm']
    world_y = np.array([r['origin'][1] + np.mean([r['p'][n][1] for n in nodes]) for r in rows])
    time = np.array([r['t'] for r in rows])
    if len(time) != len(travel):
        raise ValueError(f'Trace duration mismatch for {key}')
    return time, world_y, travel


def compare_ride(raw, measured):
    meta = json.loads((raw / 'reference.json').read_bytes())
    results = []
    for repeat in (1, 2):
        for corner in ('RL', 'RR'):
            mapping = meta['corners'][corner]
            nodes = [mapping['axis_in'], mapping['axis_out']]
            _, flat_y, flat_travel = trajectory(raw, measured, 'flat', repeat, corner, nodes)
            flat_order = np.argsort(flat_y)
            for case in ('bump_left', 'bump_right', 'heave'):
                time, axle_y, travel = trajectory(raw, measured, case, repeat, corner, nodes)
                on_strip = (axle_y >= 4) & (axle_y <= 10)
                first_exit = np.flatnonzero(axle_y > 10)[0]
                after = time - time[first_exit]
                settles = (after>=.3) & (after<=1.3)
                if not np.all((axle_y[settles]>=flat_y.min()) & (axle_y[settles]<=flat_y.max())):
                    raise ValueError(f'No paired flat control past the exit for {case}-{repeat}')
                offset = travel - np.interp(axle_y, flat_y[flat_order], flat_travel[flat_order])
                results.append(dict(case=case, repeat=repeat, corner=corner,
                                    travel_peak_mm=float(np.max(abs(offset[on_strip]))),
                                    post_exit_rms_mm=float(np.sqrt(np.mean(offset[settles]**2)))))
    return results


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    for item in ('raw','measured','out'):
        cli.add_argument(item,type=Path)
    a=cli.parse_args()
    a.out.write_text(json.dumps(compare_ride(a.raw,a.measured),indent=2))
