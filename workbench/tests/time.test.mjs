import assert from 'node:assert/strict';
import test from 'node:test';
import {
  framesToReferenceTicks,
  framesToUs,
  frameDurationUs,
  maxRoundTripErrorUs,
  quantizeUsToFrame,
  rational,
  rationalToNumber,
  secondsToUs,
  usToFrames,
  verifyRoundTrip,
} from '../src/time.mjs';

const NTSC_30 = rational(30000, 1001);
const NTSC_24 = rational(24000, 1001);

test('rational reduces and keeps a positive denominator', () => {
  assert.deepEqual(rational(60000, 2002), { num: 30000, den: 1001 });
  assert.deepEqual(rational(50, 1), { num: 50, den: 1 });
  assert.throws(() => rational(1, 0), /positive/);
  assert.equal(rationalToNumber(NTSC_30), 30000 / 1001);
});

test('integer frame rates map exactly', () => {
  assert.equal(framesToUs(1, rational(30, 1)), 33333);
  assert.equal(framesToUs(30, rational(30, 1)), 1_000_000);
  assert.equal(framesToUs(1, rational(25, 1)), 40_000);
  assert.equal(framesToUs(0, rational(30, 1)), 0);
  assert.equal(usToFrames(1_000_000, rational(30, 1)), 30);
});

test('29.97 fps (30000/1001) stays drift-free across one hour', () => {
  const result = verifyRoundTrip(NTSC_30, 108_000);
  assert.equal(result.ok, true, JSON.stringify(result.firstFailure));
  assert.ok(maxRoundTripErrorUs(NTSC_30, 10_800) <= 1);
  assert.equal(framesToUs(30_000, NTSC_30), 1_001_000_000);
  assert.equal(framesToUs(1, NTSC_30), 33_367);
});

test('23.976 fps (24000/1001) stays drift-free across one hour', () => {
  const result = verifyRoundTrip(NTSC_24, 86_400);
  assert.equal(result.ok, true, JSON.stringify(result.firstFailure));
  assert.ok(maxRoundTripErrorUs(NTSC_24, 8_640) <= 1);
});

test('common frame rates round-trip without loss', () => {
  for (const rate of [rational(24, 1), rational(25, 1), rational(30, 1), rational(50, 1), rational(60, 1), rational(120, 1), NTSC_30, NTSC_24]) {
    const result = verifyRoundTrip(rate, 5_000);
    assert.equal(result.ok, true, `rate ${rate.num}/${rate.den} failed at ${JSON.stringify(result.firstFailure)}`);
  }
});

test('frame instants are strictly monotonic', () => {
  let previous = -1;
  for (let frame = 0; frame < 2_000; frame += 1) {
    const us = framesToUs(frame, NTSC_30);
    assert.ok(us > previous, `frame ${frame} did not advance`);
    previous = us;
  }
});

test('quantization snaps arbitrary instants onto the frame grid', () => {
  // 50 ms sits exactly between frame 1 and 2 at 30 fps; half away from zero -> 2.
  const snapped = quantizeUsToFrame(50_000, rational(30, 1));
  assert.equal(snapped, framesToUs(usToFrames(50_000, rational(30, 1)), rational(30, 1)));
  assert.equal(snapped, 66_667);
  assert.equal(usToFrames(50_000, rational(30, 1)), 2);
  assert.equal(quantizeUsToFrame(49_000, rational(30, 1)), 33_333);
});

test('reference tick interop matches OpenCut Classic MediaTime values', () => {
  // OpenCut Classic rust/crates/time/src/frame_rate.rs asserts these values.
  assert.equal(framesToReferenceTicks(1, NTSC_24), 5_005);
  assert.equal(framesToReferenceTicks(1, rational(24, 1)), 5_000);
  assert.equal(framesToReferenceTicks(1, rational(25, 1)), 4_800);
  assert.equal(framesToReferenceTicks(1, NTSC_30), 4_004);
});

test('frame duration helpers agree with frame instants', () => {
  assert.equal(frameDurationUs(rational(30, 1)), 33_333);
  assert.equal(framesToUs(3, rational(30, 1)) - framesToUs(2, rational(30, 1)), frameDurationUs(rational(30, 1)));
});

test('seconds conversion is microsecond exact', () => {
  assert.equal(secondsToUs(1), 1_000_000);
  assert.equal(secondsToUs(9.002667), 9_002_667);
});
