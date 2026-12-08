import { beamExample, evaluateBeamExample } from './beam-model-example';
import { solveSuspensionExample } from './suspension-model-example';

type Point = readonly [number, number];
export interface ModelScene { html: string; description: string; }
export type SheetMode = 'flat' | 'pull' | 'push';
export type BeamModelStage = 'geometry' | 'element' | 'loaded';
const n = (value: number) => value.toFixed(2);
const escape = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const xy = (point: Point) => n(point[0]) + ',' + n(point[1]);
const path = (points: Point[], cls: string, close = false) => '<path class="' + cls + '" d="M' + points.map(xy).join('L') + (close ? 'Z' : '') + '"/>';
const text = (x: number, y: number, value: string, cls = '', anchor = 'start') =>
  '<text x="' + n(x) + '" y="' + n(y) + '" class="' + cls + '" text-anchor="' + anchor + '">' + escape(value) + '</text>';
const circle = (p: Point, r: number, cls: string, attrs = '') =>
  '<circle cx="' + n(p[0]) + '" cy="' + n(p[1]) + '" r="' + r + '" class="' + cls + '" ' + attrs + '/>';
function arrow(from: Point, to: Point, cls = 'model-force') {
  const angle = Math.atan2(to[1] - from[1], to[0] - from[0]);
  const headSize = Math.min(8, Math.hypot(to[0] - from[0], to[1] - from[1]) * .4);
  const head = (offset: number): Point => [to[0] - headSize * Math.cos(angle + offset), to[1] - headSize * Math.sin(angle + offset)];
  return path([from, to], cls) + path([head(-.5), to, head(.5)], cls);
}
function verticalGauge(x: number, fromY: number, toY: number) {
  return path([[x, fromY], [x, toY]], 'model-dimension')
    + path([[x - 5, fromY], [x + 5, fromY]], 'model-dimension')
    + path([[x - 5, toY], [x + 5, toY]], 'model-dimension');
}
function clamp(x: number, top: number, bottom: number) {
  return path([[x - 12, top], [x, top], [x, bottom], [x - 12, bottom]], 'model-support', true)
    + [0, 1, 2, 3].map(i => path([[x - 20, top + 8 + i * (bottom - top - 8) / 4], [x - 12, top + i * (bottom - top - 8) / 4]], 'model-rest')).join('');
}
const svg = (width: number, height: number, description: string, content: string, attrs = '') =>
  '<svg viewBox="0 0 ' + width + ' ' + height + '" role="img" aria-label="' + escape(description) + '" ' + attrs + '>' + content + '</svg>';
function result(value: string, label: string, absent = false) {
  return '<div class="model-result' + (absent ? ' model-result-absent' : '') + '"><strong>' + value + '</strong><span>' + label + '</span></div>';
}
const readout = (value: string, label: string) => '<div><strong>' + value + '</strong><span>' + label + '</span></div>';

/** Geometry, idealization and elastic response, with no calibration state. */
export function beamModelScene(stage: BeamModelStage, loadN: number): ModelScene {
  const activeLoad = stage === 'loaded' ? loadN : 0;
  const { reference } = evaluateBeamExample({ loadN: activeLoad });
  const scale = 245, exaggeration = 40, baseline = 108;
  const project = (point: Point, displacement: Point = [0, 0]): Point =>
    [48 + scale * point[0], baseline - scale * (point[1] + exaggeration * displacement[1])];
  const points = reference.nodes.map((p, i) => project(p, reference.displacements[i]));
  const tip = points[points.length - 1];
  let drawing: string;
  if (stage === 'geometry') {
    const radius = scale * beamExample.outerDiameterM / 2;
    drawing = path([[48, baseline - radius], [342, baseline - radius], [342, baseline + radius], [48, baseline + radius]], 'model-surface', true)
      + '<ellipse cx="342" cy="108" rx="4" ry="' + radius + '" class="model-surface"/>'
      + path([[40, baseline], [353, baseline]], 'model-rest')
      + path([[178, 61], [178, baseline - 3]], 'model-dimension')
      + text(178, 48, 'Tube centreline', 'model-small model-motion-text', 'middle')
      + path([[48, 177], [342, 177]], 'model-dimension')
      + path([[48, 168], [48, 186]], 'model-dimension')
      + path([[342, 168], [342, 186]], 'model-dimension')
      + text(195, 207, 'Length: 1.2 m', 'model-label', 'middle');
  } else if (stage === 'element') {
    drawing = path([points[0], tip], 'model-member')
      + path([[48, 91], [48, 125]], 'model-member')
      + path([[342, 91], [342, 125]], 'model-member')
      + circle(points[0], 5, 'model-node') + circle(tip, 5, 'model-node')
      + arrow([342, 90], [342, 55], 'model-motion')
      + arrow([355, 108], [391, 108], 'model-motion')
      + text(312, 37, 'End position', 'model-motion-text model-small', 'middle')
      + '<path d="M316,140 A41,41 0 0 0 370,138" class="model-motion"/>'
      + arrow([363, 144], [370, 138], 'model-motion')
      + text(303, 185, 'Section rotation', 'model-motion-text model-small', 'middle')
      + text(48, 147, 'End 1', 'model-small', 'middle')
      + text(195, 238, 'One reference beam element', 'model-label', 'middle');
  } else {
    drawing = clamp(48, 77, 139) + text(20, 162, 'Fixed', 'model-small')
      + path(reference.nodes.map(p => project(p)), 'model-rest')
      + path(points, 'model-member')
      + [0, 6, 12, 18, 24].map(i => {
        // Screen y points down. Rotation and displacement use the same 40× display factor.
        const angle = -reference.sectionRotationsRad[i] * exaggeration;
        const dx = -10 * Math.sin(angle), dy = 10 * Math.cos(angle);
        return '<g data-section-index="' + i + '" data-section-rotation-rad="' + reference.sectionRotationsRad[i] + '">'
          + path([[points[i][0] - dx, points[i][1] - dy], [points[i][0] + dx, points[i][1] + dy]], 'model-member') + '</g>';
      }).join('')
      + circle(points[0], 4, 'model-node', 'data-fixed="true"')
      + (activeLoad > 0 ? arrow([tip[0], tip[1] - .55 * activeLoad], tip)
        + text(tip[0] - 12, tip[1] - .55 * activeLoad - 9, activeLoad.toFixed(0) + ' N', 'model-force-text model-label', 'end')
        : text(330, 45, 'No load', 'model-muted', 'end'))
      + path([tip, [375, tip[1]]], 'model-dimension')
      + verticalGauge(380, baseline, tip[1])
      + text(380, 187, 'Tip motion', 'model-small model-motion-text', 'middle')
      + text(200, 237, 'Short ticks = section orientation', 'model-small', 'middle');
  }
  const tipMm = reference.tipDisplacementM * 1000;
  const mainDescription = stage === 'geometry'
    ? 'Side view of a 1.2 metre hollow tube. Its centreline gives the path; its section and material give the stiffness.'
    : stage === 'element'
      ? 'A reference beam element replaces a tube segment with a line. Each end has a position and a section orientation; the arrows identify these degrees of freedom, not applied forces.'
      : 'The reference beam is fixed at the left. A downward load moves its free end and rotates its sections. The dashed line is the original axis; displacement and rotation are magnified forty times.';
  const section = circle([210, 105], 66, 'model-surface')
    + circle([210, 105], 66 * (1 - 2 * beamExample.wallThicknessM / beamExample.outerDiameterM), 'model-section-hole')
    + path([[123, 105], [297, 105]], 'model-rest') + path([[210, 21], [210, 182]], 'model-rest')
    + path([[256, 59], [288, 33], [342, 33]], 'model-dimension')
    + text(342, 23, 'Wall: 2 mm', 'model-motion-text model-small', 'end')
    + path([[144, 197], [276, 197]], 'model-dimension')
    + path([[144, 187], [144, 207]], 'model-dimension') + path([[276, 187], [276, 207]], 'model-dimension')
    + text(210, 237, 'Outside diameter: 50 mm', 'model-label', 'middle');
  const mainResult = stage === 'loaded' ? result(tipMm.toFixed(2) + ' mm', 'downward tip movement · unscaled')
    : stage === 'element' ? result('6 per end', 'degrees of freedom in the 3D reference')
      : result('Tube geometry', 'path + cross-section + material');
  const mainNote = stage === 'loaded' ? 'Section rotation and centreline slope are separate quantities in Timoshenko theory.'
    : stage === 'element' ? 'Each end has three translations and three rotations. This side view shows one bending plane.'
      : 'A physical tube can be divided into several reference elements along its path.';
  return {
    html: '<div class="model-pair" data-tube-stage="' + stage + '" data-reference-load-n="' + activeLoad + '" data-tip-mm="' + tipMm + '">'
      + '<section class="model-panel"><h3>' + (stage === 'geometry' ? 'Physical tube' : stage === 'element' ? 'Line-element idealization' : 'Loaded reference beam') + '</h3>'
      + svg(420, 270, mainDescription, drawing) + mainResult + '<p>' + mainNote + '</p></section>'
      + '<section class="model-panel"><h3>Section carried by the model</h3>'
      + svg(420, 270, 'Enlarged end view of the hollow circular section: 50 millimetre outside diameter and 2 millimetre wall thickness.', section)
      + result('Steel · 205 GPa', 'Young’s modulus, a material property')
      + '<p>The section sets area and bending/torsion properties. These properties stay attached to the line element even though its wall is not meshed.</p></section></div>',
    description: stage === 'geometry'
      ? 'Start with the manufactured member: its path, hollow section and material. The enlarged end view makes the wall visible.'
      : stage === 'element'
        ? 'The line element keeps the effect of the tube section without resolving its wall. End translations describe where the section moves; end rotations describe how it turns.'
        : activeLoad === 0
          ? 'With no load the reference axis is straight and the sections are unrotated. Increase the load to see both change while the left end stays fixed.'
          : 'At ' + activeLoad.toFixed(0) + ' N the free end moves ' + tipMm.toFixed(2) + ' mm. Bending produces ' + (reference.bendingTipDisplacementM * 1000).toFixed(2) + ' mm; transverse shear adds ' + (reference.shearTipDisplacementM * 1000).toFixed(3) + ' mm. Shear is small for this long, slender tube.',
  };
}

/** A separate calibration lesson: fit one graph response to the tube reference. */
export function beamCalibrationScene(loadN: number, fitted: boolean): ModelScene {
  const initial = evaluateBeamExample({ loadN });
  const state = fitted ? evaluateBeamExample({ loadN, stiffnessScale: initial.fittedStiffnessScale }) : initial;
  const scale = 245, exaggeration = 40, baseline = 108;
  const project = (point: Point, displacement: Point = [0, 0]): Point =>
    [48 + scale * (point[0] + exaggeration * displacement[0]), baseline - scale * (point[1] + exaggeration * displacement[1])];
  const tube = state.reference.nodes.map((p, i) => project(p, state.reference.displacements[i]));
  const graph = state.graph.nodes.map((p, i) => project(p, state.graph.displacements[i]));
  const originalGraph = state.graph.nodes.map(p => project(p));
  const tipMean: Point = [
    (graph[state.graph.tipNodes[0]][0] + graph[state.graph.tipNodes[1]][0]) / 2,
    (graph[state.graph.tipNodes[0]][1] + graph[state.graph.tipNodes[1]][1]) / 2,
  ];
  const measurement = (tip: Point) => path([[tip[0], tip[1] - 4], [tip[0] + 4, tip[1]], [tip[0], tip[1] + 4], [tip[0] - 4, tip[1]]], 'model-dimension', true)
    + path([tip, [375, tip[1]]], 'model-dimension');
  const loadMark = (tip: Point) => loadN > 0
    ? arrow([tip[0], tip[1] - .55 * loadN], tip) + text(tip[0] - 10, tip[1] - .55 * loadN - 9, loadN.toFixed(0) + ' N', 'model-force-text model-label', 'end')
    : text(330, 45, 'No load', 'model-muted', 'end');
  const fixed = clamp(48, 77, 139) + text(20, 162, 'Fixed', 'model-small');
  const tubeSVG = svg(420, 270, 'A hollow tube is fixed at the left. The downward free-end load bends the tube below its original dashed outline.',
    fixed + path(state.reference.nodes.map(p => project(p)), 'model-rest')
    + path(tube, 'model-member model-tube') + path(tube, 'model-tube-inner')
    + loadMark(tube[tube.length - 1]) + measurement(tube[tube.length - 1])
    + verticalGauge(380, baseline, tube[tube.length - 1][1])
    + text(380, 244, 'Tip motion', 'model-small model-motion-text', 'middle')
    + text(160, 218, 'Hollow steel tube', 'model-small', 'middle'));
  const graphSVG = svg(420, 270, 'An eight-node axial-bar graph has the same fixed end and total load. Its load is shared by the two free-end nodes. The measured response is their mean vertical displacement.',
    fixed
    + state.graph.edges.map(([a, b]) => path([originalGraph[a], originalGraph[b]], 'model-rest')).join('')
    + state.graph.edges.map(([a, b]) => path([graph[a], graph[b]], 'model-member')).join('')
    + graph.map((point, i) => circle(point, 4, 'model-node', 'data-node="' + i + '" data-fixed="' + state.graph.fixedNodes.includes(i) + '"')).join('')
    + (loadN > 0 ? state.graph.tipNodes.map(index => arrow([graph[index][0], graph[index][1] - .55 * loadN / 2], graph[index])).join('')
      + text(tipMean[0] - 8, Math.min(...state.graph.tipNodes.map(index => graph[index][1])) - .55 * loadN / 2 - 12, '2 × ' + (loadN / 2).toFixed(1) + ' N', 'model-force-text model-label', 'end') : text(330, 45, 'No load', 'model-muted', 'end'))
    + measurement(tipMean)
    + verticalGauge(380, baseline, tipMean[1])
    + text(380, 244, 'Mean tip motion', 'model-small model-motion-text', 'middle')
    + text(175, 252, fitted ? 'Same graph; connection stiffness scaled' : 'Initial axial connection stiffness', 'model-small', 'middle'),
    'data-topology="' + escape(JSON.stringify(state.graph.edges)) + '" data-stiffness="' + state.stiffnessScale + '"');
  const referenceMm = state.reference.tipDisplacementM * 1000;
  const graphMm = state.graph.tipDisplacementM * 1000;
  const error = (state.complianceRatio - 1) * 100;
  const description = loadN === 0
    ? 'With no load, both structures return to their original shape. The left end stays fixed.'
    : fitted
      ? 'The mean tip movements now match. Every axial connection stiffness is multiplied by ' + state.fittedStiffnessScale.toFixed(2) + '; the nodes, connections and load are unchanged. The tube properties also stay fixed. This fits one compliance, not the entire displacement field.'
      : 'The same ' + loadN.toFixed(0) + ' N total load moves the reference tip ' + referenceMm.toFixed(2) + ' mm and the mean of the two graph tips ' + graphMm.toFixed(2) + ' mm. Select “Fit mean tip response” to change the axial connection stiffness multiplier.';
  return {
    html: '<div class="model-pair" data-reference-tip-mm="' + referenceMm + '" data-graph-tip-mm="' + graphMm + '" data-load-n="' + loadN + '">'
      + '<section class="model-panel"><h3>Timoshenko reference</h3>' + tubeSVG + result(referenceMm.toFixed(2) + ' mm', 'downward tip movement') + '<p>Fixed target: the tube material and section are unchanged.</p></section>'
      + '<section class="model-panel"><h3>Illustrative JBeam graph</h3>' + graphSVG + result(graphMm.toFixed(2) + ' mm', 'mean downward tip movement') + '<p>Each free-end node carries half the total load. Their mean motion is the fitted response.</p></section></div>'
      + '<div class="model-readouts">' + readout(state.stiffnessScale.toFixed(2), 'Uniform stiffness multiplier s · dimensionless')
      + readout(Math.abs(error).toFixed(1) + '%', 'Mean-tip compliance error')
      + readout('k<sub>j</sub> = s k<sub>j, initial</sub>', 'Axial connection stiffness · N/m') + '</div>',
    description,
  };
}

/** A geometric illustration of model degrees of freedom, not a computed shell displacement. */
export function sheetScene(mode: SheetMode): ModelScene {
  if (!['flat', 'pull', 'push'].includes(mode)) throw new RangeError('Unknown sheet loading mode.');
  const panel = (shell: boolean) => {
    const absent = mode === 'push' && !shell;
    const bend = mode === 'push' && shell ? 1 : 0;
    const stretch = mode === 'pull' ? .2 : 0;
    const curve = (x: number) => x * x * (3 - x) / 2;
    const projected = (x: number, y: number, original = false): Point =>
      [45 + x * 210 * (1 + (original ? 0 : stretch)) + y * 55, 119 - y * 45 + (original ? 0 : bend) * 55 * curve(x)];
    const boundary = (original: boolean) => [
      ...Array.from({ length: 13 }, (_, i) => projected(i / 12, 0, original)),
      ...Array.from({ length: 13 }, (_, i) => projected(1 - i / 12, 1, original)),
    ];
    let drawing = path(boundary(true), 'model-rest', true);
    if (!absent) drawing += path(boundary(false), 'model-surface', true);
    for (let ix = 0; ix < 4; ix++) for (let iy = 0; iy < 3; iy++) {
      const corners = [projected(ix / 4, iy / 3), projected((ix + 1) / 4, iy / 3), projected((ix + 1) / 4, (iy + 1) / 3), projected(ix / 4, (iy + 1) / 3)];
      drawing += path(corners, absent ? 'model-unsupported' : 'model-mesh', true)
        + path([corners[0], corners[2]], absent ? 'model-unsupported' : 'model-mesh');
    }
    drawing += path([[32, 127], [45, 119], [100, 74], [87, 67]], 'model-support', true)
      + text(17, 151, 'Fixed edge', 'model-small');
    const tip = projected(1, .5);
    if (mode === 'pull') drawing += arrow([tip[0], tip[1]], [tip[0] + 52, tip[1]]) + text(264, 44, 'Pull along sheet', 'model-force-text model-label', 'middle');
    if (mode === 'push') drawing += arrow([tip[0], tip[1] - 52], tip) + text(264, 30, 'Push across sheet', 'model-force-text model-label', 'middle');
    if (mode === 'flat') drawing += arrow([195, 97], [242, 97], 'model-motion') + text(250, 102, 'In plane', 'model-small model-motion-text')
      + arrow([195, 97], [195, 42], 'model-motion') + text(183, 28, 'Out of plane', 'model-small model-motion-text', 'middle');
    const side = (x: number, original = false): Point => [60 + 260 * x * (1 + (original ? 0 : stretch)), 245 + (original ? 0 : bend) * 55 * curve(x)];
    drawing += text(60, 209, 'SIDE VIEW', 'model-small model-label')
      + clamp(60, 226, 264) + path([side(0, true), side(1, true)], 'model-rest');
    if (absent) {
      drawing += text(200, 281, 'No transverse solution', 'model-label model-muted', 'middle');
    } else {
      drawing += path(Array.from({ length: 17 }, (_, i) => side(i / 16)), 'model-member');
      if (bend) for (const x of [.25, .5, .75, 1]) {
        const p = side(x), slope = 55 * (3 * x - 1.5 * x * x) / 260;
        const normal: Point = [-slope / Math.hypot(slope, 1), 1 / Math.hypot(slope, 1)];
        drawing += path([[p[0] - 9 * normal[0], p[1] - 9 * normal[1]], [p[0] + 9 * normal[0], p[1] + 9 * normal[1]]], 'model-member');
      }
    }
    const response = mode === 'push' ? (shell ? 'Bending + transverse shear' : 'Not represented') : mode === 'pull' ? 'In-plane strain' : 'Unloaded sheet';
    const note = absent ? 'The membrane lacks transverse bending degrees of freedom.'
      : mode === 'push' ? 'The surface curves; the section markers rotate.'
      : mode === 'pull' ? 'The sheet stretches within its own plane.' : 'The two directions along the surface define its plane.';
    return '<section class="model-panel" data-sheet-response="' + (absent ? 'absent' : mode) + '"><h3>' + (shell ? 'Shell · MITC3+' : 'Membrane · CST') + '</h3>'
      + svg(420, 325, (shell ? 'Shell' : 'Membrane') + ': oblique sheet and side view. ' + note, drawing)
      + result(response, mode === 'flat' ? 'before loading' : 'modelled response', absent) + '<p>' + note + '</p></section>';
  };
  return {
    html: '<div class="model-pair" data-sheet-mode="' + mode + '">' + panel(false) + panel(true) + '</div>',
    description: mode === 'flat' ? 'A sheet has two directions along its surface and a third direction across it. The side view makes that third direction visible.'
      : mode === 'pull' ? 'Both formulations resist stretching and shearing within the sheet. A membrane is sufficient when that is the load path being modelled.'
      : 'A shell includes bending and transverse shear. The membrane shown cannot calculate that independent transverse response; its dashed outline is only the starting geometry.',
  };
}

function springPath(top: Point, bottom: Point) {
  const dx = bottom[0] - top[0], dy = bottom[1] - top[1], length = Math.hypot(dx, dy);
  const normal = [-dy / length, dx / length];
  const points: Point[] = [top, [top[0] + .15 * dx, top[1] + .15 * dy]];
  for (let i = 0; i <= 12; i++) {
    const t = .18 + .64 * i / 12, offset = i === 0 || i === 12 ? 0 : i % 2 ? 8 : -8;
    points.push([top[0] + t * dx + offset * normal[0], top[1] + t * dy + offset * normal[1]]);
  }
  points.push([top[0] + .86 * dx, top[1] + .86 * dy], bottom);
  return path(points, 'model-member');
}

export function suspensionScene(travelMm: number, mountPercent: number, compareMass: boolean): ModelScene {
  const state = solveSuspensionExample({ wheelBumpM: compareMass ? 0 : travelMm / 1000, attachmentFraction: mountPercent / 100 });
  const base = compareMass ? 150 : 338;
  const project = (point: { x: number; z: number }): Point => [50 + point.x * 640, base - point.z * 640];
  const pivot = project(state.geometry.pivot), hub = project(state.geometry.current.hub);
  const attachment = project(state.geometry.current.springAttachment), top = project(state.geometry.topAnchor);
  const center = project(state.geometry.current.armCenter), originalHub = project(state.geometry.reference.hub);
  const compression = state.spring.compressionM * 1000;
  const force = state.balance.springCompressionForceN;
  let drawing = clamp(50, base - 18, base + 18) + path([pivot, originalHub], 'model-rest')
    + path([pivot, hub], 'model-member')
    + circle(pivot, 7, 'model-node', 'data-fixed="true"')
    + circle(originalHub, 31, 'model-rest') + circle(hub, 31, 'model-wheel') + circle(hub, 5, 'model-node');
  drawing += text(8, base + 43, 'Fixed pivot', 'model-small model-label');
  if (compareMass) {
    drawing += [.15, .3, .7, .85].map(fraction => circle([pivot[0] + fraction * (hub[0] - pivot[0]), base], 3, 'model-node')).join('')
      + circle(center, 12, 'model-mass')
      + '<path d="M108,150 A58,58 0 0 0 97.5,116.7" class="model-motion"/>'
      + arrow([101, 123], [97.5, 116.7], 'model-motion')
      + text(104, 94, 'Rotates', 'model-motion-text model-small', 'middle')
      + text(center[0], base + 29, 'COM', 'model-small', 'middle')
      + text(center[0], base + 55, 'Uniform arm: ' + state.input.armMassKg + ' kg', 'model-label', 'middle')
      + text(hub[0], base + 50, 'Hub: ' + state.input.hubMassKg + ' kg', 'model-small', 'middle')
      + arrow(center, [center[0], center[1] - 38], 'model-motion')
      + text(center[0], center[1] - 50, '½ wheel speed', 'model-motion-text', 'middle')
      + arrow(hub, [hub[0], hub[1] - 76], 'model-motion')
      + text(hub[0], hub[1] - 90, 'Wheel speed', 'model-motion-text', 'middle');
  } else {
    drawing += springPath(top, attachment)
      + path([[top[0] - 20, top[1] - 10], [top[0] + 20, top[1] - 10], [top[0] + 20, top[1]], [top[0] - 20, top[1]]], 'model-support', true)
      + text(top[0], top[1] - 21, 'Fixed top mount', 'model-small', 'middle')
      + circle(attachment, 5, 'model-node')
      + text(top[0] - 17, (top[1] + attachment[1]) / 2, 'Spring', 'model-label', 'end')
      + arrow([hub[0], hub[1] + .4 * state.balance.wheelSupportForceN], hub)
      + text(hub[0] - 17, Math.max(hub[1] + 76, base + 55), '100 N extra', 'model-force-text model-label', 'end');
    const direction = state.balance.springForceOnArm;
    const magnitude = Math.hypot(direction.x, direction.z);
    // One shared scale makes force magnitude visible: 0.4 SVG units per newton.
    const forceLength = .4 * force;
    const start: Point = [attachment[0] - direction.x / magnitude * forceLength, attachment[1] + direction.z / magnitude * forceLength];
    drawing += arrow(start, attachment)
      + text(start[0] + 12, start[1] - 8, force.toFixed(0) + ' N extra', 'model-force-text model-label')
      + verticalGauge(482, originalHub[1], hub[1])
      + text(484, hub[1] - 12, travelMm.toFixed(0) + ' mm', 'model-motion-text model-small', 'middle')
      + '<g data-spring-measurement>' + verticalGauge(attachment[0] - 26, base, attachment[1])
      + text(Math.max(175, Math.min(290, attachment[0] - 5)), base + 31, compression.toFixed(1) + ' mm spring travel', 'model-small model-motion-text', 'middle') + '</g>';
  }
  const main = svg(520, compareMass ? 225 : 425, compareMass
    ? 'At the horizontal reference pose, a uniform arm pivots at the fixed chassis. Its centre moves at half the wheel speed; its mass also rotates.'
    : 'A fixed chassis pivot supports a rigid arm and wheel. The compressed spring pushes downward on the arm while an additional upward wheel force acts at the hub. Dashed outlines mark the reference pose.',
  drawing, 'data-wheel-lift-mm="' + (compareMass ? 0 : travelMm) + '"');
  const reference = state.inertia.horizontalReference;
  // At the level pose, v_COM = v_hub/2; rotation supplies the remaining energy.
  const translationKg = state.input.armMassKg / 4;
  const rotationKg = reference.armKineticKg - translationKg;
  const bars = compareMass ? '<h3>Arm contribution to kinetic mass at the wheel</h3>'
    + '<div class="model-energy-row"><span>Uniform ' + state.input.armMassKg + ' kg arm</span><div class="model-energy-track"><div class="model-energy-fill" style="width:' + (100 * translationKg / state.input.armMassKg) + '%"></div><div class="model-energy-fill model-energy-rotation" style="width:' + (100 * rotationKg / state.input.armMassKg) + '%"></div></div><strong>' + reference.armKineticKg + ' kg</strong></div>'
    + '<p data-energy-split>' + translationKg.toFixed(1) + ' kg from centre-of-mass motion + ' + rotationKg.toFixed(1) + ' kg from rotation = ' + reference.armKineticKg.toFixed(0) + ' kg.</p>'
    + '<div class="model-energy-row"><span>Same mass at hub</span><div class="model-energy-track"><div class="model-energy-fill model-energy-fill-alt" style="width:100%"></div></div><strong>' + state.input.armMassKg + ' kg</strong></div>'
    + '<p>Adding the 2 kg hub gives ' + reference.totalKineticKg.toFixed(0) + ' kg equivalent kinetic mass for the arm-and-hub system.</p>' : '';
  return {
    html: '<section class="model-panel" data-suspension-mode="' + (compareMass ? 'mass' : 'force') + '" data-compression-mm="' + compression + '" data-spring-force-n="' + force + '">'
      + '<h3>' + (compareMass ? 'The arm does not move like mass placed at the hub' : 'Wheel motion compresses the spring') + '</h3>'
      + main + bars + '</section>'
      + '<div class="model-readouts">' + (compareMass
        ? readout(reference.armGravityKg.toFixed(0) + ' kg', 'arm contribution to gravity load')
          + readout(reference.armKineticKg.toFixed(0) + ' kg', 'arm contribution to kinetic mass')
          + readout('+' + reference.hubKineticKg.toFixed(0) + ' kg', 'hub contribution to both')
        : readout(travelMm.toFixed(0) + ' mm', 'wheel lift')
          + readout(compression.toFixed(1) + ' mm', 'spring compression')
          + readout(force.toFixed(0) + ' N', 'additional spring force for 100 N at wheel')) + '</div>',
    description: compareMass
      ? 'At this level pose, the 6 kg arm contributes 3 kg to the wheel’s gravity load, but 2 kg to its kinetic mass. The centre moves more slowly than the hub, and rotation contributes to its kinetic energy. Those are different reductions of the same arm.'
      : 'With the spring at ' + mountPercent.toFixed(0) + '% of the arm, ' + travelMm.toFixed(0) + ' mm wheel lift compresses it ' + compression.toFixed(1) + ' mm. Moving both spring mounts inward reduces spring travel and increases the extra force needed to balance the same 100 N wheel load.',
  };
}
