"""Identify incremental front toe compliance from pure loads and predict combined loads."""
import argparse
import json
from pathlib import Path

import numpy as np


TOE_LIMIT_DEG = 0.5
HEIGHT_LIMIT_MM = 0.1
TOE_DRIFT_LIMIT_DEG = .02
POINTS = ('housing_motion_at_tie','front_frame_motion_at_tie',
          'housing_motion_relative_front_pivots','slider_off_guide','guide_deflection',
          'rack_axial_motion_in_housing')


def stage_deltas(report):
    result = []
    if not report['neutral_and_brakes_released']:
        raise ValueError('Fit requires the neutral suspension fixture')
    for row in report['stages']:
        if row['max_native_height_error_mm'] > HEIGHT_LIMIT_MM or row['toe_drift_deg'] > TOE_DRIFT_LIMIT_DEG:
            raise ValueError('A stage exceeded the height or toe drift limit')
        fx, mz = row['force_n'], row['moment_nm']
        if fx == mz == 0:
            zero = row
            continue
        shifts = {p:(1000*(np.array(row['points_m'][p])-zero['points_m'][p])).tolist()
                  for p in POINTS}
        result.append(dict(lateral_n=fx,moment_nm=mz,points_delta_mm=shifts,
                           toe_deg=row['toe_deg']-zero['toe_deg'],
                           tie_n=row['native_tension_n']-zero['native_tension_n'],
                           yaw_gain_ratio=row['yaw_gain_with_measured_geometry_deg_per_nm']
                                          /zero['yaw_gain_with_measured_geometry_deg_per_nm'],
                           fixed_height_toe_deg=row['predicted_toe_deg']['anchors_and_tie']
                                               -zero['predicted_toe_deg']['anchors_and_tie']))
    return result


def compare(pure, combined):
    for key in ('corner','steering','supports','prescribed_travel_m','tested_archives'):
        if pure[key] != combined[key]:
            raise ValueError(f'Fit and holdout use different {key}')
    training = stage_deltas(pure)
    holdout = stage_deltas(combined)
    test_x = np.array([[r['lateral_n']/1000,r['moment_nm']] for r in holdout])
    train_x = np.array([[r['lateral_n']/1000,r['moment_nm']] for r in training])
    if not (np.linalg.matrix_rank(train_x)==2 and np.all(np.count_nonzero(train_x,axis=1)==1)
            and np.all(np.count_nonzero(test_x,axis=1)==2)):
        raise ValueError('Need two independent pure load axes and a mixed load holdout')
    fit = np.linalg.lstsq(train_x,[r['toe_deg'] for r in training],rcond=None)[0]
    tie_fit = np.linalg.lstsq(train_x,[r['tie_n'] for r in training],rcond=None)[0]
    linear_toe = test_x@fit
    pure_response = []
    for i in range(2):
        active = np.flatnonzero(train_x[:,i])
        levels = sorted([(0.,0.),*[(train_x[j,i],training[j]['toe_deg']) for j in active]])
        x,y = np.array(levels).T
        if np.min(test_x[:,i]) < x[0] or np.max(test_x[:,i]) > x[-1]:
            raise ValueError('Combined load goes beyond the pure sweeps')
        pure_response.append(np.interp(test_x[:,i],x,y))
    gains = sorted([(0.,1.),*[(r['lateral_n']/1000,r['yaw_gain_ratio']) for r in training if r['moment_nm']==0]])
    force,shape = np.array(gains).T
    # Scale the yaw response by the change in geometric leverage under
    # lateral loading. The multiplier uses pure lateral poses exclusively.
    adjusted_toe = pure_response[0]+pure_response[1]*np.interp(test_x[:,0],force,shape)
    for row,l,a,g,t in zip(holdout,linear_toe,sum(pure_response),adjusted_toe,test_x@tie_fit):
        row.update(linear_toe_deg=l,additive_toe_deg=a,linear_tie_n=t,
                   geometry_adjusted_toe_deg=g,linear_toe_error_deg=l-row['toe_deg'],
                   additive_toe_error_deg=a-row['toe_deg'],geometry_adjusted_toe_error_deg=g-row['toe_deg'])
    largest = lambda key: max(abs(row[key]) for row in holdout)
    return dict(corner=pure['corner'],archive=pure['tested_archives'],
                toe_gain_deg_per_kn_nm=fit.tolist(),tie_gain_n_per_kn_nm=tie_fit.tolist(),
                cad_elastic_tie_toe_gain_deg_per_kn_nm=[pure['fixed_height_template'][name]
                    for name in ('toe_deg_per_lateral_kn','toe_deg_per_yaw_nm')],
                training=training,holdout=holdout,linear_peak_error_deg=largest('linear_toe_error_deg'),
                additive_peak_error_deg=largest('additive_toe_error_deg'),
                geometry_adjusted_peak_error_deg=largest('geometry_adjusted_toe_error_deg'),
                toe_target_deg=TOE_LIMIT_DEG)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('left_pure','left_combined','right_pure','right_combined','out'):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    def load(path):return json.loads(path.read_bytes())
    results = [compare(load(pure),load(combined)) for pure,combined in (
        (args.left_pure,args.left_combined),(args.right_pure,args.right_combined))]
    args.out.write_text(json.dumps(results,indent=2,allow_nan=False),encoding='utf-8')
    for row in results:
        print(row['corner'],f"linear worst toe error {row['linear_peak_error_deg']:.3f} deg,",
              f"sum of pure curves {row['additive_peak_error_deg']:.3f} deg,",
              f"geometry-adjusted {row['geometry_adjusted_peak_error_deg']:.3f} deg")


if __name__=='__main__':
    main()
