import assert from 'node:assert/strict';
import test from 'node:test';
import {
  DEFAULT_SUSPENSION_INPUTS,
  SUSPENSION_EXAMPLE_GEOMETRY,
  SUSPENSION_EXAMPLE_LIMITS,
  horizontalSuspensionReference,
  solveSuspensionExample,
} from '../src/lib/suspension-model-example.ts';

function close(actual, expected, tolerance = 1e-11) {
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual} differs from ${expected}`);
}

function compressionFromPoints(state) {
  const a = state.geometry.current.springAttachment;
  const top = state.geometry.topAnchor;
  return state.spring.referenceLengthM - Math.hypot(a.x - top.x, a.z - top.z);
}

test('horizontal reference has a vertical spring and the exact lever ratio', () => {
  for (const attachmentFraction of [0.3, 0.6, 0.85]) {
    const state = solveSuspensionExample({ attachmentFraction, wheelBumpM: 0 });
    assert.deepEqual(state.geometry.current, state.geometry.reference);
    close(state.geometry.armAngleRad, 0);
    close(state.spring.compressionM, 0);
    close(state.spring.motionRatio, attachmentFraction);
    close(state.balance.springCompressionForceN, 100 / attachmentFraction);
    close(state.balance.springForceOnArm.x, 0);
    close(state.balance.springForceOnArm.z, -100 / attachmentFraction);
  }
});

test('the prescribed geometry preserves a rigid arm and nonsingular height constraint', () => {
  for (const wheelBumpM of [0, 0.01, 0.04, SUSPENSION_EXAMPLE_LIMITS.wheelBumpM.max]) {
    const state = solveSuspensionExample({ wheelBumpM });
    const { hub, springAttachment, armCenter } = state.geometry.current;
    close(Math.hypot(hub.x, hub.z), SUSPENSION_EXAMPLE_GEOMETRY.armLengthM);
    close(Math.hypot(springAttachment.x, springAttachment.z), state.geometry.attachmentDistanceM);
    close(armCenter.x, hub.x / 2);
    close(armCenter.z, hub.z / 2);
    close(hub.z, wheelBumpM);
    close(state.geometry.topAnchor.x, state.geometry.reference.springAttachment.x);
    close(state.geometry.topAnchor.z, SUSPENSION_EXAMPLE_GEOMETRY.springTopHeightM);
    // Jacobian of [hub_x^2 + hub_z^2 - L^2, hub_z - q] has determinant 2 hub_x.
    assert.ok(2 * hub.x > 0, 'hub-height prescription must retain full constraint rank');
    assert.ok(state.spring.lengthM > 0);
    assert.ok(state.spring.motionRatio > 0);
  }
});

test('instantaneous motion ratio and incremental work match geometric perturbations', () => {
  const step = 1e-6;
  for (const attachmentFraction of [0.3, 0.6, 0.85]) {
    for (const wheelBumpM of [0.005, 0.03, 0.055]) {
      const state = solveSuspensionExample({ attachmentFraction, wheelBumpM });
      const lo = solveSuspensionExample({ attachmentFraction, wheelBumpM: wheelBumpM - step });
      const hi = solveSuspensionExample({ attachmentFraction, wheelBumpM: wheelBumpM + step });
      const derivative = (compressionFromPoints(hi) - compressionFromPoints(lo)) / (2 * step);
      close(state.spring.motionRatio, derivative, 1e-9);
      close(state.balance.springCompressionForceN * derivative, state.balance.wheelSupportForceN, 1e-6);
    }
  }
});

test('additional spring force points downward and balances wheel torque about the pivot', () => {
  for (const attachmentFraction of [0.3, 0.85]) {
    for (const wheelBumpM of [0, 0.04, 0.06]) {
      for (const wheelSupportForceN of [0, 100, 1000]) {
        const state = solveSuspensionExample({ attachmentFraction, wheelBumpM, wheelSupportForceN });
        const { springAttachment: a, hub } = state.geometry.current;
        const force = state.balance.springForceOnArm;
        close(a.x * force.z - a.z * force.x + hub.x * wheelSupportForceN, 0, 1e-10);
        close(Math.hypot(force.x, force.z), state.balance.springCompressionForceN);
        assert.ok(force.z <= 0);
        assert.equal(state.balance.baselineWeightsBalanced, true);
      }
    }
  }
});

test('moving the spring inward reduces travel and increases force without changing inertia', () => {
  const outer = solveSuspensionExample({ attachmentFraction: 0.85 });
  const middle = solveSuspensionExample({ attachmentFraction: 0.6 });
  const inner = solveSuspensionExample({ attachmentFraction: 0.3 });
  assert.ok(inner.spring.compressionM < middle.spring.compressionM);
  assert.ok(middle.spring.compressionM < outer.spring.compressionM);
  assert.ok(inner.balance.springCompressionForceN > middle.balance.springCompressionForceN);
  assert.ok(middle.balance.springCompressionForceN > outer.balance.springCompressionForceN);
  assert.deepEqual(inner.inertia, outer.inertia);
});

test('uniform-arm and hub energy match independent nodal quadrature at finite bump', () => {
  const step = 1e-6;
  const travelRate = 0.7;
  // Two-point Gauss quadrature exactly integrates the squared velocity along a rod.
  const positions = [0.5 - 1 / (2 * Math.sqrt(3)), 0.5 + 1 / (2 * Math.sqrt(3))];
  for (const wheelBumpM of [0.001, 0.03, 0.059]) {
    const state = solveSuspensionExample({ wheelBumpM });
    const lo = solveSuspensionExample({ wheelBumpM: wheelBumpM - step }).geometry.current.hub;
    const hi = solveSuspensionExample({ wheelBumpM: wheelBumpM + step }).geometry.current.hub;
    const hubVelocity = { x: (hi.x - lo.x) * travelRate / (2 * step), z: (hi.z - lo.z) * travelRate / (2 * step) };
    const hubSpeedSquared = hubVelocity.x ** 2 + hubVelocity.z ** 2;
    const armEnergy = positions.reduce((sum, fraction) =>
      sum + 0.5 * (state.input.armMassKg / 2) * fraction ** 2 * hubSpeedSquared, 0);
    const hubEnergy = 0.5 * state.input.hubMassKg * hubSpeedSquared;
    close(armEnergy, 0.5 * state.inertia.armEquivalentKg * travelRate ** 2, 1e-9);
    close(hubEnergy, 0.5 * state.inertia.hubEquivalentKg * travelRate ** 2, 1e-9);
    close(armEnergy + hubEnergy, 0.5 * state.inertia.totalEquivalentKg * travelRate ** 2, 1e-9);
    assert.ok(state.inertia.totalEquivalentKg > state.inertia.horizontalEquivalentKg);
  }
});

test('gravity and kinetic equivalent masses remain distinct and mass changes do not alter additional-force balance', () => {
  assert.deepEqual(horizontalSuspensionReference(6, 2), {
    armGravityKg: 3, hubGravityKg: 2, totalGravityKg: 5,
    armKineticKg: 2, hubKineticKg: 2, totalKineticKg: 4, allMassAtHubKineticKg: 8,
  });
  const state = solveSuspensionExample({ wheelBumpM: 0 });
  close(state.inertia.armAboutPivotKgM2, 0.72);
  close(state.inertia.totalEquivalentKg, 4);
  close(state.inertia.allMassAtHubEquivalentKg, 8);
  const changedMass = solveSuspensionExample({ hubMassKg: 9 });
  assert.deepEqual(changedMass.balance, solveSuspensionExample().balance);
  const step = 1e-5;
  const lo = solveSuspensionExample({ wheelBumpM: 0.03 - step }).geometry.current;
  const hi = solveSuspensionExample({ wheelBumpM: 0.03 + step }).geometry.current;
  const gravityMass = 6 * (hi.armCenter.z - lo.armCenter.z) / (2 * step)
    + 2 * (hi.hub.z - lo.hub.z) / (2 * step);
  close(gravityMass, state.inertia.totalGravityEquivalentKg);
  close(solveSuspensionExample({ hubMassKg: 0, wheelBumpM: 0 }).inertia.totalEquivalentKg, 2);
});

test('invalid inputs and travel outside the small-angle teaching range fail without clamping', () => {
  for (const key of Object.keys(DEFAULT_SUSPENSION_INPUTS)) {
    for (const value of [NaN, Infinity, -Infinity, '0.5', null, true]) {
      assert.throws(() => solveSuspensionExample({ [key]: value }), RangeError, `${key}=${value}`);
    }
  }
  for (const input of [
    { attachmentFraction: 0.299 }, { attachmentFraction: 0.851 },
    { wheelBumpM: -0.001 }, { wheelBumpM: 0.061 },
    { wheelBumpM: SUSPENSION_EXAMPLE_GEOMETRY.armLengthM },
    { wheelSupportForceN: -1 }, { armMassKg: 0 }, { hubMassKg: -1 },
    { wheelSupportForceN: Number.MAX_VALUE }, { hubMassKg: Number.MAX_VALUE },
  ]) assert.throws(() => solveSuspensionExample(input), RangeError);
  assert.throws(() => horizontalSuspensionReference(Infinity, 2), RangeError);
  assert.throws(() => horizontalSuspensionReference(6, -1), RangeError);
});
