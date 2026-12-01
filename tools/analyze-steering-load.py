"""Measure static hub compliance and compare tie load with ideal CAD kingpin equilibrium."""
import argparse
import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location('pickups', Path(__file__).with_name('diagnose-wishbone-pickups.py'))
pickups = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pickups)
from frame_harness.vehicle_motion import Predictor, angle_error, angles, rigid_fit


def tension_gain(pose, force, moment):
    """Tension positive from outer joint toward rack. Reactions at both balls have zero kingpin moment."""
    lower = np.asarray(pose['lower_ball'])
    king = np.asarray(pose['upper_ball']) - lower
    king /= np.linalg.norm(king)
    outer = np.asarray(pose['tie_outer'])
    tie = np.asarray(pose['tie_inner']) - outer
    tie /= np.linalg.norm(tie)
    lever = np.cross(outer - lower, tie) @ king
    if abs(lever) < .001:
        raise ValueError('CAD steering lever is below 1 mm')
    return float(-(np.cross(np.asarray(pose['hub']) - lower, force) + moment) @ king / lever)


def yaw_couple(axis):
    """Actual three-axis moment produced by a unit vertical-axis couple on a cambered axle."""
    axis = np.asarray(axis)
    return np.cross(axis, [-axis[1], axis[0], 0.]) / (axis[:2] @ axis[:2])


def fixed_height_template(pose, tie_spring_n_m):
    """Virtual work at fixed hub height and rack position with an elastic tie and rigid wishbones."""
    if not np.isfinite(tie_spring_n_m) or tie_spring_n_m <= 0:
        raise ValueError('The elastic tie needs a positive spring rate')
    hub = np.asarray(pose['hub'])
    jacobian = []
    for inner, outer in zip(pickups.INBOARD, pickups.OUTBOARD):
        end = np.asarray(pose[outer])
        direction = end - pose[inner]
        direction /= np.linalg.norm(direction)
        jacobian.append(np.r_[direction, np.cross(end - hub, direction)])
    jacobian.append([0., 0., 1., 0., 0., 0.])
    # Unit tie extension, four fixed wishbone distances and fixed hub height.
    twist = np.linalg.solve(jacobian, [0., 0., 0., 0., 1., 0.])
    axis = np.asarray(pose['hub_axis']) - hub
    axis_change = np.cross(twist[3:], axis)
    toe_per_m = np.degrees((axis[0]*axis_change[1]-axis[1]*axis_change[0]) / (axis[:2] @ axis[:2]))
    # Constraint reactions do zero work for this motion, including the vertical support.
    lateral_gain = twist[0]
    yaw_gain = yaw_couple(axis) @ twist[3:]
    return dict(tension_n_per_lateral_n=lateral_gain, tension_n_per_yaw_nm=yaw_gain,
                toe_deg_per_tie_m=toe_per_m, toe_deg_per_lateral_kn=1000*toe_per_m*lateral_gain/tie_spring_n_m,
                toe_deg_per_yaw_nm=toe_per_m*yaw_gain/tie_spring_n_m)


def summarize(run):
    def read(name):
        return json.loads((run / name).read_bytes())
    job, m, end, status = map(read, ('job.json', 'build_manifest.json', 'completion.json', 'probe.json'))
    motion = read('motion_diagnostics.json')
    if (job['scenario'] != 'steering_load' or job['excitation']['kind'] != 'steering_load'
            or end['status'] != 'completed' or end['job_id'] != job['id'] or motion['job_id'] != job['id']
            or end['session_id'] != job['session_id'] or not status['sources_unchanged']
            or end['broken_torsions'] or end['fixture_minimum_clearance_m'] < .25):
        raise ValueError('Incomplete, damaged or grounded wheel-load fixture')
    if abs(end['simulated_seconds'] - job['duration']) > .06:
        raise ValueError('Incomplete wheel-load recording time')
    with (run / 'vehicle.csv').open() as f:
        if any(float(r['broken']) for r in csv.DictReader(f)):
            raise ValueError('Axial beam broke during wheel-load test')
    with (run / 'wheel-load.jsonl').open() as source:
        identity = json.loads(next(source))
        data = [json.loads(s) for s in source]
    if identity != {'job_id': job['id'], 'session_id': job['session_id']}:
        raise ValueError('Incorrect force recording identity')
    e = job['excitation']
    tested_archives = {Path(f).name:h for f,h in status['source_sha256'].items() if Path(f).suffix=='.zip'}
    times = np.array([r['t'] for r in data])
    if (not np.isfinite(times).all() or not np.allclose(np.diff(times), .02, atol=1e-5)
            or times[0] > .021 or abs(times[-1] - job['duration']) > .08):
        raise ValueError('Incomplete physics sample stream')
    pins = e['supports']
    n = m['nodes']
    original = np.array([n[k]['position'] for k in pins])
    fixed = np.array([data[0]['points'][k] for k in pins])
    rotation, translation = rigid_fit(original, fixed)
    if np.max(np.abs(original @ rotation + translation - fixed)) > 1e-5:
        raise ValueError('Fixture supports disagree with the CAD datum')
    corner = e['corner']
    wheel = m['wheels'][corner]
    mapping = wheel['hardpoint_nodes'] | {k: wheel['nodes'][k] for k in ('axis_in','axis_out')}
    cad = {k: np.asarray(v) for k,v in m['template_definition']['hardpoints'][corner].items()}
    housing = m['steering_contract']['housing_nodes']
    steering = m['steering_contract']
    slide = steering['rail_sliders'][mapping['tie_inner']]
    guide_names = steering['rail_nodes'][slide]
    if len(guide_names) != 2:
        raise ValueError('Expected a two-endpoint guide for the loaded tie inner')
    rack_axis = np.asarray(steering['axis'])
    housing_reference = np.array([n[name]['position'] for name in housing])
    front_pivots = [m['wheels'][name]['hardpoint_nodes'][point]
                    for name in ('FL','FR')
                    for point in ('upper_inner_front','upper_inner_rear','lower_inner_front','lower_inner_rear')]
    front_reference = np.array([n[name]['position'] for name in front_pivots])
    fraction = e['fractions'][corner]
    native = motion['samples']
    compiled = read('compiled.json')
    endpoints = {compiled['actual_nodes'][mapping[k]]['cid'] for k in ('tie_inner','tie_outer')}
    tie_beams = [b for b in compiled['beams'] if {b['a'], b['b']} == endpoints]
    if len(tie_beams) != 1 or tie_beams[0]['spring'] <= 0:
        raise ValueError('Expected a single measured axial steering link')
    spring, rest = tie_beams[0]['spring'], tie_beams[0]['rest']
    mt = np.array([s['t'] for s in native])
    if not np.all((np.diff(mt) > 0) & (np.diff(mt) < .11)) or mt[0] > .11 or mt[-1] < times[-1]-.11:
        raise ValueError('Incomplete steering-target and tie-force sampling')
    controls = [s for s in native if s['t'] >= e['settle_s']]
    if any(s['control_source'] != 'cadHarness' or s['control_filter'] != 'FILTER_AI'
           or abs(s['steering_applied'] - e['steering']) > .001 for s in controls):
        raise ValueError('Requested steering input was not held')
    neutral = all(s.get('gear') == 'N' and abs(s.get('brake_input', -1)) <= .001 and abs(s.get('parking_input', -1)) <= .001
                  and all(abs(w['braking_torque']) <= .1 for w in s.get('wheel_torques',{}).values()) for s in controls)
    if (e.get('neutral_fixture') or tested_archives) and not neutral:
        raise ValueError('Load sweeps require neutral and released brakes')
    samples = []
    for row in data:
        p = row['points']
        if np.max(np.abs(np.array([p[k] for k in pins]) - fixed)) > 1e-5:
            raise ValueError('A chassis fixture support moved')
        xyz = {k:(np.asarray(p[v])-translation) @ rotation.T for k,v in mapping.items()}
        a,b = xyz['axis_in'],xyz['axis_out']
        xyz['hub'] = a + fraction*(b-a)
        fi,fo = np.array([row['force_in'],row['force_out']]) @ rotation.T
        target = row['lateral_n'] * np.array([1.,0.,0.]) + np.array([0.,0.,row['bias_n']]) @ rotation.T
        torque = np.cross(a-xyz['hub'],fi) + np.cross(b-xyz['hub'],fo)
        if (not np.isfinite([*fi, *fo, *target, *torque, row['yaw_nm']]).all()
                or np.linalg.norm(fi+fo-target) > .05 or abs(torque[2]-row['yaw_nm']) > .01):
            raise ValueError('Reconstructed hub wrench differs from the requested load')
        other = m['wheels']['FL' if corner=='FR' else 'FR']['nodes']
        cross_axis = (np.array(p[other['axis_out']])-p[other['axis_in']]) @ rotation.T
        housing_points = (np.array([p[k] for k in housing])-translation) @ rotation.T
        guide = (np.array([p[k] for k in guide_names])-translation) @ rotation.T
        xyz['housing_center'] = np.mean(housing_points,axis=0)
        housing_rotation,housing_offset = rigid_fit(housing_reference,housing_points)
        straight_guide = (np.array([n[k]['position'] for k in guide_names]) @ housing_rotation
                          + housing_offset)
        guide_axis = guide[1]-guide[0]
        guide_axis/=np.linalg.norm(guide_axis)
        rack_local = xyz['tie_inner']-guide[0]
        xyz['slider_off_guide'] = rack_local-guide_axis*(rack_local@guide_axis)
        reference_axis = rack_axis@housing_rotation
        projected = guide[0]+guide_axis*(rack_local@guide_axis)
        shift = projected-straight_guide[0]
        xyz['guide_deflection'] = shift-reference_axis*(shift@reference_axis)
        shift = xyz['tie_inner']-cad['tie_inner']
        xyz['tie_inner_off_axis'] = shift-rack_axis*(shift@rack_axis)
        housing_shift = (cad['tie_inner']@housing_rotation+housing_offset)-cad['tie_inner']
        xyz['housing_motion_at_tie'] = housing_shift-rack_axis*(housing_shift@rack_axis)
        housing_relative_tie = (xyz['tie_inner']-housing_offset)@housing_rotation.T-cad['tie_inner']
        xyz['rack_axial_motion_in_housing'] = rack_axis*(housing_relative_tie@rack_axis)
        nearby_points = (np.array([p[k] for k in front_pivots])-translation) @ rotation.T
        front_rotation,front_offset = rigid_fit(front_reference,nearby_points)
        front_shift = cad['tie_inner']@front_rotation+front_offset-cad['tie_inner']
        xyz['front_frame_motion_at_tie'] = front_shift-rack_axis*(front_shift@rack_axis)
        xyz['housing_motion_relative_front_pivots'] = xyz['housing_motion_at_tie']-xyz['front_frame_motion_at_tie']
        samples.append((xyz, angles(b-a), float(angles(cross_axis)[1]), torque))
    predictor = Predictor(m)
    stages = []
    for j, (force, moment) in enumerate(e['levels']):
        stop = e['settle_s'] + (j+1)*e['block_s']
        ids = np.flatnonzero((times >= stop-1.05) & (times < stop-.05))
        ms = [s for s in native if stop-1.05 <= s['t'] < stop-.05]
        if len(ids) < 48 or len(ms) < 15:
            raise ValueError('Missing plateau samples')
        if any(abs(data[i]['lateral_n']-force)>.01 or abs(data[i]['yaw_nm']-moment)>.001 for i in ids):
            raise ValueError('Force or moment missed its plateau')
        support_n = float(np.mean([data[i]['bias_n'] for i in ids]))
        height_error = native_height_error = None
        if 'travel_m' in e:
            height_error = 1000 * max(abs(v) for i in ids for v in data[i]['height_error_m'].values())
            if any(abs(v) >= e['vertical_limit_n'] for i in ids for v in data[i]['vertical_n'].values()):
                raise ValueError('Height fixture saturated on a measurement plateau')
            # Independently recover each target from the native motion stream and CAD datum.
            discrepancies = []
            for name, travel in e['travel_m'].items():
                axle = m['wheels'][name]['nodes']
                w = e['fractions'][name]
                target_z = m['template_definition']['hardpoints'][name]['hub'][2] + travel
                for sample in ms:
                    pos = sample['mechanism_positions']
                    hub = (1-w)*np.asarray(pos[axle['axis_in']]) + w*np.asarray(pos[axle['axis_out']])
                    discrepancies.append(abs(((hub-translation) @ rotation.T)[2] - target_z))
            native_height_error = 1000 * max(discrepancies)
        points = {k:np.array([samples[i][0][k] for i in ids]) for k in samples[0][0]}
        mean = {k:v.mean(axis=0) for k,v in points.items()}
        support_pose = mean|{'hub_axis':mean['hub']+mean['axis_out']-mean['axis_in']}
        measured_yaw_gain = fixed_height_template(support_pose,spring)['toe_deg_per_yaw_nm']
        wheel_angles = np.array([samples[i][1] for i in ids])
        travel = mean['hub'][2] - cad['hub'][2]
        rack = float(np.mean([s['rack_target_m'] for s in ms]))
        if max(abs(s['rack_target_m']-rack) for s in ms) > 1e-5:
            raise ValueError('Actuator target moved during a plateau')
        ideal = predictor.solve(corner, travel, rack)
        ideal_axis = ideal['hub_axis'] - ideal['hub']
        ideal_tie = tension_gain(ideal, [force,0.,support_n], moment*yaw_couple(ideal_axis))
        design = np.array([ideal[k] for k in pickups.INBOARD])
        measured = np.array([mean[k] for k in pickups.INBOARD])
        tie_delta = np.linalg.norm(mean['tie_outer']-mean['tie_inner'])-np.linalg.norm(cad['tie_outer']-cad['tie_inner'])
        predicted = {}
        for mode in ('design','rack','anchors','anchors_and_tie'):
            anchors = design.copy()
            if mode != 'design':
                anchors[-1] = measured[-1]
            if mode.startswith('anchors'):
                anchors[:4] = measured[:4]
            _, ang = pickups.solve(cad, anchors, travel, np.zeros(6),
                                   tie_extension_m=tie_delta if mode=='anchors_and_tie' else 0.)
            if mode == 'design' and max(abs(angle_error(ang, angles(ideal_axis*np.sign((cad['hub_axis']-cad['hub'])[0]))))) > .001:
                raise ValueError('Independent CAD linkage solutions disagree')
            predicted[mode] = float(ang[1])
        carrier = ['lower_ball','upper_ball','tie_outer']
        fit,_ = rigid_fit([cad[k] for k in carrier],[mean[k] for k in carrier])
        ca = cad['hub_axis']-cad['hub']
        predicted['upright_markers'] = float(angles(ca @ fit * np.sign(ca[0]))[1])
        native_tie = []
        hooke_errors = []
        for sample in ms:
            beams = sample['steering_loads']['tie_rods'][corner]
            if len(beams) != 1 or set(beams[0]['nodes']) != {mapping['tie_inner'], mapping['tie_outer']}:
                raise ValueError('Native steering-force sample differs from the measured link')
            beam = beams[0]
            native_tie.append(beam['elastic_force_n']+beam['damping_force_n'])
            hooke_errors.append(beam['elastic_force_n']-spring*(beam['length_m']-rest))
        stages.append(dict(force_n=force,moment_nm=moment,vertical_reaction_n=support_n,max_height_error_mm=height_error,
            max_native_height_error_mm=native_height_error, max_tie_hooke_error_n=max(map(abs,hooke_errors)),
            yaw_gain_with_measured_geometry_deg_per_nm=measured_yaw_gain,
            ideal_tie_external_wrench_n=ideal_tie,camber_deg=wheel_angles[:,0].mean(),toe_deg=wheel_angles[:,1].mean(),
            other_toe_deg=np.mean([samples[i][2] for i in ids]),hub_travel_mm=travel*1000,rack_target_mm=rack*1000,
            native_tension_n=np.mean(native_tie),tie_extension_mm=tie_delta*1000,predicted_toe_deg=predicted,
            applied_moment_nm=np.mean([samples[i][3] for i in ids],axis=0).tolist(),points_m={k:v.tolist() for k,v in mean.items()},
            toe_drift_deg=abs(np.mean(wheel_angles[:25,1])-np.mean(wheel_angles[-25:,1])),
            max_marker_drift_mm=max(np.linalg.norm(v[:25].mean(axis=0)-v[-25:].mean(axis=0))*1000 for v in points.values())))
    zero = stages[0]
    pose = predictor.solve(corner, zero['hub_travel_mm']/1000,zero['rack_target_mm']/1000)
    axis = pose['hub_axis']-pose['hub']
    reference_gain = dict(lateral_n_per_n=tension_gain(pose,[1.,0.,0.],np.zeros(3)),
                          yaw_n_per_nm=tension_gain(pose,np.zeros(3),yaw_couple(axis)))
    sources = ('job.json','completion.json','wheel-load.jsonl','motion_diagnostics.json','build_manifest.json','compiled.json')
    result = dict(job_id=job['id'],session_id=end['session_id'],physics_sha256=m['physics_sha256'],corner=corner,
                  tested_archives=tested_archives,neutral_and_brakes_released=neutral,
                  steering=e['steering'],supports=pins,vertical_force_per_hub_n=e['bias_n'],clearance_m=end['fixture_minimum_clearance_m'],
                  prescribed_travel_m=e.get('travel_m'),stages=stages,cad_tie_gain=reference_gain,tie_spring_n_m=spring,
                  source_sha256={f:hashlib.sha256((run/f).read_bytes()).hexdigest() for f in sources})
    if 'travel_m' in e:
        result['fixed_height_template'] = fixed_height_template(pose, spring)
    json.dumps(result,allow_nan=False)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=Path)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    report=summarize(a.run)
    with a.output.open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2,allow_nan=False)
