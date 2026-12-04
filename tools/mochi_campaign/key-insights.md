# Mochi driving campaign key insights

These are decision-changing findings. The linked evidence lives in the owner's local campaign archive.

## Frame, fracture and stability

- In the isolated three-point upright fixture, stock toe/camber coupling exceeded Mochi at the front (0.296 vs 0.169) and was lower at the rear (0.042 vs 0.152). Adjusting existing rear spring rates reached 0.041 at fixed direct compliances, mass and inertia. [Couple tests](../../artifacts/mochi-driving-campaign/upright-angular-independence-20261201/angular-results.json) and [fixed-mass trial](../../artifacts/mochi-driving-campaign/upright-angular-independence-20261201/fixed-mass-trial.json)

- In native Drive, fixed-mass rear-left retuning reduced isolated toe/camber coupling by 73%, increased hub-load toe by 0.0029–0.0032° at three heights, and worsened left path by 43 mm. [Rear upright A/B](../../artifacts/mochi-driving-campaign/rear-upright-drive-ab-20261201/rear-upright-drive-ab.md)

- With source-centered arm mass, removing all four arm springs and dampers still exceeded the timestep ceiling. [Three-port bound](../../artifacts/mochi-driving-campaign/upper-arm-source-20261201/report.md)

- Halving one beam’s large-extension spring increased native overload stroke from 6.95 to 9.04 mm at 1×/s, while first set shifted just 0.010× road load in the same pickup bar. [Two ramp rates and unloading](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/results.md)

- With measured wheel squeeze, the frozen upright lowered outside-front native first set from 15.23× to 14.34× road load at both ramp rates. A neighboring torsion bar set first. [Native upright ramps](../../artifacts/mochi-driving-campaign/upright-cad-driving-20261201/native-first-set.md)

- All 172 measurable frame beams with resolved predicted overload stroke took that stroke sign in at least one recorded turn. [Signed lengths and overload assumption](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/signed-frame-stroke.json)

- Under measured left-turn loads the accepted frame reproduced held front-pivot motion within 0.015 mm RMS. Substituting CAD compliance moved the conditional path prediction 0.62–0.70 m toward the reference. [Held forces](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/held-load.json) · [Transient replay](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/elastic-path.json)
- Two additional upper-front angular rows gained 17.3 mm left and 32.5 mm right against both path references but exceeded the 200 N steering-only wheel-load gate at three corners. [Path A/B](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/paired-path.json) · [Gates](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/isolated-verdict.json)
- Independent 40 ms wheel momentum measured a 201 N rear-right difference during steering; mean vertical force closure stayed within 0.40 N on both builds. [Force witness](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/paired-impulse-score.json)

- Two upper-pickup torsion bars reduced outside wheel-heading error by ≥0.146° left and ≥0.164° right at 6 m/s (rounded). All 14 Drive maneuvers passed. [Frozen comparison](../../artifacts/mochi-driving-campaign/sealed-angular-20261201/decision.json)
- At the CAD first-yield span the nearest sealed node is 28.3 mm from the axis (tube radius 15.9 mm), and the longest single beam overlap covers 9.1% of the span. [Member coverage](../../artifacts/mochi-driving-campaign/angular-bay-20261201/member-coverage.json)
- At that span, six ideal tube-end observations cut axial stress sensitivity to hypothetical 1 µm coordinate noise from 421 MPa to under 0.68 MPa in the span transfer. [Section reconstruction](../../artifacts/mochi-driving-campaign/angular-bay-20261201/member-observability.json)

- The upper angular support took a permanent set at 5.43× or 7.30× road load across two ramp rates, 1.12 m from the CAD first-yield station even when its load matched. [Six Drive ramps](../../artifacts/mochi-driving-campaign/angular-bay-20261201/onset-comparison.json)
- Twelve pinned-frame ramps reproduced each rate: right steer first set a different beam at 11.899x on the slowest ramp; left steer consistently set the pickup bar near 13.23x. All missed the CAD station by at least 0.90 m. [Matched load and unloading](../../artifacts/mochi-driving-campaign/frame-first-set-comparison-20261201/frame-first-set.md)

- Transferring front pickup forces through the paired CAD plates' tube contacts changed steering-load work by under 4% and preserved the first-yield member in every rigid-transfer sensitivity. [Eight front pivots](../../artifacts/mochi-driving-campaign/angular-bay-20261201/contact-transfer.json)

- At 2 kHz one native torsion bar reproduced CAD-rate static twist within 0.005% and two fixture frequencies within 1.09% with declared attached inertia. [Drive coupon](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/native-twist-cell-step-score.json)

- Stock survived with a higher intact axial frequency than Mochi (554 vs 359 Hz); strength-only edits reversed pull behavior at identical elastic matrices. [Compiled-frame screen](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/elastic-screen.json)
- Retaining twist on 11 CAD-selected bodies recovered mirrored frame compliance within 4.9%, both static fixtures, and nominal yield location in the offline reduction. [Held-out frame loads](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/robust-twist-score.json) / [Yield](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/robust-twist-onset.json)

- At 6 m/s right-turn load, cutting the first native yield row raised Drive frame compliance 0.64%; cutting the CAD-critical span at a different site raised predicted compliance 44–53%. [Matched loads and cuts](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/report.md)

- Protecting only Mochi's 35 pulled-node strengths kept all 358 frame nodes connected and peak speed below 205 m/s twice, despite 331-348 other broken frame beams. [Mochi strength transfer](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/transfer-score.json)

- The pulled Mochi node ranks at the 97th percentile for beam count and 48th for weakest-axis stiffness; the sealed frame medians are 3 beams per node versus 12 on stock. [Whole-frame audit](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/local-direction-distribution.json)

- With two 1 kg masses and the same impulse in Tech, a 165 kN/m native beam stayed within 1.76 mm while the exact-position Lua spring matched a one-step-delayed recurrence within 0.11 micrometres RMS. [Matched spring coupon](../../artifacts/mochi-driving-campaign/steering-bay-20261201/force-probe-score.json)

- On the same right-turn load pattern, isolated Drive frame rest length first changed at 11.89-11.90 times road load versus 5.40-5.45 for CAD tube yield, 0.90 m away. [Onset ramp](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/right-turn-onset-comparison.json)
- The stock crawler retained all eight pulled-node frame connections, but changing only their breaking strength drove the same pull above 1,000 m/s. [Stock comparison](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/report.md)
- After Mochi lost every beam at the pulled node, immediate actuator release avoided the 1,000 m/s cutoff in both repeats despite extensive damage. [Stock comparison](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/report.md)
- Tube bending, shear and twist carry 76–80% of CAD frame strain energy under the measured 6 m/s steering loads. [Stock comparison](../../artifacts/mochi-driving-campaign/stock-tube-comparison-20261201/report.md)

- The four-corner pickup correction reduced driven rear camber from 9.20° to 1.43° and survived the 0.65 m landing intact. [Pickup verification][pickup]
- Scripted pulls broke 401–544 beams without an instability flag; a nearly detached node still moved at 17.1 m/s late in one run. [Pulls][pickup]
- The cantilever coupon matched the offline spring graph within 0.11% in transverse displacement; both shared the larger error against the steel tube. [Coupon][coupon]
- Aft reinforcement passed 14/14 fitted and 16/20 moved static cases, then lost inherited fracture-witness beams at 3 ms after spawning. [Spawn audit][spawn]
- Retuned witness beams triggered torsion-bar losses; 0.050 kg shock-top nodes under unchanged filtered dampers drove the violent oscillation. [Isolated tests][spawn]
- Measured turn loads reproduced native pickup displacement within 0.038 mm RMS offline; the CAD frame deflected substantially less. [Road replay][frame]
- The lower-pickup load path exceeds the existing route catalog’s stiffness capacity at the 2,000 Hz limit; further rate fitting needs a different representation. [Capacity bound][capacity]

## Steering and tires

- Fully matched 3 m/s front mixed-slip repeats straddled 0.15 lateral RMS (0.13940 and 0.15095). Three direct replays of the achieved points ranged from 0.13636 to 0.14959. [Drive repeats](../../artifacts/mochi-driving-campaign/front-tire-road-transfer-20261201/front-tire-road-transfer.md)

- The carriage refit passed every 4 m/s force group, missed 3 m/s front mixed slip at 0.15086, and missed a force axis at every wheel in both held turns with the campaign radius. [Carriage and driving scores](../../artifacts/mochi-driving-campaign/tire-force-attribution-20261201/tire-force-attribution.md)

- With recorded left-turn wheel loads, the coupled front corner moved elastic toe toward all 324 CAD cases by 0.042? FL and 0.033? FR. [Held wheel loads](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/held-wheel-load-replay.json)

- An ideal rack housing following the two drawing-matched rails reduced replay path error by 0.285?0.333 m left and 0.247?0.273 m right; mount compliance remains unmeasured. [Two load maps](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/checkpoint.json) [CAD screen](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-image-tube-screen.json)

- The upper-arm elasticity trial gained 5.03 mm of left path but lost 0.00275 degrees of protected left heading across 20 intact Drive recordings. [Paired score](../../artifacts/mochi-driving-campaign/upper-arm-elastic-driving-20261201/isolated-driving-decision.json)
- In the stock Aurata, reducing only the upright-side tie node from 5.0 to 3.75 kg broke the unloaded tie twice. A 25% rack-side reduction preserved the 71.22 kN deformation onset. [Drive endpoint controls](../../artifacts/mochi-driving-campaign/stock-utv-front-20261201/report.md)
- Under the same 1 kN axial load, the stock Aurata and accepted Mochi rack guides moved 0.024 and 0.481 mm relative to their frame parents. [Eight native rack runs](../../artifacts/mochi-driving-campaign/stock-utv-front-20261201/native-rack.json)
- At 6.05 m/s and 1.80 kN front load, disconnecting front drive restored 43 mm of shock rebound clearance on the accepted-derived car. [Native A/B and shaft power](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/accepted-front-drive-reaction.md)

- At coast entry the accepted car and matched plant carried 1.71 kN at the front axle but differed by 65 mm in reported front travel. [Entry state and prior torque intervention](../../artifacts/mochi-driving-campaign/tie-rod-constrained-20261201/report.md)

- A 50 ms steering delay moved the accepted path 235 mm left-turn and 222 mm right-turn, with zero within-setting repeat spread. [Controlled onset and ordinary repeats](../../artifacts/mochi-driving-campaign/tie-rod-constrained-20261201/report.md)

- The 2.08% tie trial gained 4.67 mm left on deterministic repeats. In the 56-record ordinary batch, conservative left gain was −74/−72 mm against CAD/matched references, with zero damage and all other gates passing. [Both driving decisions and clocks](../../artifacts/mochi-driving-campaign/tie-rod-constrained-20261201/report.md)
- The registered upper-arm solids matched 193/193 installed cylindrical faces. The provisional 1.39 kg target versus 2.06–2.07 kg accepted cannot preserve mirrored mass placement and the existing timestep ceiling on three nodes. [Geometry, mass sources and full-operator bounds](../../artifacts/mochi-driving-campaign/upper-arm-source-20261201/report.md)
- All six upper-arm carbon tubes measured 1.397 mm wall. At comparator carbon density the 2 mm sheet assumption adds 44 g per arm on the tubes, while the combined steel-sheet model adds about 0.68 kg per arm against the registered solids. [Measured faces and checked wrap volumes](../../artifacts/mochi-driving-campaign/upper-arm-wrap-20261201/report.md)
- At zero dedicated damping, an 8% tie spring increase gained 17.50/20.92 mm left/right. The combined edit retained both gains and exceeded load limits at a second spawn height. [Tie isolation and height holdout](../../artifacts/mochi-driving-campaign/tie-rod-elastic-20261201/report.md)
- The 40 ms right-rear contact load reached its largest unloading 0.221 s after steer release for both stiffer ties (402 N) and a height-only perturbation (242 N). [Independent wheel forces](../../artifacts/mochi-driving-campaign/beam-order-null-20261201/report.md)
- For the 2.08% tie change, endpoint interpolation predicted 2.66 mm left gain and the held-load replay predicted 6.48–6.96 mm. Replay overpredicted the larger edit by 7.92–9.68 mm. [Frozen left replay](../../artifacts/campaign-dev/runs/constrained-left-replay-20261201-161554-c6d5d77f/left-crosscheck.json)
- A measured 9.954 µm spawn-height change on the identical accepted archive produced a repeatable 436 N cached steering-load difference; permuting ordinary beam rows changed every scored channel by zero. [Native controls](../../artifacts/mochi-driving-campaign/beam-order-null-20261201/report.md)
- Two stiffer tie beams preserved the exact 2 kHz assembled timestep matrix and improved both native paths (16/23 mm), but steering and braking exceeded the 200 N wheel-load gate. [CAD source and native decision](../../artifacts/mochi-driving-campaign/tie-rod-elastic-20261201/report.md)
- The lower-arm trial gained 30 mm left and 7 mm right in Drive, but failed the 200 N load gate in steering (431 N rear right) and braking (293 N front right). [Native decision](../../artifacts/mochi-driving-campaign/lower-wishbone-driving-20261201/isolated-driving-decision.json)
- At held-out 4 m/s, stock friction settings increased front/rear lateral RMS error from 0.510/0.488 to 0.543/0.521 of wheel load. [All 18 carriage recordings](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/results.md)
- The accepted lower arm was about 27× softer in front pivot-to-ball extension and 5.6× stiffer in hinge twist than a conditional welded-tube CAD model. [Geometry, assumptions and frozen driving trial](../../artifacts/mochi-driving-campaign/lower-wishbone-driving-20261201/report.md)
- At 3 m/s, copying stock load-sensitive friction increased lateral RMS error against the reduced law on both axles (front 0.344 to 0.394, rear 0.315 to 0.363 of wheel load). [Native carriage scores](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/results.md)
- The frozen firm-road law passed both force screens in 14 of 14 free-roll groups and zero of 42 force-generating groups on the archived carriage. [Operating conditions](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/tire-domain.json)
- At identical rack command, changing the assumed clamp region from three to six frame stations per side reversed the predicted right-turn path benefit. [Local housing replay](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/local-rack-replay.json)
- Restoring the original total front-corner mass at the lighter trial’s distribution worsened left path by 16 mm and still failed the straight-braking load limit. [Paired native decision](../../artifacts/mochi-driving-campaign/upright-matched-shape-20261201/isolated-driving-decision.json)

- With the housing unloaded and rigid, measured frame-parent warp alone produced 137–138 N at the most loaded rack parent in the held 6 m/s turns (mean of sample maxima). [Forty-spring reconstruction](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/rack-work.json)
- Mochi uses the shipped off-road pressure-wheel reinforcement pattern, but omits the stock comparators' load-sensitive friction settings. The archived sealed wheel measured about three times the firm reference's radial stiffness. [Stock audit and carriage evidence](../../artifacts/mochi-driving-campaign/rack-frame-tire-review-20261201/report.md)

- The accepted project saves the 141-body Tabs group as fixed to the frame. The rack housing has a separate attachment. [Saved assignments](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/tab-frame-assignment.json)
- Upright stiffening gained 9.40 mm of left path but exceeded the 200 N straight-braking limit at 344.84 N front right; the independent 40 ms momentum check measured 90.90 N. [Driving decision](../../artifacts/mochi-driving-campaign/upright-cad-driving-20261201/isolated-driving-decision.json) ? [Impulse check](../../artifacts/mochi-driving-campaign/upright-cad-driving-20261201/paired-impulse-score.json)
- A 7.700 mm command delivered 7.439/7.418 mm inside the housing and 7.245/7.220 mm relative to the front pivots in held left/right turns. [Native stroke](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-stroke.json)
- The CAD steering column bends 35 degrees through one universal joint; a handwheel fraction and the fixed rack-stroke command describe different inputs. [CAD axes and phase bounds](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/column-transfer.json)
- Removing 6.43 kg at the front uprights improved native left/right path error by 46/167 mm and heading by 0.143/0.130 degrees, but changed front straight-braking travel by 31?32 mm (10 mm limit). [Driving decision](../../artifacts/mochi-driving-campaign/upright-mass-driving-20261201/isolated-driving-decision.json)
- Under matched left-turn loads the two front JBeam uprights deflected 0.22–0.25° in heading and the CAD solid about 0.03°. The pressure wheel separately squeezed each virtual axle pair by 0.93–0.94 kN. [Matched compliance](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/upright-driving-compliance-5mm.json)

- The alternate upper-front support passed isolated steering loads and improved right-turn path by 62.7 mm, but widened the left path by 29.2 mm and exceeded straight-brake wheel-load and travel limits. [Paired turns](../../artifacts/mochi-driving-campaign/upper-pickup-onset-screen-20261201/paired-path.json) · [Isolated gates](../../artifacts/mochi-driving-campaign/upper-pickup-onset-screen-20261201/isolated-verdict.json)
- Replaying accepted transient loads and suspension poses predicted both upper-front modes would gain 21–26 mm on the left, while their measured path changes had opposite signs. [Transient forecast](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/transient-mode-path.json)
- At common measured speed, restoring only the modeled off-axis rack contribution increased inward path by 0.49–0.60 m; front pickup restoration gave 0.63–0.78 m. [Conditional axle replay](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/axle-path.json)
- Weighting individual parent motion by the 40 rack attachments reduced unexplained housing motion to 0.114/0.119 mm left/right. The unweighted rigid fit had attributed 0.387/0.406 mm to the housing. [Measured motion](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-attribution.json) · [Weighted transfer](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-parent-warp.json)
- In the accepted 6 m/s turns, suspension pickup nodes carried 99.0/99.1% of the roughly 1 kN axial rack reaction; the team documents a pair of clamped tabs welded to diagonal tubes. [Native forces](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-force.json) · [Attachment audit and source](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-mount-contract.json)
- Under the same maneuver loads, substituting CAD parent motion through the rack's actual attachment stiffness recovered 87–94 mm left and 77–88 mm right in conditional path replay. [Two mass references and two transfer maps](../../artifacts/mochi-driving-campaign/upper-pickup-driving-followup-20261201/rack-parent-path.json)
- Preserving measured rack-mount compliance while moving its reactions to the documented diagonals changed left path by -9 to +4 mm and right by -22 to +4 mm. [Evidence](../../artifacts/mochi-driving-campaign/rack-two-rail-load-path-20261201/matched-road-replay.json)
- Four component replays missed all four native left-turn gain ranges. Even measured heading, speed and normal loads predicted the wrong right-turn sign for two candidates. [Evidence](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/right-turn-input-substitution.json)
- In the held-left static corner, the first outside-front upright row reached its threshold at 9.46 to 9.65 times road load for the accepted build and 8.77 to 8.84 times for the coupled build across two damper constraints. [Evidence](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/first-set-transfer.json)
- The coupled front corner gained 52 mm left and 39 mm right in Drive; straight braking exceeded the front travel limit by 12 to 14 mm. [Paired decision](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/isolated-driving-decision.json)
- With both fronts freewheeling, the coupled change shifted front brake travel by at most 4.0 mm. The 229 N front-left cached load peak measured 52 N over 40 ms by wheel momentum. [Drive-state A/B](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/front-drive-state-decision.json) and [force check](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/free-front-brake-witness.json)
- Matching the July free-front state in both mass references preserved 115/93 mm of left/right coupled gain but left 3.31 to 3.97 m of absolute path error. [Matched-state references](../../artifacts/mochi-driving-campaign/front-corner-coupled-20261201/free-front-reference.json)

- Two angular rows with the damping control gained 0.099° left and 0.091° right at fixed steering command in Drive, but isolated steering and braking exceeded 200 N wheel-load limits. [Ordinary Drive](../../artifacts/mochi-driving-campaign/angular-bay-20261201/report.md)

- At 5.10 m/s held steer, lifting throttle cut sealed right-rear 8-16 Hz contact from 93 to 34 N and drive torque from 34 to 2 N·m RMS equivalent. [Matched-speed A/B](../../artifacts/mochi-driving-campaign/matched-speed-20261201/report.md)

- Paired lateral support gained 0.027-0.034 degrees at fixed steering command, but shifted the 11 Hz rear wheel-load oscillation by 81 degrees under steady power. [Driving and force measurements](../../artifacts/mochi-driving-campaign/steering-bay-20261201/driving-followup.md)
- With the revised damping fit at fixed steering command, held outside-front heading error fell 0.024° left and 0.029° right; lateral-path error fell 29–48 mm versus both mass references. [Command-matched driving](../../artifacts/mochi-driving-campaign/steering-bay-20261201/fixed-command-steering.json)
- Sparse front pickup support reduced 6 m/s outside-front heading error by at least 0.080° left and 0.100° right in Drive. Three rear load gates remained open across 56 damage-free runs. [Canonical A/B](../../artifacts/mochi-driving-campaign/steering-bay-20261201/canonical-verdict.json)
- Chassis attachment motion accounted for 58–71% of measured off-axis rack-slider motion in workbook-gearing turns. [Rack witness][axles]
- Doubling front tie-link rates improved loaded toe on corrected gearing; the combined package still missed sealed 6 m/s path and brake-turn gates. [Driving A/B][front]
- Stiffer rear links improved outside toe by 0.10–0.12° in both directions; path improvement was unresolved and flat and brake-turn gates failed. [Toe A/B][toe] · [Holdouts][phase]
- The rear link shortened about 0.4 mm near 0.9 kN; installed rod-end versus tube compliance remains unmeasured. [Link evidence][toe]
- A front tire fit improved all four 3 m/s steering replays and worsened every 6 m/s replay. [Tire replay][tire]
- Right-turn rear braking measured −808 N longitudinal and +66 N lateral on-road; the separate right carriage condition still lacks qualifying repeats. [Road and carriage][phase]
- Held-turn wheel forces closed whole-car yaw moment within 1.9 N·m; pre-turn front force and moment exceeded Drive–Tech parity limits. [Force closure][wrench]

## Drive and braking

- At 2 kHz the two documented-gear three-disc turning stops exceeded the 2 degree pitch limit by 0.43 degrees after pose-clock correction. Both straight stops were within the limit. The inside front reached its extension bound about 0.20 s before pad torque. [Scored checkpoint](checkpoint.json)

- At half pedal the modeled rear gearbox brake carried a ±30 N·m fixture load within 0.65 N·m, but held rotor-to-carrier speed reached 10.33–10.36 rad/s against a 1 rad/s limit. The accepted-derived vehicle stopped from 5.88 m/s in 5.50 m with both axles braking. [Native fixture and road trials](../../artifacts/mochi-driving-campaign/gearbox-brake-body-20261201/report.md)

- At 20/24 rad/s and 10 N m, the native open front gearcase supplies 5.03/5.03 N m; an ideal energized overrunning gearcase supplies 10/0. The July tests used freewheeling fronts. Port fixture under the development root at `runs/front-gearcase-ports-20261201-175912-7804201a/port-decision.json`.
- Rear brake demand was last active 9.27 s before both 6 m/s steering commands; all sampled demands through the path window were zero. [Accepted driving traces](../../artifacts/mochi-driving-campaign/gearbox-brake-body-20261201/accepted-brake-windows.json)
- The brake report specifies mild-steel plate. The 620 g rear design and CAD annulus give 0.00325 kg m^2 axial inertia. [Material basis](../../artifacts/mochi-driving-campaign/gearbox-brake-body-20261201/material.json)
- The owner's 1,918.99 mm^2 section per pad face at 12 o'clock gives a modeled 4.822 kN normal load per face at the accepted 376.64 N m rear axle capacity. [Patch integration](../../artifacts/mochi-driving-campaign/gearbox-brake-body-20261201/pad-loads.json)
- Moving the test disc outward 9.671 mm aligns both V4 mount faces. The modeled caliper then overlaps the disc by 0.889 mm on the gearbox side. [SolidWorks face comparison](../../artifacts/mochi-driving-campaign/gearbox-brake-body-20261201/disc-placement.json)
- The hidden 177.8 mm rotor is distinct from its 85 mm mount; the accepted gearbox already contains the caliper and both 84.33 mm spaced receiving bores. [CAD and replay](../../artifacts/mochi-driving-campaign/gearbox-brake-body-20261201/report.md)
- The CAD-bar carrier reduced 5 m launch error by 4.85 mm against 2.30 mm repeat spread, but five of fourteen ordinary Drive holdouts regressed. [Drive verdict](../../artifacts/mochi-driving-campaign/matched-speed-20261201/cad-bar-candidate/verdict.json)

- The independent rear spring was linear in twist and the native spring quadratic; a CAD-bar sensitivity moved the two ideal 5 m launch targets by −0.034 and +0.399 mm. [Reference replay](../../artifacts/mochi-driving-campaign/matched-speed-20261201/cad-bar-candidate/reference-sensitivity.json)

- The recoil-adjusted shared carrier cut 5 m launch error by 7.34 mm but failed six of fourteen Drive maneuvers, including brake-turn and right-bump travel. [Driving verdict](../../artifacts/mochi-driving-campaign/matched-speed-20261201/recoil-carrier/verdict.json)

- On the team bench the front gearcase input was free unpowered and drove both outputs at 9/12 V; sealed uses an always-connected open front differential. [Gearcase evidence](../../artifacts/mochi-driving-campaign/matched-speed-20261201/front-gearcase-evidence.md)

- Reversing only the primary rear output changed signed 5 m launch drift from +8.96 to -21.15 mm with zero steering, unchanged to within 0.4 mm using independent chassis pickups. [Port-reversal A/B](../../artifacts/mochi-driving-campaign/matched-speed-20261201/port-launch-score.json)

- A shared rear carrier cut 5 m launch drift error by 6.95 mm (2.15 mm sealed repeat), but lost three ride maneuver gates and failed the mirrored heading target. [56-run Drive A/B](../../artifacts/mochi-driving-campaign/matched-speed-20261201/reserve-verdict.json)

- The cached load updated every 50 ms at the median. Independent 40 ms wheel forces stayed within sealed repeat variation in all three flagged windows of the sparse-support A/B. [Wheel momentum](../../artifacts/mochi-driving-campaign/steering-bay-20261201/wheel-sampling-score.json)
- Enabling deterministic physics in Drive made all four sealed wheel-load traces match exactly across two separate launches on flat and brake-turn with the original recorder. [Eight-run control](../../artifacts/mochi-driving-campaign/steering-bay-20261201/sealed-clock-score.json)
- At identical brake-turn inputs, damping edits alone raised right-rear load by 361 N at 3.61 s. Adding the pickup support cut the excess to 270 N. [Three-vehicle isolation](../../artifacts/mochi-driving-campaign/steering-bay-20261201/clock-isolation-timing.json)
- At 3.811 s in straight braking, front-right load was 820 N sealed, 1,309 N with pickup supports alone, 744 N with damping alone, and 1,313 N with both. [Four-arm Drive test](../../artifacts/mochi-driving-campaign/steering-bay-20261201/support-factorial-score.json)
- Fitting damping to steering and braking work cut the held brake-turn right-rear peak difference to 64 N, but straight-braking right-front load still missed by 492 N versus sealed. [Frozen driving screen](../../artifacts/mochi-driving-campaign/steering-bay-20261201/road-damping-screen-score.json)
- The gear-sizing workbook assumes 47.4% front power in split load cases; axle power on the physical car remains unmeasured in the reviewed sources. [Load Case Summary B25:C26 and K33](https://docs.google.com/spreadsheets/d/1x6lWljO9cBWyu_6stQiVTxko2XR80oAQsPT2SiFhT6s/edit?gid=61070063#gid=61070063&range=B25:C26)
- Mochi uses a 25/20 bevel speed increase and a 42/13 front differential reduction. The fronts freewheeled in July. Future physical driveline measurements belong to Roxy. [Drawings, workbook and July configuration][axles]
- Disconnecting front drive removed the sealed 6 m/s front rebound condition; neutral alone left the front shocks at their stops. [Powered and coast tests][rebound]
- Disconnecting the center at standstill removed opposing axle torque within 0.5 ms but changed straight-stop coilover length by less than 1 mm. [Release test][windup]
- The center model retained 54–62° of virtual twist; the documented steel tube alone predicts about 0.4° at the measured load. [Torque replay][windup]
- Raising clutch onset eliminated parked engine torque, but the shorter stop and launch/braking pitch changes failed the driving screen. [Clutch A/B][clutch]
- Worksheet brake calibration gained 0.104–0.150 m toward both stop predictions; flat, left bump, heave and brake-turn still failed. [Full reserve][balance]
- The real rear caliper reacts on the gearbox; applying 188 N·m at the wheel carriers instead shortened the rear shocks by 27–28 mm on the loaded fixture. [Matched load paths][fixture]
- A separate rotor on the tested locked split shaft stored 23 J in its virtual spring and delayed the first stop from the rigid prediction of 32 ms to 156.5 ms. [Rotor fixture][rotor]
- The free rotor housing rotates too; damping for reflected inertia reduced reconstructed late caliper slip from 2.3–2.9 to under 0.8 rad/s. [Relative motion][caliper]
- The packaged housing reaction improved straight-braking pitch against both references; the rear shocks reached rebound and flat-launch rear load exceeded its gate. [Vehicle A/B][caliper]
- Opening front drive only at brake entry gave nearly the same front shock length at 1.28 s as opening from spawn, despite 35 mm of entry difference. [Center A/B][center]
- Worksheet gearing plus the inboard brake improved stopping distance by at least 0.092 m but changed braking pitch by ≥7.49° and flat-launch front travel by ≥61 mm. [AWD package][center]

## Additional frame and ride evidence

- The 80 lb/in front-spring diagnostic increased left-strip peak travel to 65.9–66.6 mm and failed the flat and ride gates. [Spring screen](../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/front-main-spring-report.md)
- At the second left crest, 21.9–23.0 mm of the matched-mass ride discrepancy comes from flat posture and only 3.5–5.5 mm from strip travel. [Spatial decomposition](../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/front-main-spring-report.md)
- Earlier gearing tests also separated flat posture from bump response; a smaller posture error did not ensure improved post-strip decay. [Prior spatial control](../../artifacts/mochi-driving-campaign/loaded-rebound-20261129-125353/report.md)
- Sampled yield-angle exceedances occur only in near-zero spring steering rows; other frame-boundary bars remain below 33%, so aggregate deformation does not establish structural yielding. [Row audit](../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/torsion-channel-report.md)
- Short tube-section axial matching required an 866 kg mass floor versus 2.90 kg of material; adding local section detail can worsen the timestep constraint. [Section bound](../../artifacts/mochi-driving-campaign/front-cross-section-20261129-002503/report.md)
- Isolated weld additions changed moved lower-pickup compliance by at most 0.53%; most fit changes came from other rates. [Weld ablations](../../artifacts/mochi-driving-campaign/front-bay-weld-replacement-20261129-021436/report.md)
- Tube-wall bending/twist cells required local step scores of 320–838; broader footprints need coupled checks despite favorable rotation-only estimates. [Section leverage](../../artifacts/mochi-driving-campaign/front-bay-section-leverage-20261129-112255/report.md)
- The sealed receiving interface has a 3.73–5.08× CAD mass-only compliance floor for road-projected forces; independent pickup inertia still constrains a wider footprint. [Sealed rebase](../../artifacts/mochi-driving-campaign/receiving-port-rebase-20261130/report.md)
- Preserving physical and fixture bindings leaves 89 coarsening candidates; every one needs contact or appearance rebinding. [Binding audit](../../artifacts/mochi-driving-campaign/receiving-port-rebase-20261130/attachment-and-inertia-report.md)
- One fixed-point interface direction needs at least 497 kg to approach CAD at 2,000 Hz; this rules out full-interface matching by mass redistribution, not the measured driving goal. [Independent-point bound](../../artifacts/mochi-driving-campaign/receiving-port-rebase-20261130/attachment-and-inertia-report.md)
- A common inertia field passes the mass-only road projection but fails with exterior coupling; its certified best left ratio is 1.12890 CAD and it nearly empties 62 nodes. [Assembled inertia screen](../../artifacts/mochi-driving-campaign/receiving-port-rebase-20261130/road-moment-report.md)

## Interpreting verification

- CAD and sealed-mass references differ in mass distribution and preload; comparisons to both remain virtual predictions. [Reference definitions][refs]
- Adding engine braking to the reference reduced matched-mass suite RMS from 2.10 to 1.60, while coast pitch still missed its gate. [Reference replay][refs]
- Drive and Tech agreed on tested 2,000 Hz steering and brake-turn responses; 4,000 Hz changed the motion and measures timestep sensitivity. [Runtime A/B][runtime]
- Aligning applied inputs isolated a small rear force shift; the short-duration brake-turn yaw spike depended strongly on the heading measurement. [Phase audit][phase]
- The flat-launch rear load miss peaked at full throttle with brake released and reversed sign across repeats; a persistent left-rear bias remains unproven. [Load timing][caliper]

[pickup]: ../../artifacts/mochi358-grab/member-stiffness/rear-knuckles/verification.md
[coupon]: ../../artifacts/mochi-driving-campaign/architecture-coupon-20261129-134646/report.md
[spawn]: ../../artifacts/mochi-driving-campaign/aft-work-spawn-trace-20261129-113850/report.md
[frame]: ../../artifacts/mochi-driving-campaign/road-linkage-attribution-20261129-180800/report.md
[capacity]: ../../artifacts/mochi-driving-campaign/road-codesign-20261129-185600/report.md
[axles]: ../../artifacts/mochi-driving-campaign/axle-source-reconciliation-20261129-131237/report.md
[front]: ../../artifacts/mochi-driving-campaign/road-toe-fit-20261129-182400/report.md
[toe]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/report.md
[phase]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/brake-phase-report.md
[tire]: ../../artifacts/mochi-driving-campaign/front-spin-witness-20261129-165800/report.md
[wrench]: ../../artifacts/mochi-driving-campaign/sealed-wheel-wrench-20261129-175100/report.md
[rebound]: ../../artifacts/mochi-driving-campaign/loaded-rebound-20261129-125353/report.md
[windup]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/retained-drive-report.md
[clutch]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/brake-stop-report.md
[balance]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/workbook-brake-drive-verdict.md
[fixture]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/brake-reaction-fixture-report.md
[rotor]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/native-rotor-bench-report.md
[caliper]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/road-caliper-report.md
[center]: ../../artifacts/mochi-driving-campaign/rear-compliance-20261129-191300/road-center-preload-report.md
[refs]: ../../artifacts/mochi-driving-campaign/driving-realignment-20261129-123653/report.md
[runtime]: ../../artifacts/mochi-driving-campaign/matched-runtime-20261129-161038/report.md
