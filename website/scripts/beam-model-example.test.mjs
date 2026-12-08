import assert from 'node:assert/strict';
import test from 'node:test';
import { beamExample, evaluateBeamExample } from '../src/lib/beam-model-example.ts';

function close(actual, expected, label = '') {
  assert.ok(Math.abs(actual - expected) <= 1e-13 + 2e-10 * Math.abs(expected),
    `${label}: ${actual} differs from ${expected}`);
}

test('tube field agrees with the production Timoshenko cantilever reference', () => {
  const { reference } = evaluateBeamExample({ loadN: 1 });
  // Independently checked with reference.py::element_matrix and a three-element
  // assembly, including its 0.9 circular-section shear factor; not fitted data.
  close(reference.areaM2, 3.015928947446207e-4, 'tube area');
  close(reference.secondMomentM4, 8.700955013382299e-8, 'tube second moment');
  close(reference.bendingTipDisplacementM, 3.229250229704091e-5, 'bending');
  close(reference.shearTipDisplacementM, 5.563953295082509e-8, 'shear');
  close(reference.tipDisplacementM, 3.234814182999174e-5, 'total tip response');
  for (const [index, downward] of [[0, 0], [8, 4.80262092536e-6], [16, 1.67813534723e-5], [24, 3.234814182999174e-5]]) {
    close(-reference.displacements[index][1], downward, `reference station ${index / 8}`);
  }
});

test('section rotation leaves the independently calculated shear contribution in the centreline slope', () => {
  const shearPa = beamExample.youngPa / (2 * (1 + beamExample.poisson));
  for (const loadN of [0, 100, 150]) {
    const { reference } = evaluateBeamExample({ loadN });
    close(reference.sectionRotationsRad[0], 0, 'clamped section');
    const spacing = reference.nodes[1][0] - reference.nodes[0][0];
    const expectedShearSlope = -loadN / (beamExample.shearFactor * shearPa * reference.areaM2);
    for (let i = 2; i < reference.nodes.length - 2; i++) {
      const y = offset => reference.displacements[i + offset][1];
      // Fourth-order central difference is exact for this cubic displacement field.
      const slope = (y(-2) - 8 * y(-1) + 8 * y(1) - y(2)) / (12 * spacing);
      close(slope - reference.sectionRotationsRad[i], expectedShearSlope, `station ${i}, ${loadN} N`);
    }
  }
});

test('graph compliance matches an independent method-of-joints energy calculation', () => {
  const { graph } = evaluateBeamExample({ loadN: 1 });
  // Sum (member force / total load)^2 * member length / EA for this truss.
  const expected = (121.625 + 51 * Math.sqrt(0.17)) / beamExample.axialRigidityN;
  close(graph.complianceMPerN, expected, 'mean tip compliance');
  close(graph.tipDisplacementM, -(graph.displacements[6][1] + graph.displacements[7][1]) / 2);
  assert.notEqual(graph.displacements[6][1], graph.displacements[7][1], 'The two tips are not a rigid cross-section.');
});

test('member forces and support reactions balance every node, force and moment', () => {
  const { graph } = evaluateBeamExample({ loadN: 100, stiffnessScale: 1.7 });
  const balance = graph.loadsN.map(([x, y], i) => [x + graph.reactionsN[i][0], y + graph.reactionsN[i][1]]);
  for (const [index, [a, b]] of graph.edges.entries()) {
    const delta = graph.nodes[b].map((value, axis) => value - graph.nodes[a][axis]);
    const length = Math.hypot(...delta);
    for (let axis = 0; axis < 2; axis++) {
      const force = graph.memberForcesN[index] * delta[axis] / length;
      balance[a][axis] += force;
      balance[b][axis] -= force;
    }
  }
  for (const [i, force] of balance.entries()) {
    for (const residual of force) assert.ok(Math.abs(residual) < 1e-8, `node ${i} residual ${residual} N`);
  }
  close(graph.reactionsN[0][0], 1200, 'lower support horizontal');
  close(graph.reactionsN[0][1], 100, 'lower support vertical');
  close(graph.reactionsN[1][0], -1200, 'upper support horizontal');
  assert.ok(Math.abs(graph.reactionsN[1][1]) < 1e-8);
  const moment = graph.nodes.reduce((sum, [x, y], i) => sum +
    x * (graph.loadsN[i][1] + graph.reactionsN[i][1]) -
    y * (graph.loadsN[i][0] + graph.reactionsN[i][0]), 0);
  assert.ok(Math.abs(moment) < 1e-8, `unbalanced moment ${moment} N m`);
});

test('load and uniform stiffness scale physical motion without moving supports or changing topology', () => {
  const initial = evaluateBeamExample({ loadN: 50 });
  const doubledLoad = evaluateBeamExample({ loadN: 100 });
  const doubledStiffness = evaluateBeamExample({ loadN: 50, stiffnessScale: 2 });
  for (let node = 0; node < initial.graph.nodes.length; node++) {
    for (let axis = 0; axis < 2; axis++) {
      close(doubledLoad.graph.displacements[node][axis], 2 * initial.graph.displacements[node][axis]);
      close(doubledStiffness.graph.displacements[node][axis], initial.graph.displacements[node][axis] / 2);
    }
  }
  close(doubledLoad.reference.tipDisplacementM, 2 * initial.reference.tipDisplacementM);
  assert.deepEqual(doubledStiffness.reference, initial.reference);
  assert.deepEqual(doubledStiffness.graph.memberForcesN, initial.graph.memberForcesN);
  for (const state of [initial, doubledLoad, doubledStiffness]) {
    assert.deepEqual(state.graph.nodes, initial.graph.nodes);
    assert.deepEqual(state.graph.edges, initial.graph.edges);
    for (const node of state.graph.fixedNodes) {
      assert.deepEqual(state.graph.displacements[node], [0, 0]);
      assert.deepEqual(state.graph.deformedNodes[node], state.graph.nodes[node]);
    }
    assert.deepEqual(state.reference.deformedNodes[0], state.reference.nodes[0]);
  }
});

test('zero load returns undeformed geometry and still has a finite compliance fit', () => {
  const state = evaluateBeamExample({ loadN: 0 });
  assert.deepEqual(state.graph.deformedNodes, state.graph.nodes);
  assert.deepEqual(state.reference.deformedNodes, state.reference.nodes);
  assert.equal(state.graph.strainEnergyJ, 0);
  assert.ok(state.graph.displacements.flat().every(value => value === 0));
  close(state.complianceRatio, 2.2049618713862);
  close(state.fittedStiffnessScale, 2.2049618713862);
  assert.ok(state.graph.complianceMPerN > 0);
});

test('fitting matches the mean tip response while leaving an interior field mismatch', () => {
  const initial = evaluateBeamExample();
  for (const loadN of [0, 50, 100, 150]) {
    const fitted = evaluateBeamExample({ loadN, stiffnessScale: initial.fittedStiffnessScale });
    close(fitted.graph.tipDisplacementM, fitted.reference.tipDisplacementM);
    close(fitted.complianceRatio, 1);
    assert.deepEqual(fitted.graph.nodes, initial.graph.nodes);
    assert.deepEqual(fitted.graph.edges, initial.graph.edges);
  }
  const fitted = evaluateBeamExample({ loadN: 100, stiffnessScale: initial.fittedStiffnessScale });
  const stationMean = -(fitted.graph.displacements[2][1] + fitted.graph.displacements[3][1]) / 2;
  const referenceStation = -fitted.reference.displacements[8][1];
  assert.ok(stationMean / referenceStation > 1.2, 'A tip-only fit must not be presented as matching the entire field.');
});

test('axial strain energy agrees with external work at initial and fitted stiffness', () => {
  const initial = evaluateBeamExample();
  for (const stiffnessScale of [1, initial.fittedStiffnessScale]) {
    const { graph } = evaluateBeamExample({ loadN: 150, stiffnessScale });
    const energy = graph.edges.reduce((sum, [a, b], i) => {
      const length = Math.hypot(...graph.nodes[b].map((value, axis) => value - graph.nodes[a][axis]));
      return sum + graph.memberForcesN[i] ** 2 * length / (2 * beamExample.axialRigidityN * stiffnessScale);
    }, 0);
    close(energy, graph.strainEnergyJ, 'member energy');
    const work = graph.loadsN.reduce((sum, force, i) => sum +
      force[0] * graph.displacements[i][0] + force[1] * graph.displacements[i][1], 0) / 2;
    close(energy, work, 'external work');
  }
});

test('invalid inputs are rejected and returned arrays do not alter the teaching fixture', () => {
  for (const loadN of [-1, 151, NaN, Infinity, '100']) {
    assert.throws(() => evaluateBeamExample({ loadN }), RangeError);
  }
  for (const stiffnessScale of [0, -1, NaN, Infinity, '1', Number.MIN_VALUE]) {
    assert.throws(() => evaluateBeamExample({ stiffnessScale }), RangeError);
  }
  const state = evaluateBeamExample();
  state.graph.nodes[0][0] = 100;
  state.graph.edges[0][0] = 7;
  const fresh = evaluateBeamExample();
  assert.equal(fresh.graph.nodes[0][0], 0);
  assert.deepEqual(fresh.graph.edges[0], [0, 1]);
});
