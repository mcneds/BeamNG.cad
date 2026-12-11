/**
 * Illustrative linear-static calculation, not a CAD capture or vehicle calibration.
 * The tube uses the same cantilever formula and 0.9 shear factor as
 * frame_harness/reference.py::analytical_checks. The graph uses the 2D axial
 * tangent K = sum(k g g^T), with k = axialRigidityN / length. That illustrative
 * graph coefficient is independent of the tube's EA. The graph has no bending elements,
 * mass, damping or failure law. Matching its mean tip motion fits one response.
 */
export type BeamExamplePoint = [x: number, y: number];
type Edge = [a: number, b: number];

export const beamExample = Object.freeze({
  lengthM: 1.2,
  depthM: 0.1,
  outerDiameterM: 0.05,
  wallThicknessM: 0.002,
  youngPa: 205e9,
  poisson: 0.29,
  shearFactor: 0.9,
  // An illustrative coefficient for every graph member, not divided tube material.
  axialRigidityN: 2e6,
  defaultLoadN: 100,
  maximumLoadN: 150,
});

const nodes: BeamExamplePoint[] = Array.from({ length: 8 }, (_, i) => [
  Math.floor(i / 2) * beamExample.lengthM / 3,
  (i % 2 - 0.5) * beamExample.depthM,
]);
const edges: Edge[] = [[0, 1], [2, 3], [4, 5], [6, 7]];
for (let bay = 0; bay < 3; bay++) {
  const lower = 2 * bay;
  edges.push([lower, lower + 2], [lower + 1, lower + 3],
    bay % 2 === 0 ? [lower, lower + 3] : [lower + 1, lower + 2]);
}
const members = edges.map(([a, b]) => {
  const dx = nodes[b][0] - nodes[a][0];
  const dy = nodes[b][1] - nodes[a][1];
  const length = Math.hypot(dx, dy);
  return {
    dofs: [2 * a, 2 * a + 1, 2 * b, 2 * b + 1],
    gradient: [-dx / length, -dy / length, dx / length, dy / length],
    stiffness: beamExample.axialRigidityN / length,
  };
});

/** Cholesky solve for this fixture's twelve free DOFs after fixing the clamp. */
function solveSupported(matrix: number[][], load: number[]): number[] {
  const count = load.length;
  const lower = Array.from({ length: count }, () => Array<number>(count).fill(0));
  for (let i = 0; i < count; i++) {
    for (let j = 0; j <= i; j++) {
      let value = matrix[i][j];
      for (let k = 0; k < j; k++) value -= lower[i][k] * lower[j][k];
      if (i === j && !(value > 0)) throw new Error('Teaching graph has an unsupported mode.');
      lower[i][j] = i === j ? Math.sqrt(value) : value / lower[j][j];
    }
  }
  const forward = load.slice();
  for (let i = 0; i < count; i++) {
    for (let j = 0; j < i; j++) forward[i] -= lower[i][j] * forward[j];
    forward[i] /= lower[i][i];
  }
  const result = forward.slice();
  for (let i = count - 1; i >= 0; i--) {
    for (let j = i + 1; j < count; j++) result[i] -= lower[j][i] * result[j];
    result[i] /= lower[i][i];
  }
  return result;
}

function solveUnitLoad() {
  const matrix = Array.from({ length: 16 }, () => Array<number>(16).fill(0));
  for (const member of members) {
    for (let i = 0; i < 4; i++) {
      for (let j = 0; j < 4; j++) {
        matrix[member.dofs[i]][member.dofs[j]] +=
          member.stiffness * member.gradient[i] * member.gradient[j];
      }
    }
  }
  // Both translations at both left nodes are fixed. Each tip node carries -0.5 N.
  const load = Array<number>(16).fill(0);
  load[13] = load[15] = -0.5;
  const displacement = [0, 0, 0, 0, ...solveSupported(
    matrix.slice(4).map(row => row.slice(4)), load.slice(4),
  )];
  const forces = members.map(member => member.stiffness * member.gradient.reduce(
    (sum, direction, i) => sum + direction * displacement[member.dofs[i]], 0,
  ));
  const reactions = matrix.slice(0, 4).map(row => row.reduce(
    (sum, coefficient, i) => sum + coefficient * displacement[i], 0,
  ));
  return { displacement, forces, reactions, compliance: -(displacement[13] + displacement[15]) / 2 };
}

const unitGraph = solveUnitLoad();
const innerDiameterM = beamExample.outerDiameterM - 2 * beamExample.wallThicknessM;
const areaM2 = Math.PI * (beamExample.outerDiameterM ** 2 - innerDiameterM ** 2) / 4;
const secondMomentM4 = Math.PI * (beamExample.outerDiameterM ** 4 - innerDiameterM ** 4) / 64;
const shearPa = beamExample.youngPa / (2 * (1 + beamExample.poisson));
const bendingCompliance = beamExample.lengthM ** 3 / (3 * beamExample.youngPa * secondMomentM4);
const shearCompliance = beamExample.lengthM / (beamExample.shearFactor * shearPa * areaM2);
const referenceCompliance = bendingCompliance + shearCompliance;

/**
 * Physical coordinates/displacements are in metres, with y up. Tip readouts are
 * positive downward. Any display magnification belongs solely to the renderer.
 * Linearity makes scaling the solved unit-load field exact within this model.
 */
export function evaluateBeamExample({
  loadN = beamExample.defaultLoadN,
  stiffnessScale = 1,
}: { loadN?: number; stiffnessScale?: number } = {}) {
  if (!Number.isFinite(loadN) || loadN < 0 || loadN > beamExample.maximumLoadN) {
    throw new RangeError(`Load must be between 0 and ${beamExample.maximumLoadN} N.`);
  }
  if (!Number.isFinite(stiffnessScale) || stiffnessScale <= 0 ||
      !Number.isFinite(unitGraph.compliance / stiffnessScale)) {
    throw new RangeError('Graph stiffness scale must be finite and positive.');
  }
  const graphCompliance = unitGraph.compliance / stiffnessScale;
  const displacementScale = loadN / stiffnessScale;
  if (!Number.isFinite(displacementScale)) throw new RangeError('Graph displacement exceeds the numeric range.');
  const graphDisplacements: BeamExamplePoint[] = nodes.map((_, i) => [
    unitGraph.displacement[2 * i] * displacementScale,
    unitGraph.displacement[2 * i + 1] * displacementScale,
  ]);
  const referenceNodes: BeamExamplePoint[] = Array.from({ length: 25 }, (_, i) => [
    beamExample.lengthM * i / 24, 0,
  ]);
  const referenceDisplacements: BeamExamplePoint[] = referenceNodes.map(([x]) => [0, -loadN * (
    x ** 2 * (3 * beamExample.lengthM - x) / (6 * beamExample.youngPa * secondMomentM4) +
    x / (beamExample.shearFactor * shearPa * areaM2)
  )]);
  // Section rotation is the bending contribution to the centreline slope.
  // Transverse shear adds slope without rotating the section at the clamp.
  const referenceRotationsRad = referenceNodes.map(([x]) =>
    -loadN * x * (2 * beamExample.lengthM - x) / (2 * beamExample.youngPa * secondMomentM4));
  const displaced = (points: BeamExamplePoint[], displacements: BeamExamplePoint[]): BeamExamplePoint[] =>
    points.map(([x, y], i) => [x + displacements[i][0], y + displacements[i][1]]);
  const tipDisplacementM = loadN * graphCompliance;

  return {
    loadN,
    stiffnessScale,
    // Ratios use unit-load compliance, so zero load never produces 0/0.
    fittedStiffnessScale: unitGraph.compliance / referenceCompliance,
    complianceRatio: graphCompliance / referenceCompliance,
    graph: {
      nodes: nodes.map(([x, y]): BeamExamplePoint => [x, y]),
      edges: edges.map(([a, b]): Edge => [a, b]),
      fixedNodes: [0, 1],
      tipNodes: [6, 7],
      displacements: graphDisplacements,
      deformedNodes: displaced(nodes, graphDisplacements),
      tipDisplacementM,
      complianceMPerN: graphCompliance,
      loadsN: nodes.map((_, i): BeamExamplePoint => [0, i >= 6 ? -loadN / 2 : 0]),
      reactionsN: nodes.map((_, i): BeamExamplePoint => i < 2
        ? [unitGraph.reactions[2 * i] * loadN, unitGraph.reactions[2 * i + 1] * loadN] : [0, 0]),
      // Positive member force is tension; uniform stiffness scaling leaves forces unchanged.
      memberForcesN: unitGraph.forces.map(force => force * loadN),
      strainEnergyJ: loadN * tipDisplacementM / 2,
    },
    reference: {
      nodes: referenceNodes,
      displacements: referenceDisplacements,
      sectionRotationsRad: referenceRotationsRad,
      deformedNodes: displaced(referenceNodes, referenceDisplacements),
      tipDisplacementM: loadN * referenceCompliance,
      complianceMPerN: referenceCompliance,
      bendingTipDisplacementM: loadN * bendingCompliance,
      shearTipDisplacementM: loadN * shearCompliance,
      areaM2,
      secondMomentM4,
    },
  };
}
