import evidence from '../data/dynamics-math-example.json';
import { solveSuspensionExample } from './suspension-model-example';
import { compactTire, tabulatedTire, parallelAxisExample, TABLE_TIRE_INPUTS } from './dynamics-math-example';

export type DynamicsKind = 'virtual-work' | 'kinetic-energy' | 'parallel-axis' | 'compact-tire' | 'tabulated-tire' | 'linkage-constraints' | 'reduced-vehicle';
export type Controls = Record<string, number>;
export interface DynamicsScene { html: string; description: string; }
const f = (value: number, digits = 2) => value.toFixed(digits);
const p = (x: number, y: number) => `${f(x)},${f(y)}`;
const line = (x1: number, y1: number, x2: number, y2: number, cls = 'dm-current') =>
  `<line x1="${f(x1)}" y1="${f(y1)}" x2="${f(x2)}" y2="${f(y2)}" class="${cls}"/>`;
const label = (x: number, y: number, text: string, cls = '', anchor = 'start') => `<text x="${f(x)}" y="${f(y)}" class="${cls}" text-anchor="${anchor}">${text}</text>`;
const dot = (x: number, y: number, cls = 'dm-current') => `<circle cx="${f(x)}" cy="${f(y)}" r="5" class="${cls}"/>`;
const path = (points: number[][], cls = 'dm-current') => `<polyline points="${points.map(([x, y]) => p(x, y)).join(' ')}" class="${cls}" fill="none"/>`;
const arrow = (x1: number, y1: number, x2: number, y2: number, cls = 'dm-force') => {
  const angle = Math.atan2(y2 - y1, x2 - x1), size = 7;
  return line(x1, y1, x2, y2, cls) + `<path d="M${p(x2 - size * Math.cos(angle - .45), y2 - size * Math.sin(angle - .45))} L${p(x2, y2)} L${p(x2 - size * Math.cos(angle + .45), y2 - size * Math.sin(angle + .45))}" class="${cls}" fill="none"/>`;
};
const svg = (title: string, body: string, height = 265) => `<svg viewBox="0 0 300 ${height}" role="img" aria-label="${title}">${body}</svg>`;
const panel = (heading: string, title: string, body: string, note: string, height = 265) =>
  `<section class="dm-panel"><p class="dm-panel-heading">${heading}</p>${svg(title, body, height)}<p class="dm-panel-note">${note}</p></section>`;
const panels = (...items: string[]) => `<div class="dm-panels">${items.join('')}</div>`;
const metrics = (rows: [string, string][]) => `<dl class="dm-readouts">${rows.map(([key, value]) => `<div><dt>${key}</dt><dd>${value}</dd></div>`).join('')}</dl>`;

function armScene(q: number, mount: number, forces: boolean) {
  const a = solveSuspensionExample({ wheelBumpM: q, attachmentFraction: mount });
  const point = (v: { x: number; z: number }) => [30 + 360 * v.x, 205 - 300 * v.z];
  const [hx, hz] = point(a.geometry.current.hub);
  const [sx, sz] = point(a.geometry.current.springAttachment);
  const [tx, tz] = point(a.geometry.topAnchor);
  let body = line(30, 205, 246, 205, 'dm-rest')
    + line(30, 205, hx, hz) + line(sx, sz, tx, tz, 'dm-spring')
    + dot(30, 205) + dot(hx, hz) + dot(sx, sz, 'dm-spring')
    + `<path d="M18 220 L30 205 L42 220Z" class="dm-rest" fill="none"/>`
    + label(8, 252, 'Fixed pivot') + label(hx, hz + 30, 'Hub', '', 'middle')
    + label(tx, tz - 20, 'Fixed top', '', 'middle');
  if (forces) {
    const springUnit = a.balance.springForceOnArm;
    const forceNorm = Math.hypot(springUnit.x, springUnit.z);
    body += arrow(hx, hz, hx, hz - 48)
      + label(hx + 30, hz - 60, '100 N', '', 'end')
      + arrow(sx, sz, sx + 42 * springUnit.x / forceNorm, sz - 42 * springUnit.z / forceNorm, 'dm-spring')
      + arrow(hx + 27, hz, hx + 27, hz - 30, 'dm-motion')
      + label(hx + 29, hz - 40, 'δq')
      + arrow(sx - 20, sz, sx - 20, sz - 30 * a.spring.motionRatio, 'dm-motion')
      + label(sx - 25, sz - 12, 'δc', '', 'end');
  }
  return { a, body, hx, hz, sx, sz };
}

function virtualWork(c: Controls): DynamicsScene {
  const { a, body } = armScene(c.travel / 1000, c.mount / 100, true);
  return {
    html: panels(panel('Additional forces and virtual motion',
      'Prescribed arm pose, spring compression, and additional equilibrium forces', body,
      `Rigid 0.6 m arm, side view. Spring mount: ${f(c.mount, 0)}% of arm length. Orange arrows show additional forces; dashed purple arrows show virtual displacements.`))
      + metrics([['Motion ratio δc / δq', f(a.spring.motionRatio, 4)], ['Additional hub force', '100 N'],
        ['Additional spring force', `${f(a.balance.springCompressionForceN, 1)} N`], ['Spring length', `${f(a.spring.lengthM * 1000, 2)} mm`]]),
    description: `At this prescribed pose, 1 mm of additional hub travel compresses the spring by ${f(a.spring.motionRatio, 3)} mm to first order. Moving the mount inward increases the force required to balance the same additional 100 N hub force. Baseline weights are already balanced. The displacement arrows show virtual motion, not time integration; force-arrow lengths are schematic.`,
  };
}

function kineticEnergy(c: Controls): DynamicsScene {
  const speed = c.speed;
  const { body } = armScene(0, .8, false);
  const terms = [.5 * 1.5 * speed ** 2, .5 * .5 * speed ** 2, .5 * 2 * speed ** 2];
  let extra = '';
  for (const fraction of [.25, .5, .75, 1]) {
    const x = 30 + 216 * fraction;
    extra += arrow(x, 205, x, 205 - 65 * fraction * speed, 'dm-motion');
  }
  extra += label(138, 150, 'v/2', '', 'middle') + label(252, 115, 'v');
  let bars = label(12, 25, 'Resolved arm + hub');
  let start = 12;
  for (const [i, term] of terms.entries()) {
    const width = 40 * term;
    bars += `<rect x="${f(start)}" y="40" width="${f(width)}" height="30" class="dm-fill-${i}"/>`;
    start += width;
  }
  bars += label(288, 92, `${f(terms.reduce((x, y) => x + y))} J`, '', 'end')
    + label(12, 128, 'All 8 kg at the hub')
    + `<rect x="12" y="142" width="${f(40 * 4 * speed ** 2)}" height="25" class="dm-lumped"/>`
    + label(288, 190, `${f(4 * speed ** 2)} J`, '', 'end');
  return {
    html: panels(panel('Velocity grows along the arm', 'Velocity distribution of a uniform hinged arm', body + extra,
      `At hub speed v = ${f(speed)} m/s, the arm COM moves at v/2 = ${f(speed / 2)} m/s. The rigid arm is 0.6 m long.`),
    panel('Kinetic energy at the selected speed',
      'Stacked translational, rotational and hub kinetic energies, compared with a hub lump', bars,
      'Both bars use the same energy scale. Blue: arm COM translation; orange: arm rotation; purple: point-hub translation.', 210))
      + metrics([['Arm COM translation', `${f(terms[0])} J · 1.5 kg equivalent`], ['Arm rotation', `${f(terms[1])} J · 0.5 kg equivalent`],
        ['Point hub', `${f(terms[2])} J · 2 kg equivalent`], ['Combined effective inertia', '4 kg for vertical hub motion']]),
    description: 'The blue, orange and purple segments represent arm COM translation, arm rotation and hub translation. Energy increases with the square of speed. The 8 kg total physical mass becomes 4 kg of inertia referred to vertical hub motion at this flat pose; its gravity equivalent is separately 5 kg.',
  };
}

function parallelAxis(c: Controls): DynamicsScene {
  const translation = c.translation / 1000, axis = c.axis / 1000;
  const result = parallelAxisExample(axis + translation, translation);
  const x = (value: number) => 35 + value * 280;
  const ca = x(result.armCenter), ch = x(result.hubCenter), cg = x(result.assemblyCenter), ax = x(axis + translation);
  const body = line(x(translation), 125, ch, 125) + dot(ca, 125) + dot(ch, 125)
    + line(ax, 45, ax, 185, 'dm-force') + line(cg, 60, cg, 220, 'dm-motion')
    + label(ax, 28, 'Chosen axis', '', axis < .3 ? 'start' : 'end')
    + label(ca, 100, '6 kg arm COM', '', 'middle')
    + label(ch, 157, '2 kg hub', '', 'middle') + label(cg, 242, 'Assembly COM', '', 'middle')
    + line(ax, 185, ca, 185, 'dm-rest')
    + label((ax + ca) / 2, 207, `d = ${f(Math.abs(result.armCenter - axis - translation), 3)} m`, '', 'middle');
  return {
    html: panels(panel('Chosen axis and component offsets',
      'Move an axis through a uniform arm and point hub; translate their shared reference frame', body,
      `Assembly translated ${f(translation, 2)} m together with its chosen axis. All axes point out of the drawing; the dashed purple axis passes through the assembly COM. The distance d is the arm COM offset.`))
      + metrics([['Arm about its own COM', `${f(result.armCentroidal, 3)} kg m²`], ['Arm offset m d²', `${f(result.armOffset, 3)} kg m²`],
        ['Point-hub offset m d²', `${f(result.hubOffset, 3)} kg m²`], ['Assembly about chosen axis', `${f(result.aboutAxis, 3)} kg m²`],
        ['Assembly about its own COM', `${f(result.assemblyCentroidal, 3)} kg m²`], ['Assembly COM coordinate', `${f(result.assemblyCenter, 3)} m`]]),
    description: `The assembly has its smallest parallel-axis inertia at its COM, ${f(result.assemblyCenter, 3)} m in the displayed frame. Translating every component and the chosen axis together preserves all distances and both reported inertias. Moving only the chosen axis changes the offset terms.`,
  };
}

function compact(c: Controls): DynamicsScene {
  const k = c.slip / 100, a = c.angle * Math.PI / 180, n = c.load;
  const result = compactTire(k, a, n);
  const px = (value: number) => 38 + (value + .2) / .4 * 224;
  const py = (value: number) => 132 - value * 97;
  let curve = line(38, 132, 262, 132, 'dm-axis') + line(px(0), 35, px(0), 229, 'dm-axis');
  for (const value of [-.9, .9]) curve += line(38, py(value), 262, py(value), 'dm-rest')
    + label(4, py(value) + 5, f(value, 1));
  const samples = Array.from({ length: 81 }, (_, i) => -.2 + i * .005);
  curve += path(samples.map(s => [px(s), py(compactTire(s, 0, n).fx / n)]), 'dm-rest')
    + path(samples.map(s => [px(s), py(compactTire(s, a, n).fx / n)]))
    + dot(px(k), py(result.fx / n), 'dm-force')
    + label(38, 254, '−20%') + label(150, 254, '0', '', 'middle') + label(262, 254, '+20% κ', '', 'end');
  const cx = 150, cy = 132, scale = 105;
  const budget = `<circle cx="${cx}" cy="${cy}" r="${.9 * scale}" class="dm-rest" fill="none"/>`
    + line(30, cy, 270, cy, 'dm-axis') + line(cx, 25, cx, 240, 'dm-axis')
    + arrow(cx, cy, cx + result.fx / n * scale, cy - result.fy / n * scale)
    + dot(cx + result.fx / n * scale, cy - result.fy / n * scale, 'dm-force')
    + label(276, 154, 'Fx/N', '', 'end') + label(162, 32, 'Fy/N');
  return {
    html: panels(panel('Axial force / normal load', 'Axial force curve across longitudinal slip', curve,
      `Dashed curve: α = 0. Blue curve: α = ${f(c.angle, 1)}°. The orange point marks the selected slip κ.`),
    panel('Shared force budget', 'Combined-slip force vector inside its shared friction circle', budget,
      'Both axes are force divided by normal load. The circle radius is μ = 0.9.'))
      + metrics([['Longitudinal Fx', `${f(result.fx, 1)} N`], ['Lateral Fy', `${f(result.fy, 1)} N`],
        ['Shared μN budget', `${f(result.budget, 0)} N`], ['Budget used', `${f(result.fraction * 100, 1)}%`]]),
    description: `At κ = ${f(c.slip, 1)}% and α = ${f(c.angle, 1)}°, both forces share one saturation magnitude. Increasing lateral slip leaves less longitudinal force at the same κ. All three coefficients are hypothetical teaching values; these curves are evaluations of the production force law.`,
  };
}

function tabulated(c: Controls): DynamicsScene {
  const k = c.slip / 100, a = c.angle * Math.PI / 180, n = c.load;
  const result = tabulatedTire(k, a, n, c.speed);
  const px = (value: number) => 38 + value / .18 * 224;
  const py = (value: number) => 220 - value * 220;
  let curve = line(38, 220, 262, 220, 'dm-axis') + line(38, 35, 38, 220, 'dm-axis');
  for (const value of [.4, .8]) curve += line(38, py(value), 262, py(value), 'dm-rest')
    + label(4, py(value) + 5, f(value, 1));
  const factors = TABLE_TIRE_INPUTS.factors.flat();
  for (const factor of factors) {
    curve += path([...TABLE_TIRE_INPUTS.slip, .18].map((s, i) =>
      [px(s), py(TABLE_TIRE_INPUTS.longitudinal[Math.min(4, i)] * factor)]), 'dm-rest');
  }
  const samples = Array.from({ length: 61 }, (_, i) => i * .003);
  curve += path(samples.map(s => [px(s), py(tabulatedTire(s, 0, n, c.speed).pureX)]))
    + path(samples.map(s => [px(s), py(Math.abs(tabulatedTire(s, a, n, c.speed).fx) / n)]), 'dm-force')
    + dot(px(Math.abs(k)), py(Math.abs(result.fx) / n), 'dm-force')
    + label(38, 246, '0') + label(px(.12), 246, '12%', '', 'middle') + label(262, 246, '18%', '', 'end');
  let weights = '';
  for (let i = 0; i < 4; i++) {
    const x = 8 + i % 2 * 148, y = 10 + Math.floor(i / 2) * 125;
    weights += `<rect x="${x}" y="${y}" width="136" height="110" rx="8" class="dm-weight" style="fill-opacity:${.1 + .6 * result.weights[i]}"/>`
      + label(x + 10, y + 24, `${i < 2 ? 3 : 6} m/s`)
      + label(x + 10, y + 46, `${i % 2 ? 1000 : 650} N`)
      + label(x + 10, y + 76, `${f(result.weights[i] * 100, 1)}%`, 'dm-big')
      + label(x + 10, y + 98, ' weight');
  }
  return {
    html: panels(panel('Longitudinal force magnitude / normal load', 'Pure-curve interpolation and prescribed mixed-slip attenuation', curve,
      'Horizontal axis: slip magnitude |κ|. Blue: blended pure curve; orange: mixed result; dashed: four source curves.'),
    panel('Speed × load table weights', 'Four characterized-condition weights', weights,
      'The four weights add to 100%. The selected speed and load set the blend.'))
      + metrics([['Pure longitudinal magnitude / N', f(result.pureX, 4)], ['Longitudinal attenuation', f(result.attenuationX, 4)],
        ['Final Fx at actual load', `${f(result.fx, 1)} N`], ['Final Fy at actual load', `${f(result.fy, 1)} N`],
        ['Speed blend', result.speedClamped ? 'At boundary' : 'Inside 3–6 m/s'], ['Load blend', result.loadClamped ? 'At boundary; actual N still used' : 'Inside 650–1000 N']]),
    description: `Blend the four normalized curves, multiply by the actual ${f(n, 0)} N load, then attenuate for the other slip component. ${result.speedClamped || result.loadClamped ? 'A blend coordinate is clamped; this is boundary reuse, not an extrapolated tire characterization.' : 'The weights add to one.'} The displayed sample values were chosen for teaching; they are not an empirical tire fit.`,
  };
}

function linkage(c: Controls): DynamicsScene {
  const row = evidence.linkage[Math.round(c.sample)];
  const { body } = armScene(row.travelM, .8, false);
  const px = (q: number) => 52 + q / .06 * 218;
  const py = (s: number) => 160 - (s - .4) / .05 * 110;
  let plot = line(52, 165, 270, 165, 'dm-axis')
    + path(evidence.linkage.map(r => [px(r.travelM), py(r.springLengthM)]));
  for (const length of [.4, .425, .45]) plot += label(4, py(length) + 5, f(length * 1000, 0));
  for (const point of evidence.linkage) plot += dot(px(point.travelM), py(point.springLengthM), point === row ? 'dm-force' : 'dm-current');
  plot += label(4, 25, 'mm') + label(52, 192, '0', '', 'middle') + label(270, 192, '60', '', 'end');
  return {
    html: panels(panel('Prescribed linkage pose', 'A solved trailing-arm pose under prescribed hub height', body,
      'Rigid 0.6 m arm, side view. The spring attaches at 80% of the arm length.'),
    panel('Saved spring lengths', 'Four saved production solver samples; interpolation line is only a visual guide', plot,
      'Spring length (mm) against prescribed hub travel (mm). The connecting line guides the eye between four solved samples.', 215))
      + metrics([['Prescribed hub travel', `${f(row.travelM * 1000, 0)} mm`], ['Solved arm rotation', `${f(row.angleRad * 180 / Math.PI, 3)}°`],
        ['Solved spring length', `${f(row.springLengthM * 1000, 3)} mm`], ['Height residual', `${row.residualM.toExponential(2)} m`]]),
    description: 'Select one of four saved solutions of Mechanism.solve for explicitly synthetic trailing-arm hardpoints. The browser does not run SciPy. The connecting line guides the eye between saved samples; it is not an additional solved pose. The small height residual checks this geometric constraint, not force equilibrium.',
  };
}

function reduced(c: Controls): DynamicsScene {
  const trace = evidence.reduced.trace, index = Math.min(trace.length - 1, Math.round(c.time / .04));
  const row = trace[index];
  const channel = Math.round(c.channel);
  const names = ['Speed (m/s)', 'Pitch (degrees)', 'FL hub travel (mm)', 'FL normal load (N)'];
  const values = trace.map(r => r[channel + 1]);
  const min = Math.min(...values), max = Math.max(...values), pad = Math.max((max - min) * .1, .001);
  const px = (t: number) => 64 + t / 2 * 214;
  const py = (v: number) => 215 - (v - min + pad) / (max - min + 2 * pad) * 170;
  const plot = line(64, 215, 278, 215, 'dm-axis') + line(64, 45, 64, 215, 'dm-axis')
    + path(trace.map(r => [px(r[0]), py(r[channel + 1])]))
    + line(px(row[0]), 35, px(row[0]), 215, 'dm-rest')
    + dot(px(row[0]), py(row[channel + 1]), 'dm-force')
    + label(54, py(max) + 5, f(max, 2), '', 'end') + label(54, py(min) + 5, f(min, 2), '', 'end')
    + label(64, 245, '0 s', '', 'middle') + label(171, 245, '1 s', '', 'middle') + label(278, 245, '2 s', '', 'end');
  const diagram = `<rect x="24" y="25" width="252" height="86" rx="10" class="dm-body"/>`
    + label(150, 55, 'Rigid body: z, roll, pitch', '', 'middle')
    + label(150, 83, 'Planar: u, v, yaw rate', '', 'middle')
    + line(80, 111, 80, 190, 'dm-spring') + `<circle cx="80" cy="216" r="23" class="dm-current" fill="none"/>`
    + label(110, 145, 'Spring ×') + label(110, 167, 'motion ratio')
    + label(116, 211, 'Wheel hop zᵢ') + label(116, 233, 'Spin ωᵢ')
    + line(20, 252, 280, 252, 'dm-rest') + arrow(80, 252, 80, 240);
  return {
    html: panels(panel('States and forces',
      'Body, wheel-hop and wheel-spin states connected through suspension and tire forces', diagram,
      'Schematic: road contact sets normal load; slip states set tire forces; tire forces act on the body and wheel torque.'),
    panel(`Saved ${names[channel]}`, `Synthetic ${names[channel]} trace over two seconds`, plot,
      'Production-integrator output for the synthetic plant. The orange point marks the selected saved time.'))
      + metrics([['Selected time', `${f(row[0])} s`], ['Speed', `${f(row[1], 3)} m/s`], ['Pitch', `${f(row[2], 3)}°`],
        ['FL hub travel', `${f(row[3], 3)} mm`], ['FL normal load', `${f(row[4], 2)} N`]]),
    description: 'This invented 200 kg plant has four identical rigid trailing arms and hypothetical tire, suspension and powertrain inputs. The actual simulate function holds it on the brakes, then releases the brakes and applies throttle at 0.4 s. Select a saved sample or channel; no vehicle solver runs in the browser. These traces demonstrate calculation flow and are not a prediction or validation of Mochi.',
  };
}

export function dynamicsScene(kind: DynamicsKind, controls: Controls): DynamicsScene {
  switch (kind) {
    case 'virtual-work': return virtualWork(controls);
    case 'kinetic-energy': return kineticEnergy(controls);
    case 'parallel-axis': return parallelAxis(controls);
    case 'compact-tire': return compact(controls);
    case 'tabulated-tire': return tabulated(controls);
    case 'linkage-constraints': return linkage(controls);
    case 'reduced-vehicle': return reduced(controls);
  }
}
