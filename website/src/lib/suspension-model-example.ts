/**
 * Illustrative rigid arm, not a CAD fixture or a time-domain dynamics solver.
 * Coordinates are metres, with x horizontal and z upward. The wheel bump is
 * prescribed. A uniform arm rotates about one fixed pivot; spring mass is omitted.
 *
 * The force example applies an ADDITIONAL upward hub load to an already
 * weight-balanced pose. Returned spring force is the additional compression
 * force needed at that same pose, not total spring force or a spring-rate law.
 * Baseline component weights therefore do not enter this incremental balance.
 * Gravity and kinetic equivalent masses are calculated separately below.
 *
 * The compression-positive convention matches suspension_loads.configure:
 * MR = -d(spring length)/d(upward hub travel). The kinetic reduction follows
 * suspension_inertia.rigid_kinetic_mass, specialized to a uniform hinged rod.
 */

export interface SuspensionExampleInputs {
  attachmentFraction: number;
  wheelBumpM: number;
  /** Additional upward load, with baseline component weights already balanced. */
  wheelSupportForceN: number;
  armMassKg: number;
  hubMassKg: number;
}

export interface SuspensionPoint {
  x: number;
  z: number;
}

export const SUSPENSION_EXAMPLE_GEOMETRY = Object.freeze({
  armLengthM: 0.6,
  springTopHeightM: 0.45,
});

export const SUSPENSION_EXAMPLE_LIMITS = Object.freeze({
  attachmentFraction: Object.freeze({ min: 0.3, max: 0.85 }),
  // Keep the illustration near horizontal and away from the vertical-arm
  // coordinate singularity. This is a teaching range, not a hardware limit.
  wheelBumpM: Object.freeze({ min: 0, max: 0.1 * SUSPENSION_EXAMPLE_GEOMETRY.armLengthM }),
});

export const DEFAULT_SUSPENSION_INPUTS: Readonly<SuspensionExampleInputs> = Object.freeze({
  attachmentFraction: 0.6,
  wheelBumpM: 0.04,
  wheelSupportForceN: 100,
  armMassKg: 6,
  hubMassKg: 2,
});

export const SUSPENSION_FORCE_SCOPE =
  'Additional forces at a prescribed, weight-balanced pose; not total spring force, a spring law or a dynamics solve.';

function finiteNonnegative(name: string, value: number) {
  if (!Number.isFinite(value) || value < 0) {
    throw new RangeError(`${name} must be a finite nonnegative number.`);
  }
}

/** Gravity and kinetic energy referred to vertical hub motion at a horizontal arm. */
export function horizontalSuspensionReference(armMassKg = 6, hubMassKg = 2) {
  finiteNonnegative('armMassKg', armMassKg);
  finiteNonnegative('hubMassKg', hubMassKg);
  if (armMassKg === 0 || !Number.isFinite(armMassKg + hubMassKg)) {
    throw new RangeError('The uniform arm needs positive mass and finite total mass.');
  }
  return {
    armGravityKg: armMassKg / 2,
    hubGravityKg: hubMassKg,
    totalGravityKg: armMassKg / 2 + hubMassKg,
    armKineticKg: armMassKg / 3,
    hubKineticKg: hubMassKg,
    totalKineticKg: armMassKg / 3 + hubMassKg,
    allMassAtHubKineticKg: armMassKg + hubMassKg,
  };
}

/** Solve one prescribed pose and its local virtual-work/kinetic-energy quantities. */
export function solveSuspensionExample(overrides: Partial<SuspensionExampleInputs> = {}) {
  const input = { ...DEFAULT_SUSPENSION_INPUTS, ...overrides };
  const horizontalReference = horizontalSuspensionReference(input.armMassKg, input.hubMassKg);
  finiteNonnegative('wheelSupportForceN', input.wheelSupportForceN);
  for (const key of ['attachmentFraction', 'wheelBumpM'] as const) {
    const value = input[key];
    const { min, max } = SUSPENSION_EXAMPLE_LIMITS[key];
    if (!Number.isFinite(value) || value < min || value > max) {
      throw new RangeError(`${key} must be between ${min} and ${max}.`);
    }
  }

  const { armLengthM, springTopHeightM } = SUSPENSION_EXAMPLE_GEOMETRY;
  const attachmentDistanceM = input.attachmentFraction * armLengthM;
  const sine = input.wheelBumpM / armLengthM;
  const cosine = Math.sqrt(1 - sine * sine);
  const pivot: SuspensionPoint = { x: 0, z: 0 };
  // Moving the attachment selects another illustrative design. Within one
  // bump sweep this top anchor stays fixed, directly above the reference mount.
  const topAnchor: SuspensionPoint = { x: attachmentDistanceM, z: springTopHeightM };
  const reference = {
    hub: { x: armLengthM, z: 0 },
    springAttachment: { x: attachmentDistanceM, z: 0 },
    armCenter: { x: armLengthM / 2, z: 0 },
  };
  const current = {
    hub: { x: armLengthM * cosine, z: input.wheelBumpM },
    springAttachment: { x: attachmentDistanceM * cosine, z: input.attachmentFraction * input.wheelBumpM },
    armCenter: { x: armLengthM * cosine / 2, z: input.wheelBumpM / 2 },
  };

  const springVector = {
    x: current.springAttachment.x - topAnchor.x,
    z: current.springAttachment.z - topAnchor.z,
  };
  const lengthM = Math.hypot(springVector.x, springVector.z);
  const attachmentDerivative = { x: -input.attachmentFraction * sine / cosine, z: input.attachmentFraction };
  const motionRatio = -(springVector.x * attachmentDerivative.x + springVector.z * attachmentDerivative.z) / lengthM;
  if (!(motionRatio > 0) || !Number.isFinite(motionRatio)) {
    throw new RangeError('The prescribed pose must compress the spring with positive leverage.');
  }
  const springCompressionForceN = input.wheelSupportForceN / motionRatio;
  // Compression pushes the arm away from the top anchor: downward, not upward.
  const springForceOnArm = {
    x: springCompressionForceN * springVector.x / lengthM,
    z: springCompressionForceN * springVector.z / lengthM,
  };

  // q = L sin(theta), so theta_dot = q_dot / (L cos(theta)).
  // T_arm = 1/2 (m L^2 / 3) theta_dot^2; the hub is a point mass.
  const travelScale = 1 / (cosine * cosine);
  const armEquivalentKg = horizontalReference.armKineticKg * travelScale;
  const hubEquivalentKg = horizontalReference.hubKineticKg * travelScale;
  const allMassAtHubEquivalentKg = horizontalReference.allMassAtHubKineticKg * travelScale;
  if (![springCompressionForceN, armEquivalentKg + hubEquivalentKg, allMassAtHubEquivalentKg].every(Number.isFinite)) {
    throw new RangeError('The example forces and equivalent masses must remain finite.');
  }

  return {
    input,
    geometry: {
      armLengthM, attachmentDistanceM, springTopHeightM,
      pivot, topAnchor, reference, current,
      armAngleRad: Math.asin(sine),
    },
    spring: {
      referenceLengthM: springTopHeightM,
      lengthM,
      compressionM: springTopHeightM - lengthM,
      motionRatio,
    },
    balance: {
      scope: SUSPENSION_FORCE_SCOPE,
      baselineWeightsBalanced: true,
      wheelSupportForceN: input.wheelSupportForceN,
      springCompressionForceN,
      wheelForceOnArm: { x: 0, z: input.wheelSupportForceN },
      springForceOnArm,
    },
    inertia: {
      armAboutPivotKgM2: input.armMassKg * armLengthM * armLengthM / 3,
      armEquivalentKg, hubEquivalentKg,
      totalEquivalentKg: armEquivalentKg + hubEquivalentKg,
      horizontalEquivalentKg: horizontalReference.totalKineticKg,
      allMassAtHubEquivalentKg,
      // The COM remains at half the hub height at every admitted pose.
      armGravityEquivalentKg: horizontalReference.armGravityKg,
      hubGravityEquivalentKg: horizontalReference.hubGravityKg,
      totalGravityEquivalentKg: horizontalReference.totalGravityKg,
      horizontalReference,
    },
  };
}

export type SuspensionExample = ReturnType<typeof solveSuspensionExample>;
