import data from '../data/structural-examples.json';

export type StructuralKind = 'membrane' | 'condensation' | 'shell' | 'cad-reference' | 'graph-response' | 'modal';

export const structuralLessons: Record<StructuralKind, { title: string; prompt: string; choices: string[]; initial: number }> = {
  membrane: { title: 'A constant-strain patch with a solved energy check', prompt: 'The four triangles share the same imposed affine shear field.', choices: ['Original geometry', 'Imposed shear'], initial: 1 },
  condensation: { title: 'Ten sheet coordinates become eight boundary coordinates', prompt: 'Compare the full operator, its Schur complement, and a different problem with a clamped centre.', choices: ['Full patch', 'Condensed boundary', 'Clamp the centre'], initial: 1 },
  shell: { title: 'Refine the actual MITC3+ bending solution', prompt: 'Both meshes use the same material, thickness, clamp and total transverse force.', choices: ['Coarse: 4 × 2 cells', 'Fine: 16 × 3 cells'], initial: 1 },
  'cad-reference': { title: 'Assemble a sheet into the tube reference', prompt: 'The same perimeter members, supports and unit load are used in both solves.', choices: ['Tube perimeter', 'Add welded membrane'], initial: 1 },
  'graph-response': { title: 'Solve a supported three-dimensional axial graph', prompt: 'Three fixed base nodes support a loaded apex. Load scaling is exact for this linear operator.', choices: ['1 N at the apex', '2 N at the apex'], initial: 0 },
  modal: { title: 'Stiffness and mass set the vibration frequency', prompt: 'These frequencies come from the production mass-normalized eigenvalue calculation.', choices: ['Baseline', 'Four times the stiffness', 'Four times both masses'], initial: 0 },
};

const number = (value: number, digits = 3) => value.toLocaleString('en-US', { maximumFractionDigits: digits, minimumFractionDigits: digits });
const path = (points: number[][], edges: number[][]) => edges.map(([a, b]) => `M${points[a].join(',')}L${points[b].join(',')}`).join('');
const edgesOf = (faces: number[][]) => [...new Map(faces.flatMap(face => face.map((a, i) => {
  const b = face[(i + 1) % face.length]; const edge = [Math.min(a, b), Math.max(a, b)];
  return [edge.join('-'), edge] as const;
}))).values()];
const line = (d: string, style = 'current') => `<path d="${d}" class="structural-${style}"/>`;
const label = (x: number, y: number, value: string, anchor = 'start') => `<text x="${x}" y="${y}" text-anchor="${anchor}">${value}</text>`;
const dot = (p: number[], radius = 4, extra = '') => `<circle cx="${p[0]}" cy="${p[1]}" r="${radius}" class="structural-node ${extra}"/>`;
const arrow = (from: number[], to: number[]) => {
  const dx = to[0] - from[0], dy = to[1] - from[1], length = Math.hypot(dx, dy), ux = dx / length, uy = dy / length;
  return line(`M${from}L${to}M${to[0] - 8 * ux + 4 * uy},${to[1] - 8 * uy - 4 * ux}L${to}L${to[0] - 8 * ux - 4 * uy},${to[1] - 8 * uy + 4 * ux}`, 'force');
};
const svg = (body: string, description: string, viewBox: string) => `<svg viewBox="${viewBox}" role="img" aria-label="${description}">${body}</svg>`;
const panel = (title: string, body: string, caption = '') => `<div class="structural-panel"><p class="structural-panel-title">${title}</p>${body}${caption ? `<p class="structural-panel-caption">${caption}</p>` : ''}</div>`;
const pair = (first: string, second: string) => `<div class="structural-panels">${first}${second}</div>`;
const readouts = (rows: [string, string][]) => `<dl class="structural-readouts">${rows.map(([name, value]) => `<div><dt>${name}</dt><dd>${value}</dd></div>`).join('')}</dl>`;

function patchGeometry(displacement: number[][], condensed = false) {
  const patch = data.membrane, scale = 1500;
  const project = (point: number[]) => [55 + point[0] * 220, 290 - point[1] * 220];
  const rest = patch.points_m.map(project);
  const moved = patch.points_m.map((point, i) => project([point[0] + scale * displacement[i][0], point[1] + scale * displacement[i][1]]));
  const perimeter = [[0, 1], [1, 2], [2, 3], [3, 0]];
  let html = line(path(rest, edgesOf(patch.faces)), 'rest');
  html += line(path(moved, condensed ? perimeter : edgesOf(patch.faces)));
  if (condensed) html += line(path(moved, [[0, 4], [1, 4], [2, 4], [3, 4]]), 'reconstructed');
  html += moved.map((point, i) => dot(point, 5, i === 4 && condensed ? 'structural-recovered' : '') + label(point[0] - 10, point[1] + (i < 2 ? 22 : -12), String(i))).join('');
  return html;
}

function matrixPlot(matrix: number[][]) {
  const cell = 220 / matrix.length, x0 = 430, y0 = 70;
  const scale = Math.max(...data.membrane.stiffness_n_m.flat().map(Math.abs));
  let html = '';
  matrix.forEach((row, i) => row.forEach((value, j) => {
    html += `<rect x="${x0 + j * cell}" y="${y0 + i * cell}" width="${cell - 1}" height="${cell - 1}" class="structural-matrix-${value >= 0 ? 'positive' : 'negative'}" opacity="${Math.sqrt(Math.abs(value) / scale)}"><title>K[${i}, ${j}] = ${value.toExponential(4)} N/m</title></rect>`;
  }));
  matrix.forEach((_, i) => {
    const dof = `${Math.floor(i / 2)}${i % 2 ? 'y' : 'x'}`;
    html += label(x0 + (i + .5) * cell, y0 - 9, dof, 'middle');
    html += label(x0 - 9, y0 + (i + .65) * cell, dof, 'end');
  });
  return html;
}

function membraneScene(state: number) {
  const patch = data.membrane, loaded = state === 1;
  const displacement = loaded ? patch.displacement_m : patch.points_m.map(() => [0, 0]);
  const geometry = panel('Four CST triangles · 1 m × 1 m',
    svg(patchGeometry(displacement), 'Four-triangle sheet patch with affine nodal shear.', '20 40 320 290'),
    'Grey: original geometry · blue: current shape. Motion magnified 1,500×.');
  const values = panel('The same strain in every triangle', readouts([
    ['Engineering shear strain γxy', loaded ? '0.000100' : '0'],
    ['Shear stress τxy', `${loaded ? number(patch.shear_stress_pa / 1e6) : '0.000'} MPa`],
    ['Elastic energy ½ uᵀ K u', `${loaded ? number(patch.energy_j, 6) : '0.000000'} J`],
  ]));
  return { html: pair(geometry, values),
    description: loaded ? `Top-edge motion is 0.100 mm; the centre moves 0.050 mm. Every triangle has the same shear strain. The production stiffness gives ${number(patch.energy_j, 9)} J, equal to the uniform-shear analytical energy.` : 'The original sheet geometry has zero displacement and zero strain energy. Select imposed shear to apply the declared displacement field.' };
}

function condensationScene(state: number) {
  const patch = data.membrane, reduction = patch.condensation;
  const displacement = patch.displacement_m.map(point => point.slice());
  if (state === 2) displacement[4] = [0, 0];
  const matrix = state === 0 ? patch.stiffness_n_m : state === 1 ? reduction.matrix_n_m : patch.stiffness_n_m.slice(0, 8).map(row => row.slice(0, 8));
  const scale = Math.max(...patch.stiffness_n_m.flat().map(Math.abs));
  const body = pair(
    panel('Sheet geometry and retained nodes',
      svg(patchGeometry(displacement, state === 1), 'Sheet geometry with retained boundary nodes and the centre coordinate.', '20 40 320 290'),
      `Motion magnified 1,500×. ${state === 1 ? 'The dashed interior is recovered after condensation.' : state === 2 ? 'The centre is held fixed.' : 'All five nodes remain in the full operator.'}`),
    panel(state === 0 ? 'Full K: 10 × 10' : state === 1 ? 'Schur complement: 8 × 8' : 'Clamped-centre Kbb: 8 × 8',
      svg(matrixPlot(matrix), 'Stiffness matrix for the selected sheet coordinate system.', '395 40 285 270'),
      `Blue: positive · orange: negative. Shared √(|Kij| / Kmax) shading; Kmax = ${number(scale / 1e6, 3)} MN/m.`),
  );
  const description = state === 2
    ? `Holding the centre fixed changes the problem. Its energy is ${number(reduction.clamped_center_energy_j, 6)} J instead of ${number(patch.energy_j, 6)} J, under the same outer-node motion.`
    : `${state === 1 ? 'The dashed interior is reconstructed after condensation' : 'The full patch solves the interior equilibrium'}. The centre moves 0.050 mm, the energy is ${number(patch.energy_j, 6)} J, and the retained boundary reactions agree. No load is applied to the interior node.`;
  return { html: body, description };
}

function shellScene(state: number) {
  const strip = data.shell[state], factor = 6;
  const project = (point: number[]) => [40 + 270 * (point[0] + .7 * point[1]), 270 - 600 * (point[2] + .35 * point[1])];
  const rest = strip.points_m.map(project);
  const moved = strip.points_m.map((point, i) => project(point.map((value, axis) => value + factor * strip.displacement_m[i][axis])));
  let body = '';
  body += line(path(rest, edgesOf(strip.faces)), 'rest') + line(path(moved, edgesOf(strip.faces)));
  body += strip.points_m.slice(0, strip.width_steps + 1).map((_, i) => `<rect x="${rest[i][0] - 4}" y="${rest[i][1] - 4}" width="8" height="8" class="structural-support"/>`).join('');
  const tip = project(strip.points_m[strip.points_m.length - 1]);
  body += arrow([tip[0], tip[1] - 28], [tip[0], tip[1] - 72]);
  const geometry = panel(`${strip.points_m.length} vertices · ${strip.faces.length} triangles`,
    svg(body, 'Solved MITC3+ strip with a fixed left edge and transverse tip load.', '20 140 350 150'),
    'Fixed left edge · 2 mm thickness. Unit load in +z; deformation magnified 6×.');
  const plot = (x: number, deflection: number) => [445 + 230 * x, 280 - 180 * deflection / strip.beam_limit_m_n];
  const selected: number[][] = [];
  for (let i = 0; i <= strip.length_steps; i++) {
    const row = strip.displacement_m.slice(i * (strip.width_steps + 1), (i + 1) * (strip.width_steps + 1));
    selected.push(plot(i / strip.length_steps, row.reduce((sum, point) => sum + point[2], 0) / row.length));
  }
  const reference = Array.from({ length: 41 }, (_, i) => { const x = i / 40; return plot(x, strip.beam_limit_m_n * x * x * (3 - x) / 2); });
  body = line('M445,65V280H682', 'axis');
  body += line('M' + reference.map(point => point.join(',')).join('L'), 'reference');
  body += line('M' + selected.map(point => point.join(',')).join('L')) + selected.map(point => dot(point, 2.5)).join('');
  body += label(438, 285, '0', 'end') + label(438, 105, number(strip.beam_limit_m_n * 1000, 2), 'end');
  body += label(445, 302, '0') + label(675, 302, '1 m', 'end');
  const response = panel('Transverse displacement (mm)',
    svg(body, 'Solved strip displacement compared with the analytical thin-beam limit along its one metre length.', '385 45 315 275'),
    `Tip compliance error ${number(strip.relative_error * 100, 3)}%. Blue: solved response · dashed: beam limit.`);
  return { html: pair(geometry, response),
    description: `The ${strip.length_steps} × ${strip.width_steps} mesh gives ${number(strip.compliance_m_n * 1000, 6)} mm/N of load-weighted tip compliance. The thin-beam limit is ${number(strip.beam_limit_m_n * 1000, 6)} mm/N. Blue: solved mean displacement across the width; dashed: beam limit. Poisson’s ratio is zero for this diagnostic.` };
}

function referenceScene(state: number) {
  const frame = data.cad_reference, selected = frame.states[state], factor = 5000;
  const project = (point: number[]) => [65 + point[0] * 220 + point[2] * 90, 285 - point[1] * 220 - point[2] * 130];
  const rest = frame.points_m.map(project);
  const moved = frame.points_m.map((point, i) => project(point.map((value, axis) => value + factor * selected.displacements_m[i][axis])));
  let body = '';
  if (state === 1) body += `<polygon points="${[0, 1, 2, 3].map(i => project(data.membrane.points_m[i]).join(',')).join(' ')}" class="structural-sheet"/>`;
  body += line(path(rest, frame.elements), 'rest') + line(path(moved, frame.elements));
  body += moved.map(point => dot(point)).join('');
  body += frame.supports_m.map(point => { const p = project(point); return `<rect x="${p[0] - 5}" y="${p[1] - 5}" width="10" height="10" class="structural-support"/>`; }).join('');
  body += frame.loads.map(load => { const p = project(load.point_m); return arrow([p[0] - 45, p[1] - 15], [p[0], p[1] - 15]); }).join('');
  const geometry = panel('Reference nodes and element chords',
    svg(body, 'Solved tube perimeter with or without the condensed membrane contribution.', '15 30 330 275'),
    'Grey: original geometry · blue: solved nodes. Both states use 5,000× magnification.');
  const values = panel('Load and response', readouts([
    ['Load-weighted displacement / force', `${number(selected.compliance_m_n * 1e6, 6)} µm/N`],
    ['Two top forces', '0.5 N + 0.5 N'],
    ['Supports', 'Squares fix translations; the offset support removes rigid tilt.'],
  ]));
  return { html: pair(geometry, values),
    description: `${selected.label}: ${number(selected.compliance_m_n * 1e6, 6)} µm/N. The membrane carries the in-plane shear through the declared perimeter welds. This synthetic regression uses section properties supplied directly; it is not a captured vehicle or a generated JBeam graph.` };
}

function graphScene(state: number) {
  const graph = data.graph, load = state + 1, factor = 1000;
  const project = (point: number[]) => [180 + 200 * point[0] + 85 * point[1], 285 - 240 * point[2] - 85 * point[1]];
  const rest = graph.points_m.map(project);
  const moved = graph.points_m.map((point, i) => project(point.map((value, axis) => value + load * factor * graph.displacement_m[i][axis])));
  let body = '';
  body += line(path(rest, graph.edges), 'rest') + line(path(moved, graph.edges));
  body += rest.slice(0, 3).map((point, i) => `<rect x="${point[0] - 5}" y="${point[1] - 5}" width="10" height="10" class="structural-support"/>` + label(point[0] + 10, point[1], 'ABC'[i])).join('');
  body += dot(moved[3], 6) + label(moved[3][0] + 12, moved[3][1], 'D');
  body += arrow([rest[3][0], rest[3][1] - 35], [rest[3][0], rest[3][1] - 3]);
  const geometry = panel('Four nodes · six axial connections',
    svg(body, 'A tetrahedral axial graph with three fixed base nodes and a loaded apex.', '20 40 310 290'),
    'Motion magnified 1,000×. Every connection has stiffness 10,000 N/m.');
  const values = panel('Response to the selected load', readouts([
    ['Apex motion', `${number(load * graph.compliance_m_n * 1e6)} µm`],
    ['Total upward reaction', `${load.toFixed(1)} N`],
    ['Elastic energy', `${number(load * load * graph.energy_j * 1e6)} µJ`],
    ['Vertical stiffness', '19,726.027 N/m'],
  ]));
  return { html: pair(geometry, values),
    description: `${load} N gives ${number(load * graph.compliance_m_n * 1e6)} µm of downward apex motion. Doubling force doubles displacement and quadruples strain energy. This is a declared synthetic forward solve with fixed spring coefficients; no reference target or fitting step is used.` };
}

function modalScene(state: number) {
  const selected = data.modal.cases[state], frequencies = data.graph.frequencies_hz.slice(6);
  let body = '';
  const rest = [[90, 118], [290, 118]], moved = [[120, 118], [270, 118]];
  body += line(path(rest, [[0, 1]]), 'rest') + line(path(moved, [[0, 1]]));
  body += rest.map(point => `<circle cx="${point[0]}" cy="${point[1]}" r="15" class="structural-ghost"/>`).join('');
  body += moved.map(point => dot(point, 16)).join('');
  body += arrow([80, 85], [115, 85]) + arrow([315, 85], [280, 85]);
  body += label(120, 160, `${selected.masses_kg[0]} kg`, 'middle') + label(270, 160, `${selected.masses_kg[1]} kg`, 'middle');
  body += label(195, 199, `k = ${selected.spring_n_m} N/m`, 'middle');
  const geometry = panel('Free two-mass mode',
    svg(body, 'Two point masses moving in opposite directions in their axial vibration mode.', '60 60 280 160')
      + readouts([['Two-mass frequency', `${number(selected.analytical_hz, 6)} Hz`]]),
    'Arbitrary amplitude; the centre of mass stays fixed. Mode shape: (1, −2/3).');
  body = '';
  const peak = frequencies[frequencies.length - 1];
  frequencies.forEach((frequency, index) => {
    const height = 150 * frequency / peak;
    body += `<rect x="${427 + index * 39}" y="${270 - height}" width="24" height="${height}" class="structural-spectrum"/>`;
    body += label(439 + index * 39, 291, String(index + 7), 'middle');
  });
  body += line('M415,95V270H680', 'axis') + label(410, 109, `${number(peak, 3)} Hz`);
  const spectrum = panel('Tetrahedron free-body spectrum',
    svg(body, 'Six elastic modes of the baseline tetrahedral graph.', '395 80 305 230'),
    'Same graph as the response lesson, with baseline mass and stiffness. Modes 1–6 are rigid motion at zero frequency.');
  return { html: pair(geometry, spectrum),
    description: `The selected two-mass case has frequency ${number(selected.analytical_hz, 6)} Hz. Four times the stiffness doubles frequency; four times both masses halves it. The separate tetrahedron spectrum is unchanged by these two-mass controls and reaches ${number(peak, 6)} Hz with 2 kg at every node.` };
}

export function structuralScene(kind: StructuralKind, state: number) {
  if (!Number.isInteger(state) || state < 0 || state >= structuralLessons[kind].choices.length) throw new RangeError('Unknown structural lesson state');
  switch (kind) {
    case 'membrane': return membraneScene(state);
    case 'condensation': return condensationScene(state);
    case 'shell': return shellScene(state);
    case 'cad-reference': return referenceScene(state);
    case 'graph-response': return graphScene(state);
    case 'modal': return modalScene(state);
  }
}
