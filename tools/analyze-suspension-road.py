"""Compare paired Small Grid drives to CAD linkage motion at the recorded travel and rack target."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'dependencies/cad-calibration/Test Harness'))
from frame_harness.vehicle_motion import Predictor, angle_error, angles, hub_datum, rack_actuator_target, rigid_fit

CORNERS = ('FL', 'FR', 'RL', 'RR')
STATIONS = ('sh0070','sh0019','sh0094','sh0043','sh0096','sh0045','sh0012','sh0027','sh0078')
# Current vehicle_motion.compare engineering screens, in degrees and millimetres.
LIMITS = {'camber_error_deg': 2., 'toe_error_deg': 2., 'hub_path_error_mm': 10.}
LANE_CENTER_X = -.95


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def crossing(position, threshold):
    indices = np.flatnonzero((position[:-1] < threshold) & (position[1:] >= threshold))
    if len(indices) != 1:
        raise ValueError(f'Expected one forward crossing at {threshold} m')
    i = int(indices[0])
    return i, (threshold-position[i])/(position[i+1]-position[i])


def analyze(directory, archive, archive_sha, manifest):
    params = load(directory/'parameters.json')
    finish = load(directory/'completion.json')
    course = load(directory/'course.json')
    if (params['zip_sha256'] != archive_sha or params['id'] != finish['job_id']
            or finish['status'] != 'completed' or finish['t'] < params['duration']-.01):
        raise ValueError(f'Incomplete run or wrong vehicle archive in {directory}')
    model = params['model']
    with zipfile.ZipFile(archive) as z:
        part = json.loads(z.read(f'vehicles/{model}/{model}.jbeam'))[model]
    rest = {n[0]:np.array(n[1:4]) for n in part['nodes'][1:] if isinstance(n,list)}
    recorded = load(directory/'rear.json')['rows']
    times = np.array([r['t'] for r in recorded])
    if (not np.isfinite(times).all() or times[0] > .021 or times[-1] < params['duration']-.025
            or not np.allclose(np.diff(times),.02,atol=1e-6)):
        raise ValueError('Incomplete 50 Hz suspension recording')
    stations = [model+'__'+n for n in STATIONS]
    original = np.array([rest[n] for n in stations])
    predictor = Predictor(manifest)
    bindings = {}
    for c in CORNERS:
        w = manifest['wheels'][c]
        bindings[c] = {k:n.replace(manifest['model']+'__',model+'__') for k,n in w['nodes'].items()}
        # Bind the archived test vehicle to the upstream CAD-derived corner by rest geometry.
        for old in [*w['hardpoint_nodes'].values(), *w['nodes'].values(),
                    *(manifest['model']+'__'+n for n in STATIONS)]:
            new = old.replace(manifest['model']+'__',model+'__')
            if not np.allclose(manifest['nodes'][old]['position'],rest[new],rtol=0,atol=1e-7):
                raise ValueError(f'Archive/manifest geometry differs at {new}')
    world = {}
    for c, mapping in bindings.items():
        # Axis midpoint is sufficient for locating the axle on the 3 m road profile.
        world[c] = np.array([np.asarray(row['origin']) + .5*(np.asarray(row['pts'][mapping['axis_in']])
                              + row['pts'][mapping['axis_out']]) for row in recorded])
    front = .5*(world['FL'][:,1]+world['FR'][:,1])
    rear = .5*(world['RL'][:,1]+world['RR'][:,1])
    start = course['start_y']; end = start+course['period_m']*course['count']
    i, fraction = crossing(front,start)
    entry_time = times[i]+fraction*(times[i+1]-times[i])
    entry_speed = np.interp(entry_time,times,np.gradient(front,times))
    j, _ = crossing(rear,end)
    if j<=i+1:
        raise ValueError('Axles did not traverse the complete course')
    flat = params['flat_control']
    height = 0 if flat else .12
    if (course['course'] != ('flat' if flat else 'whoops') or course['count'] != 2
            or not np.allclose(course['ray_heights'],height*np.array([0,.5,1,.5,0]),atol=.008)):
        raise ValueError('Road ray heights do not match the commanded course')
    for c in CORNERS:
        for crest in range(course['count']):
            k, f = crossing(world[c][:,1],start+(crest+.5)*course['period_m'])
            x = world[c][k,0]+f*(world[c][k+1,0]-world[c][k,0])
            if (abs(x-LANE_CENTER_X)<=course['half_width_m']) != (c[1]=='L'):
                raise ValueError(f'{c} missed its designated lane at crest {crest+1}')
    damaged = [i for i,r in enumerate(recorded) if any(r['damage'].values())]
    if recorded[-1]['damage'] != finish['finalDamage']:
        raise ValueError('Last damage sample disagrees with completion')
    damage_interval = [float(times[max(0,damaged[0]-1)]),float(times[damaged[0]])] if damaged else None
    rows = []
    for idx in range(i+1,j+1):
        row = recorded[idx]
        pts = row['pts']
        rot, offset = rigid_fit(original,np.array([pts[n] for n in stations]))
        local = {n:(np.asarray(x)-offset)@rot.T for n,x in pts.items()}
        rack = rack_actuator_target(row,manifest['steering_contract'],manifest['steering_contract']['half_travel_m'])
        for c,w in bindings.items():
            template = predictor.mechanisms[c].p
            axle = [w['axis_in'],w['axis_out']]
            a,b = [local[n] for n in axle]
            hub = hub_datum(template['hub'],[rest[n] for n in axle],[a,b])
            travel = hub[2]-template['hub'][2]
            pose = predictor.solve(c,float(travel),rack if c[0]=='F' else 0.)
            design_axis = pose['hub_axis']-pose['hub']
            design_axis *= np.sign(template['hub_axis'][0]-template['hub'][0])
            actual = angles(b-a); ideal = angles(design_axis)
            camber_error,toe_error = angle_error(actual,ideal)
            def length(top,bottom):
                return float(np.linalg.norm(top-bottom))
            design_length = length(template['shock_top'],template['shock_bottom'])
            measured_shock = length(local[w['shock_top']],local[w['shock_bottom']])
            ideal_shock = length(pose['shock_top'],pose['shock_bottom'])
            rows.append(dict(t=times[idx],front_station_m=front[idx],corner=c,roll_deg=angles(rot[0])[0],
                rack_target_mm=1000*rack,travel_mm=1000*travel,camber_deg=actual[0],toe_deg=actual[1],
                ideal_camber_deg=ideal[0],ideal_toe_deg=ideal[1],camber_error_deg=camber_error,toe_error_deg=toe_error,
                shock_compression_mm=1000*(design_length-measured_shock),shock_error_mm=1000*(ideal_shock-measured_shock),
                hub_path_error_mm=1000*np.linalg.norm(hub-pose['hub'])))
    for r in rows:
        if not all(np.isfinite(v) for k,v in r.items() if k!='corner'):
            raise ValueError('Nonfinite suspension result')
    peaks = {c:{k:max(abs(r[k]) for r in rows if r['corner']==c) for k in
                (*LIMITS,'shock_error_mm','travel_mm')} for c in CORNERS}
    inputs = {n:sha(directory/n) for n in ('parameters.json','completion.json','course.json','rear.json')}
    return rows,dict(model=model,config=params['config'],flat=flat,entry_speed_m_s=entry_speed,
        peak_roll_deg=max(abs(r['roll_deg']) for r in rows),peak_by_corner=peaks,
        motion_screen_passed=all(p[k]<=v for p in peaks.values() for k,v in LIMITS.items()),
        damage_first_observed_interval_s=damage_interval,final_damage=finish['finalDamage'],evidence_sha256=inputs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('series',type=Path); parser.add_argument('archive',type=Path); parser.add_argument('manifest',type=Path)
    args = parser.parse_args()
    manifest_sha = sha(args.manifest)
    if manifest_sha != (args.series/'manifest.sha256').read_text().strip():
        raise ValueError('CAD manifest differs from the recording input')
    manifest = load(args.manifest); archive_sha = sha(args.archive)
    report = dict(archive_sha256=archive_sha,manifest_sha256=manifest_sha,limits=LIMITS,runs={})
    all_rows = []
    for repeat in (1,2):
        for label in ('flat','bumps'):
            name = f'{label}-{repeat}'
            rows,result = analyze(args.series/name,args.archive,archive_sha,manifest)
            if result['flat'] != (label=='flat'):
                raise ValueError(f'Mislabeled course for {name}')
            all_rows.extend(dict(run=name,**r) for r in rows)
            report['runs'][name] = result
    if len({(r['model'],r['config']) for r in report['runs'].values()}) != 1:
        raise ValueError('Maneuvers used different configurations')
    with (args.series/'suspension.csv').open('w',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=all_rows[0]);writer.writeheader();writer.writerows(all_rows)
    (args.series/'verification.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps({n:r['motion_screen_passed'] for n,r in report['runs'].items()}))


if __name__ == '__main__':
    main()
