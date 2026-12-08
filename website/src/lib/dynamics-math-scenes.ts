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
const label = (x: number, y: number, text: string, cls = '') => `<text x="${f(x)}" y="${f(y)}" class="${cls}">${text}</text>`;
const dot = (x: number, y: number, cls = 'dm-current') => `<circle cx="${f(x)}" cy="${f(y)}" r="5" class="${cls}"/>`;
const path = (points: number[][], cls = 'dm-current') => `<polyline points="${points.map(([x, y]) => p(x, y)).join(' ')}" class="${cls}" fill="none"/>`;
const arrow = (x1: number, y1: number, x2: number, y2: number, cls = 'dm-force') => {
  const angle = Math.atan2(y2 - y1, x2 - x1), size = 7;
  return line(x1, y1, x2, y2, cls) + `<path d="M${p(x2 - size * Math.cos(angle - .45), y2 - size * Math.sin(angle - .45))} L${p(x2, y2)} L${p(x2 - size * Math.cos(angle + .45), y2 - size * Math.sin(angle + .45))}" class="${cls}" fill="none"/>`;
};
const svg = (title: string, body: string, height = 320) => `<svg viewBox="0 0 720 ${height}" role="img" aria-label="${title}">${body}</svg>`;
const metrics = (rows: [string, string][]) => `<dl class="dm-readouts">${rows.map(([key, value]) => `<div><dt>${key}</dt><dd>${value}</dd></div>`).join('')}</dl>`;

function armScene(q: number, mount: number, forces: boolean) {
  const a = solveSuspensionExample({ wheelBumpM: q, attachmentFraction: mount });
  const point = (v: { x: number; z: number }) => [100 + 780 * v.x, 260 - 400 * v.z];
  const [hx, hz] = point(a.geometry.current.hub);
  const [sx, sz] = point(a.geometry.current.springAttachment);
  const [tx, tz] = point(a.geometry.topAnchor);
  let body = line(100, 260, 568, 260, 'dm-rest')
    + line(100, 260, hx, hz) + line(sx, sz, tx, tz, 'dm-spring')
    + dot(100, 260) + dot(hx, hz) + dot(sx, sz, 'dm-spring')
    + `<path d="M80 277 L100 260 L120 277Z" class="dm-rest" fill="none"/>`
    + label(48, 304, 'Fixed pivot') + label(hx - 20, hz + 35, 'Hub')
    + label(tx - 30, tz - 20, 'Fixed top')
    + label(125, 30, 'Rigid 0.6 m arm · side view · geometry in metres')
    + label(150, 305, `Spring mount: ${f(mount * 100, 0)}% of arm length`);
  if (forces) {
    const springUnit = a.balance.springForceOnArm;
    const forceNorm = Math.hypot(springUnit.x, springUnit.z);
    body += arrow(hx, hz, hx, hz - 78)
      + label(hx - 100, hz - 90, '100 N additional ↑')
      + arrow(sx, sz, sx + 45 * springUnit.x / forceNorm, sz - 45 * springUnit.z / forceNorm, 'dm-spring')
      + label(sx - 75, sz - 60, `${f(a.balance.springCompressionForceN, 1)} N spring`)
      + arrow(hx + 65, 260, hx + 65, 230, 'dm-motion')
      + label(hx + 78, 248, 'δq')
      + arrow(sx - 25, sz, sx - 25, sz - 30 * a.spring.motionRatio, 'dm-motion')
      + label(sx - 63, sz - 12, 'δc');
  }
  return { a, body, hx, hz, sx, sz };
}

function virtualWork(c: Controls): DynamicsScene {
  const { a, body } = armScene(c.travel / 1000, c.mount / 100, true);
  return {
    html: svg('Prescribed arm pose, spring compression, and additional equilibrium forces', body)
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
    const x = 100 + 468 * fraction;
    extra += arrow(x, 260, x, 260 - 65 * fraction * speed, 'dm-motion');
  }
  extra += label(110, 75, 'Velocity grows with distance from the pivot')
    + label(310, 170, `COM speed = ${f(speed / 2)} m/s`)
    + label(570, 115, `Hub: ${f(speed)} m/s`);
  let bars = label(80, 25, 'Kinetic energy at the selected hub speed (J)');
  let start = 80;
  for (const [i, term] of terms.entries()) {
    const width = 60 * term;
    bars += `<rect x="${f(start)}" y="48" width="${f(width)}" height="32" class="dm-fill-${i}"/>`;
    start += width;
  }
  bars += label(start + 10, 70, `${f(terms.reduce((x, y) => x + y))} J, resolved arm + hub`)
    + `<rect x="80" y="100" width="${f(60 * 4 * speed ** 2)}" height="25" class="dm-lumped"/>`
    + label(80, 150, `Putting all 8 kg at the hub gives ${f(4 * speed ** 2)} J at the same speed.`);
  return {
    html: svg('Velocity distribution of a uniform hinged arm', body + extra)
      + svg('Stacked translational, rotational and hub kinetic energies, compared with a hub lump', bars, 170)
      + metrics([['Arm COM translation', `${f(terms[0])} J · 1.5 kg equivalent`], ['Arm rotation', `${f(terms[1])} J · 0.5 kg equivalent`],
        ['Point hub', `${f(terms[2])} J · 2 kg equivalent`], ['Combined effective inertia', '4 kg for vertical hub motion']]),
    description: 'The blue, orange and purple segments represent arm COM translation, arm rotation and hub translation. Energy increases with the square of speed. The 8 kg total physical mass becomes 4 kg of inertia referred to vertical hub motion at this flat pose; its gravity equivalent is separately 5 kg.',
  };
}

function parallelAxis(c: Controls): DynamicsScene {
  const translation = c.translation / 1000, axis = c.axis / 1000;
  const result = parallelAxisExample(axis + translation, translation);
  const x = (value: number) => 80 + value * 550;
  const ca = x(result.armCenter), ch = x(result.hubCenter), cg = x(result.assemblyCenter), ax = x(axis + translation);
  let body = line(x(translation), 150, ch, 150) + dot(ca, 150) + dot(ch, 150)
    + line(ax, 60, ax, 245, 'dm-force') + line(cg, 75, cg, 225, 'dm-motion')
    + label(ax - 15, 40, 'Chosen axis') + label(ca - 52, 128, 'Arm COM: 6 kg')
    + label(ch - 28, 180, 'Hub: 2 kg') + label(cg - 65, 260, 'Assembly COM')
    + label(65, 295, 'All rotation axes point out of the drawing; dashed axis passes through assembly COM.')
    + line(ax, 205, ca, 205, 'dm-rest') + label(Math.min(ax, ca), 228, `d arm = ${f(Math.abs(result.armCenter - axis - translation), 3)} m`);
  body += label(65, 20, `Assembly translated ${f(translation, 2)} m; its chosen axis travels with it.`);
  return {
    html: svg('Move an axis through a uniform arm and point hub; translate their shared reference frame', body)
      + metrics([['Arm about its own COM', `${f(result.armCentroidal, 3)} kg m²`], ['Arm offset m d²', `${f(result.armOffset, 3)} kg m²`],
        ['Point-hub offset m d²', `${f(result.hubOffset, 3)} kg m²`], ['Assembly about chosen axis', `${f(result.aboutAxis, 3)} kg m²`],
        ['Assembly about its own COM', `${f(result.assemblyCentroidal, 3)} kg m²`], ['Assembly COM coordinate', `${f(result.assemblyCenter, 3)} m`]]),
    description: `The assembly has its smallest parallel-axis inertia at its COM, ${f(result.assemblyCenter, 3)} m in the displayed frame. Translating every component and the chosen axis together preserves all distances and both reported inertias. Moving only the chosen axis changes the offset terms.`,
  };
}

function compact(c: Controls): DynamicsScene {
  const k = c.slip / 100, a = c.angle * Math.PI / 180, n = c.load;
  const result = compactTire(k, a, n);
  const px = (value: number) => 65 + (value + .2) / .4 * 275;
  const py = (value: number) => 175 - value * 105;
  let body = label(65, 25, 'Axial force / normal load') + line(65, 175, 340, 175, 'dm-axis')
    + line(px(0), 55, px(0), 280, 'dm-axis');
  for (const value of [-.9, .9]) body += line(65, py(value), 340, py(value), 'dm-rest')
    + label(20, py(value) + 5, f(value, 1));
  const samples = Array.from({ length: 81 }, (_, i) => -.2 + i * .005);
  body += path(samples.map(s => [px(s), py(compactTire(s, 0, n).fx / n)]), 'dm-rest')
    + path(samples.map(s => [px(s), py(compactTire(s, a, n).fx / n)]))
    + dot(px(k), py(result.fx / n), 'dm-force')
    + label(62, 300, '−20%') + label(190, 300, '0') + label(298, 300, '+20% κ')
    + label(65, 55, 'Dashed: α = 0') + label(65, 77, `Solid: α = ${f(c.angle, 1)}°`);
  const cx = 540, cy = 175, scale = 110;
  body += `<circle cx="${cx}" cy="${cy}" r="99" class="dm-rest" fill="none"/>`
    + line(415, cy, 670, cy, 'dm-axis') + line(cx, 50, cx, 290, 'dm-axis')
    + arrow(cx, cy, cx + result.fx / n * scale, cy - result.fy / n * scale)
    + dot(cx + result.fx / n * scale, cy - result.fy / n * scale, 'dm-force')
    + label(420, 25, 'Shared force budget in force space') + label(650, 200, 'Fx/N')
    + label(550, 57, 'Fy/N') + label(445, 320, 'Circle radius μ = 0.9');
  return {
    html: svg('Axial force curve and combined-slip force vector inside its shared friction circle', body, 345)
      + metrics([['Longitudinal Fx', `${f(result.fx, 1)} N`], ['Lateral Fy', `${f(result.fy, 1)} N`],
        ['Shared μN budget', `${f(result.budget, 0)} N`], ['Budget used', `${f(result.fraction * 100, 1)}%`]]),
    description: `At κ = ${f(c.slip, 1)}% and α = ${f(c.angle, 1)}°, both forces share one saturation magnitude. Increasing lateral slip leaves less longitudinal force at the same κ. All three coefficients are hypothetical teaching values; these curves are evaluations of the production force law.`,
  };
}

function tabulated(c: Controls): DynamicsScene {
  const k = c.slip / 100, a = c.angle * Math.PI / 180, n = c.load;
  const result = tabulatedTire(k, a, n, c.speed);
  const px = (value: number) => 65 + value / .18 * 290;
  const py = (value: number) => 255 - value * 220;
  let body = label(65, 25, 'Normalized longitudinal magnitudes')
    + line(65, 255, 355, 255, 'dm-axis') + line(65, 50, 65, 255, 'dm-axis');
  for (const value of [.4, .8]) body += line(65, py(value), 355, py(value), 'dm-rest')
    + label(24, py(value) + 5, f(value, 1));
  const factors = TABLE_TIRE_INPUTS.factors.flat();
  for (const factor of factors) {
    body += path([...TABLE_TIRE_INPUTS.slip, .18].map((s, i) =>
      [px(s), py(TABLE_TIRE_INPUTS.longitudinal[Math.min(4, i)] * factor)]), 'dm-rest');
  }
  const samples = Array.from({ length: 61 }, (_, i) => i * .003);
  body += path(samples.map(s => [px(s), py(tabulatedTire(s, 0, n, c.speed).pureX)]))
    + path(samples.map(s => [px(s), py(Math.abs(tabulatedTire(s, a, n, c.speed).fx) / n)]), 'dm-force')
    + dot(px(Math.abs(k)), py(Math.abs(result.fx) / n), 'dm-force')
    + label(65, 280, '0') + label(245, 280, '12%') + label(320, 280, '18% |κ|')
    + label(70, 308, 'Blue: blended pure curve · orange: mixed result');
  for (let i = 0; i < 4; i++) {
    const x = 395 + i % 2 * 150, y = 55 + Math.floor(i / 2) * 112;
    body += `<rect x="${x}" y="${y}" width="136" height="95" rx="8" class="dm-weight" style="fill-opacity:${.1 + .6 * result.weights[i]}"/>`
      + label(x + 10, y + 26, `${i < 2 ? 3 : 6} m/s · ${i % 2 ? 1000 : 650} N`)
      + label(x + 15, y + 62, `${f(result.weights[i] * 100, 1)}% weight`, 'dm-big');
  }
  body += label(395, 25, 'Four speed × load table weights');
  return {
    html: svg('Four characterized-condition weights, pure-curve interpolation and prescribed mixed-slip attenuation', body, 330)
      + metrics([['Pure longitudinal magnitude / N', f(result.pureX, 4)], ['Longitudinal attenuation', f(result.attenuationX, 4)],
        ['Final Fx at actual load', `${f(result.fx, 1)} N`], ['Final Fy at actual load', `${f(result.fy, 1)} N`],
        ['Speed blend', result.speedClamped ? 'At boundary' : 'Inside 3–6 m/s'], ['Load blend', result.loadClamped ? 'At boundary; actual N still used' : 'Inside 650–1000 N']]),
    description: `Blend the four normalized curves, multiply by the actual ${f(n, 0)} N load, then attenuate for the other slip component. ${result.speedClamped || result.loadClamped ? 'A blend coordinate is clamped; this is boundary reuse, not an extrapolated tire characterization.' : 'The weights add to one.'} The displayed sample values were chosen for teaching; they are not an empirical tire fit.`,
  };
}

function linkage(c: Controls): DynamicsScene {
  const row = evidence.linkage[Math.round(c.sample)];
  const { body } = armScene(row.travelM, .8, false);
  const px = (q: number) => 100 + q / .06 * 480;
  const py = (s: number) => 130 - (s - .4) / .05 * 95;
  let plot = label(100, 25, 'Production-solved poses: spring length versus prescribed hub travel')
    + line(100, 135, 580, 135, 'dm-axis')
    + path(evidence.linkage.map(r => [px(r.travelM), py(r.springLengthM)]));
  for (const length of [.4, .425, .45]) plot += label(22, py(length) + 5, `${f(length * 1000, 0)} mm`);
  for (const point of evidence.linkage) plot += dot(px(point.travelM), py(point.springLengthM), point === row ? 'dm-force' : 'dm-current');
  plot += label(90, 160, '0 mm') + label(525, 160, '60 mm travel');
  return {
    html: svg('A solved trailing-arm pose under prescribed hub height', body)
      + svg('Four saved production solver samples; interpolation line is only a visual guide', plot, 180)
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
  const px = (t: number) => 75 + t / 2 * 570;
  const py = (v: number) => 240 - (v - min + pad) / (max - min + 2 * pad) * 180;
  let plot = label(75, 25, `Actual production-integrator output · synthetic plant · ${names[channel]}`)
    + line(75, 240, 645, 240, 'dm-axis') + line(75, 60, 75, 240, 'dm-axis')
    + path(trace.map(r => [px(r[0]), py(r[channel + 1])]))
    + line(px(row[0]), 50, px(row[0]), 240, 'dm-rest')
    + dot(px(row[0]), py(row[channel + 1]), 'dm-force')
    + label(14, py(max) + 5, f(max, 2)) + label(14, py(min) + 5, f(min, 2))
    + label(70, 270, '0 s') + label(340, 270, '1 s') + label(620, 270, '2 s');
  const diagram = `<rect x="95" y="45" width="220" height="75" rx="10" class="dm-body"/>`
    + label(112, 73, 'Rigid body: z, roll, pitch') + label(112, 98, 'Planar: u, v, yaw rate')
    + line(205, 120, 205, 190, 'dm-spring') + `<circle cx="205" cy="215" r="25" class="dm-current" fill="none"/>`
    + label(245, 155, 'Spring × motion ratio') + label(245, 215, 'Wheel hop zᵢ · spin ωᵢ')
    + line(90, 250, 660, 250, 'dm-rest') + arrow(205, 250, 205, 225)
    + label(390, 65, 'Road contact → normal load') + label(390, 95, 'Slip states → tire forces')
    + label(390, 125, 'Tire forces → body + wheel torque')
    + label(95, 285, 'State/force relationships are schematic; the plot uses saved solver output.');
  return {
    html: svg('Body, wheel-hop and wheel-spin states connected through suspension and tire forces', diagram, 310)
      + svg(`Synthetic ${names[channel]} trace over two seconds`, plot, 290)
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
