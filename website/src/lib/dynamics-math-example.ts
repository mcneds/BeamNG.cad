/** Explicitly hypothetical teaching inputs; no tire observations or vehicle fit. */
export const COMPACT_TIRE_INPUTS = Object.freeze({ mu: 0.9, kx: 12, ky: 10 });
export const TABLE_TIRE_INPUTS = Object.freeze({
  slip: [0, 0.03, 0.06, 0.09, 0.12],
  angleRad: [0, 3, 6, 9, 12].map(value => value * Math.PI / 180),
  longitudinal: [0, 0.32, 0.56, 0.68, 0.72],
  lateral: [0, 0.28, 0.5, 0.64, 0.7],
  factors: [[1, 0.9], [1.1, 1]],
});

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

function finite(...values: number[]) {
  if (!values.every(Number.isFinite)) throw new RangeError('Teaching inputs must be finite.');
}

/** Same force expression as dynamics.tire_force; tested against Python output. */
export function compactTire(slip: number, angleRad: number, normalN: number) {
  finite(slip, angleRad, normalN);
  if (normalN < 0) throw new RangeError('Normal load must be nonnegative.');
  const { mu, kx, ky } = COMPACT_TIRE_INPUTS;
  const sx = slip * kx / mu;
  const sy = -angleRad * ky / mu;
  const magnitude = Math.hypot(sx, sy);
  const fraction = Math.sin(Math.min(Math.PI / 2, 1.45 * Math.atan(magnitude / 1.45)));
  const scale = magnitude < 1e-9 ? 0 : normalN * mu * fraction / magnitude;
  return { fx: scale * sx, fy: scale * sy, budget: mu * normalN, fraction, sx, sy };
}

/** np.interp's endpoint clamp, with the strictly increasing public fixture axis. */
export function interpolate(axis: readonly number[], values: readonly number[], query: number) {
  if (query <= axis[0]) return values[0];
  for (let i = 1; i < axis.length; i++) {
    if (query <= axis[i]) {
      const weight = (query - axis[i - 1]) / (axis[i] - axis[i - 1]);
      return values[i - 1] + weight * (values[i] - values[i - 1]);
    }
  }
  return values[values.length - 1];
}

/** Same blending/scaling/attenuation order as dynamics.table_forces. */
export function tabulatedTire(slip: number, angleRad: number, normalN: number, speedMps: number) {
  finite(slip, angleRad, normalN, speedMps);
  if (normalN < 0 || speedMps < 0) throw new RangeError('Load and speed must be nonnegative.');
  const v = clamp((speedMps - 3) / 3, 0, 1);
  const n = clamp((normalN - 650) / 350, 0, 1);
  const weights = [(1 - v) * (1 - n), (1 - v) * n, v * (1 - n), v * n];
  const factors = TABLE_TIRE_INPUTS.factors.flat();
  const blend = weights.reduce((sum, weight, i) => sum + weight * factors[i], 0);
  const pureX = interpolate(TABLE_TIRE_INPUTS.slip, TABLE_TIRE_INPUTS.longitudinal, Math.abs(slip)) * blend;
  const pureY = interpolate(TABLE_TIRE_INPUTS.angleRad, TABLE_TIRE_INPUTS.lateral, Math.abs(angleRad)) * blend;
  const attenuationX = 1 / Math.sqrt(1 + (13 * angleRad) ** 2);
  const attenuationY = 1 / Math.sqrt(1 + (22 * slip) ** 2);
  return {
    fx: Math.sign(slip) * normalN * pureX * attenuationX,
    fy: -Math.sign(angleRad) * normalN * pureY * attenuationY,
    pureX, pureY, attenuationX, attenuationY, weights, speedWeight: v, loadWeight: n,
    speedClamped: speedMps < 3 || speedMps > 6, loadClamped: normalN < 650 || normalN > 1000,
  };
}

/** Uniform 6 kg arm plus a 2 kg point hub; all axes normal to the drawing. */
export function parallelAxisExample(axisM: number, translationM = 0) {
  finite(axisM, translationM);
  const armMass = 6, hubMass = 2, armCenter = 0.3 + translationM, hubCenter = 0.6 + translationM;
  const assemblyCenter = (armMass * armCenter + hubMass * hubCenter) / (armMass + hubMass);
  const armCentroidal = armMass * 0.6 ** 2 / 12;
  const armOffset = armMass * (armCenter - axisM) ** 2;
  const hubOffset = hubMass * (hubCenter - axisM) ** 2;
  const assemblyCentroidal = armCentroidal + armMass * (armCenter - assemblyCenter) ** 2
    + hubMass * (hubCenter - assemblyCenter) ** 2;
  return { armCenter, hubCenter, assemblyCenter, armCentroidal, armOffset, hubOffset,
    aboutAxis: armCentroidal + armOffset + hubOffset, assemblyCentroidal };
}
