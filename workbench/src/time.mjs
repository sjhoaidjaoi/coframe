/**
 * CoFrame canonical time arithmetic.
 *
 * Canonical unit: signed 64-bit integer microseconds (1e6 per second), see
 * DEVELOPMENT_RULES §4. Frame rates are kept as exact rationals so that
 * non-integer rates (23.976 = 24000/1001, 29.97 = 30000/1001) never accumulate
 * floating-point drift.
 *
 * All conversions are exact integer arithmetic followed by a single documented
 * rounding step (half away from zero). Nothing in this module uses floats for
 * time, and nothing here depends on FreeCut.
 */

export const TIME_BASE = 1_000_000;
/** Reference tick rate used by tick-based editors (OpenCut Classic MediaTime). */
export const REFERENCE_TICKS_PER_SECOND = 120_000;

export const MAX_SAFE_MICROSECONDS = Number.MAX_SAFE_INTEGER;

function gcd(a, b) {
  let x = a;
  let y = b;
  while (y !== 0) {
    const t = x % y;
    x = y;
    y = t;
  }
  return x;
}

/** Build a reduced positive-denominator rational. */
export function rational(num, den) {
  if (!Number.isInteger(num) || !Number.isInteger(den)) {
    throw new TypeError(`rational(${num}, ${den}): numerator and denominator must be integers`);
  }
  if (den <= 0) {
    throw new RangeError(`rational(${num}, ${den}): denominator must be positive`);
  }
  const sign = num < 0 ? -1 : 1;
  const g = gcd(Math.abs(num), den) || 1;
  return { num: (sign * Math.abs(num)) / g, den: den / g };
}

export function isRational(value) {
  return (
    Boolean(value) &&
    typeof value === 'object' &&
    Number.isInteger(value.num) &&
    Number.isInteger(value.den) &&
    value.den > 0
  );
}

export function rationalToNumber(rate) {
  return rate.num / rate.den;
}

export function rateEquals(a, b) {
  return a.num * b.den === b.num * a.den;
}

function divideRoundHalfAway(numerator, denominator) {
  if (denominator <= 0) throw new RangeError('denominator must be positive');
  if (numerator < 0) return -divideRoundHalfAway(-numerator, denominator);
  return Math.floor((numerator * 2 + denominator) / (2 * denominator));
}

/** Exact microseconds for a whole frame count at a rational frame rate. */
export function framesToUs(frames, rate) {
  if (!Number.isInteger(frames)) throw new TypeError(`framesToUs: frames must be an integer (${frames})`);
  if (!isRational(rate)) throw new TypeError('framesToUs: rate must be a rational');
  const numerator = frames * TIME_BASE * rate.den;
  const value = divideRoundHalfAway(numerator, rate.num);
  if (!Number.isSafeInteger(value)) throw new RangeError('framesToUs: result exceeds safe integer range');
  return value;
}

/** Frame index containing a microsecond instant (nearest frame boundary). */
export function usToFrames(us, rate) {
  if (!Number.isInteger(us)) throw new TypeError(`usToFrames: us must be an integer (${us})`);
  if (!isRational(rate)) throw new TypeError('usToFrames: rate must be a rational');
  const numerator = us * rate.num;
  const denominator = TIME_BASE * rate.den;
  const value = divideRoundHalfAway(numerator, denominator);
  if (!Number.isSafeInteger(value)) throw new RangeError('usToFrames: result exceeds safe integer range');
  return value;
}

/** Snap an arbitrary instant to the nearest frame boundary of the given rate. */
export function quantizeUsToFrame(us, rate) {
  return framesToUs(usToFrames(us, rate), rate);
}

/** Exact duration of one frame in microseconds as a rational (may be fractional). */
export function frameDurationUsRational(rate) {
  return rational(TIME_BASE * rate.den, rate.num);
}

/** Whole-frame durations rounded once; use frameDurationUsRational for exact math. */
export function frameDurationUs(rate) {
  return divideRoundHalfAway(TIME_BASE * rate.den, rate.num);
}

export function secondsToUs(seconds) {
  if (!Number.isFinite(seconds)) throw new TypeError(`secondsToUs: seconds must be finite (${seconds})`);
  return Math.round(seconds * TIME_BASE);
}

export function usToSeconds(us) {
  return us / TIME_BASE;
}

/** Interop helper: tick units used by OpenCut Classic's MediaTime (120000/s). */
export function framesToReferenceTicks(frames, rate) {
  if (!Number.isInteger(frames)) throw new TypeError('framesToReferenceTicks: frames must be an integer');
  const numerator = frames * REFERENCE_TICKS_PER_SECOND * rate.den;
  return divideRoundHalfAway(numerator, rate.num);
}

/** Absolute difference between a frame-derived instant and a raw microsecond value. */
export function usErrorFromExactFrame(frames, rate, observedUs) {
  const exactNumerator = frames * TIME_BASE * rate.den;
  const diffNumerator = observedUs * rate.num - exactNumerator;
  return Math.abs(diffNumerator) / rate.num;
}

/**
 * Residual drift analysis for a rate: how far a frame-derived instant can sit
 * from the exact rational instant. Rounding to whole microseconds bounds it at
 * 0.5 us; this reports the observed maximum over `frames` frames for evidence.
 */
export function maxRoundTripErrorUs(rate, frames) {
  let maxError = 0;
  for (let frame = 0; frame <= frames; frame += 1) {
    const us = framesToUs(frame, rate);
    const exactNumerator = frame * TIME_BASE * rate.den;
    const error = Math.abs(us * rate.num - exactNumerator) / rate.num;
    if (error > maxError) maxError = error;
  }
  return maxError;
}

/** Verify frame -> us -> frame is lossless for a contiguous frame range. */
export function verifyRoundTrip(rate, frames) {
  let firstFailure = null;
  for (let frame = 0; frame <= frames; frame += 1) {
    const us = framesToUs(frame, rate);
    const back = usToFrames(us, rate);
    if (back !== frame) {
      firstFailure = { frame, us, back };
      break;
    }
  }
  return { ok: firstFailure === null, framesChecked: frames + 1, firstFailure };
}
