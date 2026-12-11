import assert from 'node:assert/strict';
import test from 'node:test';
import {
  FINGERPRINT_VERSION,
  buildReplayResult,
  requestFingerprint,
  resolveIdempotency,
} from '../src/idempotency.mjs';
import { commandFor, ledgerEntryFor, resultFor } from './helpers/r1-fixtures.mjs';

test('replay preserves every EditResult/v1 field in an outer envelope', () => {
  const command = commandFor('p1');
  const result = resultFor(command);
  const entry = ledgerEntryFor(command, result);
  const replay = buildReplayResult(entry, command, { durationMs: 7 });

  assert.equal(replay.schemaVersion, 'coframe.edit-result-replay/v1');
  assert.deepEqual(replay.result, result);
  assert.equal(replay.replay.marker, 'idempotent_replay');
  assert.equal(replay.replay.idempotentReplay, true);
  assert.equal(replay.replay.replayOf.fingerprintVersion, FINGERPRINT_VERSION);
  assert.equal(replay.replay.replayOf.txnId, result.txnId);
  assert.equal(replay.replay.durationMs, 7);
  assert.ok(Date.parse(replay.replay.replayedAt));
  assert.equal(Object.hasOwn(replay, 'status'), false, 'the envelope must not masquerade as an applied result');
});

test('a damaged stored result fails closed instead of re-executing', () => {
  const command = commandFor('p1');
  const result = resultFor(command);
  delete result.inverse;
  const entry = ledgerEntryFor(command, result);
  const decision = resolveIdempotency({
    entries: [entry],
    command,
    fingerprint: requestFingerprint(command),
  });
  assert.equal(decision.kind, 'conflict');
  assert.equal(decision.reason, 'result-unavailable');
  assert.match(decision.detail, /inverse/);
  assert.throws(() => buildReplayResult(entry, command), /cannot be replayed/);
});

test('stored result command identity must match the replayed command', () => {
  const command = commandFor('p1');
  const result = resultFor(command, { commandId: 'another-command' });
  const entry = ledgerEntryFor(command, result);
  const decision = resolveIdempotency({
    entries: [entry],
    command,
    fingerprint: requestFingerprint(command),
  });
  assert.equal(decision.kind, 'conflict');
  assert.equal(decision.reason, 'result-unavailable');
  assert.match(decision.detail, /command-mismatch/);
});
