"""Summarize this Mochi campaign's driving, tire, geometry and onset evidence."""
import argparse
import json
from pathlib import Path
import numpy as np
from compare import channels, compare, series


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ('scores','prediction','validation','geometry','onset','frame','checks','protocol','rigid','one_mode','out'):
        parser.add_argument(k,type=Path)
    parser.add_argument('--hub',type=Path,required=True)
    a=parser.parse_args()
    def read(p):return json.loads(p.read_bytes())
    score=read(a.scores);fit=read(a.validation);diag=read(a.geometry);onset=read(a.onset)['runs']
    frame=read(a.frame);check=read(a.checks);protocol=read(a.protocol);families={c['id']:c['family'] for c in protocol['cases']}
    ref=score['reference_events'];native=score['native_events'];hubs=read(a.hub)
    lines=['# Mochi 10 hp driving verification','',
           'The Small Grid campaign used 14 maneuvers in two repeats. The archive SHA-256 was '+protocol['baseline_sha256']+'.',
           f"The gate checked entry speed, commanded inputs, sample continuity, structural damage and which wheels crossed each obstacle. {len(native)} native traces passed.",
           'The following scores measure agreement with declared virtual vehicles. Physical tire and vehicle qualification remain open.','',
           '## Driving response at a common chassis datum','',
           '| Event | BeamNG repeats | CAD mass, assumed tire | Matched mass, assumed tire | Matched mass, carriage tire |',
           '|---|---:|---:|---:|---:|']
    cases=[('circle_left','radius_m','Left circle radius (m)'),('circle_right','radius_m','Right circle radius (m)'),
           ('step_left_6','yaw_before_release_deg_s','6 m/s left step, yaw before release (deg/s)'),
           ('bump_left','peak_roll_deg','Left bumps, peak roll magnitude (deg)'),
           ('launch','launch_time_s','30 m launch time (s)'),('brake','stopping_distance_m','6 m/s braking distance to sustained 0.3 m/s (m)'),
           ('brake_turn','end_speed_m_s','Combined holdout final forward speed (m/s)')]
    for case,metric,title in cases:
        vals=[native[f'{case}-{i}'].get(metric,np.nan) for i in (1,2)]
        refs=[ref.get(f'{g}-{case}',{}).get(metric,np.nan) for g in ('cad-nominal','matched-nominal','matched-native_tire')]
        lines.append(f'| {title} | {vals[0]:.2f} / {vals[1]:.2f} | '+' | '.join(f'{v:.2f}' for v in refs)+' |')
    lines+=['','The CAD components total 241.97 kg. The matched build totals 342.80 kg, including 100.82 kg of documented numerical support mass. The CAD-mass reference reapplies the authored preload rule at its own static loads. A fixed-preload variant holds preload constant during the mass change.',
            '','## Tolerance-normalized RMS','',
            '| Reference | Steering | Ride | Propulsion | Braking | Combined holdout | Overall | Cases |',
            '|---|---:|---:|---:|---:|---:|---:|---:|']
    descriptions={'cad-nominal':'CAD mass, assumed tire','matched-nominal':'Matched mass, assumed tire',
                  'matched-native_tire':'Matched mass, carriage tire','cad-native_tire':'CAD mass, carriage tire',
                  'cad_fixed_preload-nominal':'CAD mass, build preload, assumed tire'}
    for name,label in descriptions.items():
        r=score['summary'][name];vals=[r['family_rms'].get(k,np.nan) for k in ('steering','ride','propulsion','braking','holdout')]
        lines.append('| '+label+' | '+' | '.join(f'{v:.2f}' for v in vals+[r['screen_rms']])+f" | {r['coverage']}/{r['required']} |")
    r=score['summary']['matched-nominal'];w=r['worst'][1]
    metric={'lateral_m':'lateral path (m)','speed_m_s':'speed (m/s)','yaw_rate_deg_s':'yaw rate (deg/s)'}.get(w['channel'],w['channel'])
    lines+=['',f"The largest matched-mass nominal peak was in {metric}. Its error was {w['peak']:.2f} at {w['time']:.2f} s in {w['case']}, against a tolerance of {w['tolerance']:.2f}.",
            'The JSON records every signed bias, RMS, peak and timestamp, repeat comparison, invalid event and tire-domain flag. An overall RMS of one corresponds to one tolerance unit.',
            ('Excluded from full-suite scoring after input and numerical checks: '+', '.join(score['unusable'])+'.') if score['unusable'] else 'All modeled cases met the input and numerical screens.',
            '','## Tire attribution','',
            'The selection review specifies a 22-inch GBC XC Master front and ITP Mud Lite SP rear. It supplies no measured lateral or longitudinal force surfaces. The reviewed build uses the same friction, pressure and tread construction coefficients front and rear. The hub masses differ. [Team tire selection, slides 12–13](https://docs.google.com/presentation/d/1p7e_xoJ6tVKVq3K5iPfiybDUsbTXQGyfJqxun7JAE2U/edit?usp=drivesdk)',
            'The manufacturer pages provide size, construction and rated-load information. Neither reviewed page supplies a combined-slip force dataset for these tests. [GBC XC-Master](https://gbctires.com/products/xc-master) · [ITP Mud Lite series](https://www.itptires.com/our-products/product-detail/mud-lite/)',
            '','The corrected force carriage holds one pressure wheel at 12 psi on Small Grid. Pure lateral tests free-roll. Fit windows require steady spin, force direction agreement, limited cross-axis reaction and axle attitude within the declared fixture screen. The table uses achieved slip and measured load. Mixed-slip force and relaxation are provisional.',
            '',f"Accepted {sum(v['eligible'] for v in fit['eligibility'])} of {len(fit['eligibility'])} pure-slip windows. The frozen law fingerprint is {fit['law_sha256']}.",
            '','| Untouched conditions | Windows | Longitudinal RMS error (N) | Lateral RMS error (N) |',
            '|---|---:|---:|---:|']
    for key,title in [('combined','Mixed slip at 3 and 6 m/s'),('unseen_speed','4 m/s with previously unused slip settings, including 825 N')]:
        rows=[r for r in fit['checks'] if r['kind']==key]
        rms=np.sqrt(np.mean([[r['error_fx_N']**2,r['error_fy_N']**2] for r in rows],axis=0))
        lines.append(f'| {title} | {len(rows)} | {rms[0]:.1f} | {rms[1]:.1f} |')
    screens=fit['validation_screens'];good=sum(v['passed'] for v in screens)
    lines+=['',f"{good}/{len(screens)} axle-by-test groups passed the predeclared 0.15 RMS force/load limit in both directions. Each cell's actual slip coverage and all rejected windows are recorded in the fit."]
    for r in fit['transient_checks']:
        fx,fy=r['rms_over_load']
        lines.append(f"At 4 m/s the {r['axle']} transient force errors over the first 0.10–1.00 s of each change were {fx:.0%} longitudinal and {fy:.0%} lateral relative to measured vertical load (RMS).")
    lines+=['','The original narrow carriage produced an apparent decline in lateral force as slip increased. It also held wheel speed during lateral sweeps. The corrected wide-guide carriage measures axle attitude and lets the wheel free-roll. The first carriage result is withdrawn.',
            '','The table clamps outside the two tested speeds, two loads and measured slip ranges. The JSON reports the fraction outside each boundary by maneuver. Whole-vehicle attribution in those periods is extrapolative.',
            '','The following ranges come from five assumed tire sets at the same matched mass. They describe sensitivity to the chosen inputs. Physical uncertainty also includes unmeasured damper, CVT and surface behavior.',
            '','| Event | Minimum | Maximum |','|---|---:|---:|']
    for case,metric,title in cases:
        vals=[ref.get(f'matched-{j}-{case}',{}).get(metric,np.nan) for j in ('nominal','front_soft','rear_soft','both_soft','both_stiff')]
        lines.append(f'| {title} | {np.nanmin(vals):.2f} | {np.nanmax(vals):.2f} |')
    lines+=['','## Corner geometry and numerical checks','',
            '| Left bump, FL at original toe-error peak | Commanded rack | Actual rack displacement | Actual pickups | Actual tie length too |',
            '|---|---:|---:|---:|---:|']
    for k in (1,2):
        d=diag[f'bump_left-{k}']['FL']['original_peak']
        lines.append(f'| Repeat {k} | '+' | '.join(f"{d[x]:.2f}°" for x in ('error_command_deg','error_rack_deg','error_pickups_deg','error_tie_length_deg'))+' |')
    qualified=bool(hubs) and all(r.get('gearbox')=='neutral' and r.get('max_brake_torque_Nm',np.inf)<=.1 for r in hubs)
    if qualified:
        lines+=['','The airborne hub fixture applied vertical forces at each hub with the gearbox in neutral and the service and parking brakes released.',
                '','| Imposed change at one hub | CAD travel change (mm) | Native travel changes, repeats (mm) |',
                '|---|---:|---:|']
        tests={}
        for rep in sorted({r['repeat'] for r in hubs}):
            plateaus=sorted((r for r in hubs if r['repeat']==rep),key=lambda r:r['level'])
            rest=plateaus[0]
            for row in plateaus[1:]:
                changes=np.array(row['loads_N'])-rest['loads_N']
                moved=np.flatnonzero(~np.isclose(changes,0))
                if len(moved)==0:
                    rest=row
                if len(moved)==1:
                    i=moved[0]
                    key=(('FL','FR','RL','RR')[i],round(changes[i]))
                    tests.setdefault(key,[]).append([row[k][i]-rest[k][i] for k in ('reference_mm','measured_mm')])
        for (corner,load),trials in tests.items():
            measured=' / '.join(f'{v:+.1f}' for _,v in trials)
            lines.append(f'| {corner} {load:+d} N | {trials[0][0]:+.1f} | {measured} |')
        spread=max(max(r['variation_mm']) for r in hubs)
        lines+=['',f'The maximum final-second travel range was {spread:.2f} mm across the {len(hubs)} plateaus.']
    else:
        lines+=['','The archived hub fixture did not verify neutral and released brakes at the load plateaus. Its results are excluded from the suspension comparison.']
    modes=frame['cases'][-1];e=check['max_midpoint_errors']
    lines+=['',f"Mid-cell CAD checks gave maximum toe and camber interpolation errors of {e['toe_deg']:.3f}° and {e['camber_deg']:.3f}°. The largest hub-coordinate error was {max(e['hub_xy_mm']):.2f} mm. Validation against an independently measured or SolidWorks-driven mate sweep is still open.",
            '',f"The independent no-side-slip wheel-direction fit gave a {check['geometric_circle']['-0.9']['datum_radius_m']:.2f} m left radius at design ride height. The four wheel directions have finite geometric scrub.",
            '',f"The free-free welded assembly retained 18 elastic modes in the four vertical mount coordinates, with a residual static correction. The first frequency was {modes['first_hz'][0]:.2f} Hz at four elements per original span. The retained modes captured {modes['modal_fraction']:.1%} of the static warp compliance. The 64 tube bodies and eight welded sheets carry {modes['mass_kg']:.2f} kg. Relative to their CAD mass properties, the assembled CG differs by {1000*modes['cg_error_m']:.1f} mm and the inertia tensor by {modes['inertia_relative_error']:.2%} in Frobenius norm. The assumed 3% modal damping, omitted accessory participation and condensed panel motion limit modal qualification."]
    numerical=[]
    for k,v in score['convergence'].items():
        for ch,x in v.items():numerical.append((x['rms']/x['tolerance'],k,ch))
    n=max(numerical);lines+=['',f'Adaptive time-step refinement started at 1 ms. Among admitted traces, the worst last halving changed a driving channel by {n[0]:.3f} RMS tolerance units ({n[1]}, {n[2]}). The refinement limit was 0.10 tolerance units, including the timed launch and stopping-distance events.']
    for group,name in [(a.rigid,'Rigid frame'),(a.one_mode,'One elastic mode plus residual')]:
        maximum=(0,'','')
        for case,family in families.items():
            file=f'matched-nominal-{case}-1000.csv'
            values=compare(series(group/file),series(a.prediction/file),channels(family),protocol['tolerances'])
            maximum=max(maximum,max((v['rms']/v['tolerance'],case,k) for k,v in values.items()))
        lines.append(f'{name} versus 18 modes changed the largest driving-channel RMS by {maximum[0]:.3f} tolerance units ({maximum[1]}, {maximum[2]}).')
    lines+=['','## Damage onset on flat landings','',
            '| Extra spawn height (m) | Structural breaks / repeats | Surviving-beam residual ≥0.2% / repeats |','|---|---:|---:|']
    for h in sorted({r['extra_drop_m'] for r in onset}):
        g=[r for r in onset if r['extra_drop_m']==h]
        lines.append(f"| {h:.2f} | {sum(r['broken'] for r in g)}/{len(g)} | {sum(r['permanent_set'] for r in g)}/{len(g)} |")
    lines+=['','The first recorded broken set included a left gusset-panel mount. The detector sampled break state at 50 Hz, so the order of breaks inside the sample is unresolved. No surviving monitored structural beam exceeded the residual screen. Physical landing onset and first material yield need matched load, material failure location and unloading evidence.',
            '','## Physical qualification still open','',
            'For the front and rear tire separately, the highest-value data are wheel force versus slip at measured pressure, vertical load and camber on the target surface, plus radial load–deflection and a transient step. Hold out a combined slip condition and a vehicle maneuver. A measured skidpad or braking trace can qualify that maneuver while leaving the individual tire forces underdetermined.',
            '','The Oregon deck reports a 574 lb curb mass and 132 in outside turning radius. The CVT workbook reports a 4.669 s mean for 30 m in setup 4. The curb equipment, driver, outside-radius convention, tire pressure, CVT hardware and timing gates require reconciliation before comparison with these runs. [Oregon vehicle review, slide 3](https://docs.google.com/presentation/d/1qemqKxpEGZ2p1YI8XyyGDJft-u6h0Ul_eRfcPgGrKzI/edit?usp=drivesdk) · [CVT workbook, setup 4](https://docs.google.com/spreadsheets/d/16VkuoPE55YSEAQMk1SyMRO1UMH84Ggd930pCmsmn5xc/edit?usp=drivesdk)']
    a.out.write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
