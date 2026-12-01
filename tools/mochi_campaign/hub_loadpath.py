"""Summarize the loaded hub plateaus and the beams active during rear articulation."""
import argparse
import json
from pathlib import Path

import numpy as np

from run import checksum
from frame_harness.vehicle_motion import rigid_fit


CORNERS = ('FL', 'FR', 'RL', 'RR')


def plateau_pose(rows, names, rest, level):
    reference = np.array([rest[name] for name in names])
    poses = []
    for row in rows:
        if row['level'] != level or row['t'] % 4 < 3:
            continue
        rotation, offset = rigid_fit(reference, [row['p'][name] for name in names])
        poses.append({name: (np.array(point) - offset) @ rotation.T
                      for name, point in row['p'].items()})
    return {name: np.mean([pose[name] for pose in poses], axis=0) for name in poses[0]}


def bar_energy(trace, baseline, loaded):
    if 'bars' not in trace:
        return []
    before, after = [np.array(trace['plateaus'][j]['angles']) for j in (baseline, loaded)]
    delta = (after-before+np.pi)%(2*np.pi)-np.pi
    return sorted((dict(bar=bar, delta_angle_deg=np.degrees(angle),
                        incremental_energy_J=.5*bar.get('spring',0)*angle**2)
                   for bar, angle in zip(trace['bars'],delta)),
                  key=lambda row:row['incremental_energy_J'],reverse=True)[:15]


def analyze(directory, manifest, meta, plant):
    records = json.loads((directory / 'comparison.json').read_bytes())
    results = []
    for repeat in sorted({row['repeat'] for row in records}):
        run = directory / str(repeat)
        setup = json.loads((run / 'setup.json').read_bytes())
        trace = json.loads((run / 'hubs.json').read_bytes())
        loads = np.array(setup['loads'])
        levels = {row['level']: row for row in records if row['repeat'] == repeat}
        poses = {level: plateau_pose(trace['rows'], meta['stations'], meta['rest'], level)
                 for level in levels}
        stresses = np.array([p['stresses'] for p in trace['plateaus']])
        for i, corner in enumerate(CORNERS):
            pickup = meta['corners'][corner]
            shock = {pickup['shock_top'], pickup['shock_bottom']}
            shock_ids = [j for j, beam in enumerate(trace['beams'])
                         if {beam['first'], beam['second']} == shock]
            for target in np.where((np.count_nonzero(loads-loads[0], axis=1)==1)
                                   & np.isclose(abs(loads[:,i]-loads[0,i]),125))[0]:
                baseline = max(j for j in range(target) if np.allclose(loads[j], loads[0]))
                h0 = levels[baseline+1]['measured_mm'][i]
                h1 = levels[target+1]['measured_mm'][i]
                l0, l1 = [np.linalg.norm(poses[j+1][pickup['shock_top']]
                                        - poses[j+1][pickup['shock_bottom']])
                          for j in (baseline, target)]
                cad_l0, cad_l1 = np.interp([h0/1000, h1/1000], plant['hs'], plant['grid'][i,:,4,4])
                actual = h1-h0
                expected = levels[target+1]['reference_mm'][i]-levels[baseline+1]['reference_mm'][i]
                dl = stresses[target,:,1] - stresses[baseline,:,1]
                ds = stresses[target,:,0] - stresses[baseline,:,0]
                work = (stresses[target,:,0] + stresses[baseline,:,0])*.5*dl
                incremental_beam_work = .5*ds*dl
                details = []
                largest = np.argsort(abs(work))[-15:][::-1]
                for j in dict.fromkeys([*shock_ids, *largest]):
                    beam = trace['beams'][j]
                    roles = []
                    for name in (beam['first'], beam['second']):
                        original = name.replace('mochi_pickup_test__',manifest['model']+'__',1)
                        owner = manifest['nodes'].get(original,{}).get('component')
                        roles.append(manifest['component_roles'].get(owner,owner))
                    details.append(dict(beam=beam,owners=roles,force_N=stresses[target,j,0],
                                        delta_force_N=ds[j],delta_length_mm=1000*dl[j],
                                        incremental_energy_J=incremental_beam_work[j],
                                        secant_generalized_force_N=work[j]/(actual/1000)))
                results.append(dict(corner=corner,repeat=repeat,increment_N=loads[target,i]-loads[0,i],
                                 measured_mm=actual,reference_mm=expected,shock_mm=1000*(l1-l0),
                                 motion_ratio=-1000*(l1-l0)/actual,
                                 reference_motion_ratio=-1000*(cad_l1-cad_l0)/actual,
                                 shock_eye_mm=1000*l1,baseline_shock_eye_mm=1000*l0,
                                 applied_increment_work_J=.5*(loads[target,i]-loads[0,i])*actual/1000,
                                 beam_increment_energy_J=float(incremental_beam_work.sum()),
                                 bars=bar_energy(trace,baseline,target),
                                 drive=trace['plateaus'][target].get('drive'),
                                 beams=details))
    return results


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ('bench','manifest','meta','plant','output'):
        cli.add_argument(key,type=Path)
    args = cli.parse_args()
    meta = json.loads(args.meta.read_bytes())
    if checksum(args.manifest)!=meta['manifest_sha256']:
        raise ValueError('CAD manifest mismatch')
    data = analyze(args.bench,json.loads(args.manifest.read_bytes()),meta,np.load(args.plant))
    args.output.write_text(json.dumps(data,indent=2,allow_nan=False))
    for row in data:
        print(f"{row['corner']} {row['increment_N']:+.0f} N: {row['measured_mm']:+.2f} mm vs "
              f"{row['reference_mm']:+.2f} mm, motion ratio {row['motion_ratio']:.3f} vs "
              f"{row['reference_motion_ratio']:.3f}")


if __name__=='__main__':
    main()
