import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { compactTire, tabulatedTire, parallelAxisExample } from '../src/lib/dynamics-math-example.ts';
import { solveSuspensionExample } from '../src/lib/suspension-model-example.ts';

const evidence = JSON.parse(readFileSync(new URL('../src/data/dynamics-math-example.json', import.meta.url)));
const close = (actual, expected, tolerance = 1e-10) => assert.ok(Math.abs(actual - expected) < tolerance,
  `${actual} differs from ${expected}`);

test('compact-law browser calculation agrees with actual production tire_force samples', () => {
  for (const row of evidence.compact.samples) {
    const result = compactTire(row.slip, row.angleDeg * Math.PI / 180, row.normalN);
    close(result.fx, row.forceN[0]); close(result.fy, row.forceN[1]);
    assert.ok(Math.hypot(result.fx, result.fy) <= result.budget + 1e-10);
  }
  const tiny = compactTire(1e-6, 0, 1000);
  close(tiny.fx / 1e-6, 12000, 1e-4);
  assert.throws(() => compactTire(0, 0, -1), RangeError);
});

test('table interpolation agrees with production, including signed mixed slip and domain clamps', () => {
  for (const row of evidence.tabulated.samples) {
    const result = tabulatedTire(row.slip, row.angleDeg * Math.PI / 180, row.normalN, row.speedMps);
    close(result.fx, row.forceN[0]); close(result.fy, row.forceN[1]);
    close(result.weights.reduce((a, b) => a + b), 1);
  }
  const edge = tabulatedTire(.06, 0, 1000, 6);
  const outside = tabulatedTire(.06, 0, 1300, 8);
  close(outside.fx / edge.fx, 1.3); // Weights clamp; the actual normal load still scales force.
  assert.deepEqual(outside.weights, [0, 0, 0, 1]);
  assert.throws(() => tabulatedTire(0, 0, 1, -1), RangeError);
});

test('analytic teaching arm agrees with production solved linkage and kinetic energy', () => {
  for (const row of evidence.linkage) {
    const result = solveSuspensionExample({ attachmentFraction: .8, wheelBumpM: row.travelM });
    close(result.geometry.armAngleRad, row.angleRad);
    close(result.geometry.current.hub.x, row.hub[1]);
    close(result.spring.lengthM, row.springLengthM);
  }
  const flat = solveSuspensionExample({ wheelBumpM: 0, attachmentFraction: .8 });
  close(flat.balance.springCompressionForceN, 125);
  close(solveSuspensionExample({ wheelBumpM: 0, attachmentFraction: .4 }).balance.springCompressionForceN, 250);
  close(evidence.kinetic.translation_kg, 1.5);
  close(evidence.kinetic.rotation_kg, .5);
  close(flat.inertia.armEquivalentKg, evidence.kinetic.kinetic_mass_kg);
  close(flat.inertia.totalGravityEquivalentKg, 5);
  close(flat.inertia.totalEquivalentKg, 4);
});

test('parallel-axis assembly matches production and keeps intrinsic inertia under global translation', () => {
  const value = parallelAxisExample(0);
  close(value.assemblyCenter, evidence.parallelAxis.centerM[1]);
  close(value.assemblyCentroidal, evidence.parallelAxis.inertiaKgM2[0][0]);
  close(value.aboutAxis, 1.44);
  close(value.assemblyCentroidal, .315);
  const moved = parallelAxisExample(.2, .2);
  close(moved.aboutAxis, value.aboutAxis);
  close(moved.assemblyCentroidal, value.assemblyCentroidal);
  close(parallelAxisExample(value.assemblyCenter).aboutAxis, value.assemblyCentroidal);
});

test('selected reduced trace records its synthetic scope, source provenance and finite refinement', () => {
  assert.match(evidence.reduced.kind, /synthetic/);
  assert.equal(evidence.reduced.trace.length, 51);
  assert.ok(evidence.reduced.trace.flat().every(Number.isFinite));
  close(evidence.reduced.trace[0][1], 0);
  close(evidence.reduced.coarseTimestepS, 2 * evidence.reduced.timestepS);
  evidence.reduced.maxRefinementChange.slice(1).forEach((value, i) => {
    assert.ok(value >= 0 && value <= evidence.reduced.refinementLimits[i]);
  });
  for (const [path, hash] of Object.entries(evidence.sourceSha256)) {
    assert.match(hash, /^[a-f0-9]{64}$/);
    const source = readFileSync(new URL('../../' + path, import.meta.url));
    assert.equal(createHash('sha256').update(source).digest('hex'), hash, `Regenerate the reviewed synthetic fixture after changing ${path}`);
  }
});
