import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { COMMAND_SCHEMA_VERSION, RESULT_SCHEMA_VERSION, validateCommand } from '../src/command-schema.mjs';
import {
  FINGERPRINT_EXCLUDED_FIELDS,
  FINGERPRINT_FIELDS,
  FINGERPRINT_VERSION,
  appendLedgerEntry,
  buildLedgerEntry,
  buildReplayResult,
  readLedger,
  requestFingerprint,
  resolveIdempotency,
} from '../src/idempotency.mjs';
import { APPLIED_HISTORY_LIMIT, recordApplied } from '../src/state-store.mjs';
import { createWorkspace, makeCommand } from './helpers/workspace.mjs';

function validated(overrides = {}) {
  const result = validateCommand({
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: 'cmd-1',
    projectId: 'p1',
    expectedRevision: 3,
    operationType: 'setVolume',
    params: { itemId: 'c1', volumeDb: -6 },
    source: { kind: 'ai', actor: 'planner' },
    idempotencyKey: 'idem-1',
    ...overrides,
  });
  assert.equal(result.ok, true, result.message);
  return result.command;
}

function storedResult(overrides = {}) {
  return {
    schemaVersion: RESULT_SCHEMA_VERSION,
    commandId: 'cmd-1',
    projectId: 'p1',
    operationType: 'setVolume',
    status: 'applied',
    code: 'OK',
    message: 'setVolume applied',
    revisionBefore: 3,
    revisionAfter: 4,
    idempotentReplay: false,
    affected: { clipIds: ['c1'], linkedClipIds: ['c1'] },
    verification: { passed: true, checks: [{ name: 'setVolume:volumeDb', passed: true }] },
    inverse: { operationType: 'setVolume', params: { itemId: 'c1', volumeDb: 0 } },
    durationMs: 12,
    executedAt: '2026-12-10T00:00:00.000Z',
    txnId: 'txn-1',
    ...overrides,
  };
}

test('the fingerprint covers project, operation and normalized params only', () => {
  const command = validated();
  const input = { schemaVersion: command.schemaVersion, projectId: command.projectId, operationType: command.operationType, params: command.params };
  assert.deepEqual(Object.keys(input).sort(), [...FINGERPRINT_FIELDS].sort());
  for (const field of FINGERPRINT_EXCLUDED_FIELDS) {
    assert.equal(Object.hasOwn(input, field), false, `${field} must not participate in the fingerprint`);
  }
  assert.match(requestFingerprint(command), /^sha256:[0-9a-f]{64}$/);
});

test('same id and key with different params produce different fingerprints', () => {
  const a = validated({ params: { itemId: 'c1', volumeDb: -6 } });
  const b = validated({ params: { itemId: 'c1', volumeDb: -12 } });
  assert.notEqual(requestFingerprint(a), requestFingerprint(b));
});

test('field order in the JSON envelope does not change the fingerprint', () => {
  const a = validated();
  const reordered = {
    idempotencyKey: a.idempotencyKey,
    params: { volumeDb: -6, itemId: 'c1' },
    operationType: a.operationType,
    projectId: a.projectId,
    expectedRevision: a.expectedRevision,
    source: a.source,
    commandId: a.commandId,
    schemaVersion: a.schemaVersion,
  };
  const b = validateCommand(reordered);
  assert.equal(b.ok, true, b.message);
  assert.equal(requestFingerprint(a), requestFingerprint(b.command));
});

test('expectedRevision, source and issuedAt do not change the fingerprint', () => {
  const base = validated();
  const retry = validated({ expectedRevision: 99, source: { kind: 'human', actor: 'someone-else' }, issuedAt: '2026-12-10T01:00:00.000Z' });
  assert.equal(requestFingerprint(base), requestFingerprint(retry));
});

test('a retry with the same content replays the complete stored result', () => {
  const command = validated();
  const fingerprint = requestFingerprint(command);
  const result = storedResult();
  const entry = buildLedgerEntry({ command, fingerprint, result, txnId: 'txn-1' });
  const decision = resolveIdempotency({ entries: [entry], command, fingerprint });
  assert.equal(decision.kind, 'replay');

  const replay = buildReplayResult(decision.entry, command, { durationMs: 1 });
  assert.equal(replay.schemaVersion, 'coframe.edit-result-replay/v1');
  assert.deepEqual(replay.result, result);
  assert.equal(replay.replay.marker, 'idempotent_replay');
  assert.equal(replay.replay.idempotentReplay, true);
  assert.equal(replay.result.schemaVersion, RESULT_SCHEMA_VERSION);
  assert.equal(replay.result.code, 'OK');
  assert.equal(replay.result.revisionBefore, 3);
  assert.equal(replay.result.revisionAfter, 4);
  assert.deepEqual(replay.result.affected, result.affected);
  assert.deepEqual(replay.result.verification, result.verification);
  assert.deepEqual(replay.result.inverse, result.inverse);
  assert.equal(replay.result.executedAt, result.executedAt);
  assert.equal(replay.replay.replayOf.commandId, command.commandId);
  assert.equal(replay.replay.replayOf.fingerprint, fingerprint);
  assert.equal(replay.replay.replayOf.fingerprintVersion, FINGERPRINT_VERSION);
  assert.ok(replay.replay.replayedAt);
});

test('same id and key but different params is a conflict, never a replay', () => {
  const original = validated();
  const fingerprint = requestFingerprint(original);
  const entry = buildLedgerEntry({ command: original, fingerprint, result: storedResult(), txnId: 'txn-1' });
  const tampered = validated({ params: { itemId: 'c1', volumeDb: -12 } });
  const decision = resolveIdempotency({
    entries: [entry],
    command: tampered,
    fingerprint: requestFingerprint(tampered),
  });
  assert.equal(decision.kind, 'conflict');
  assert.equal(decision.reason, 'command-id-content-mismatch');
});

test('id and key hitting different history records is a conflict', () => {
  const first = validated({ commandId: 'cmd-1', idempotencyKey: 'idem-1', params: { itemId: 'c1', volumeDb: -6 } });
  const second = validated({ commandId: 'cmd-2', idempotencyKey: 'idem-2', params: { itemId: 'c2', volumeDb: -3 } });
  const entries = [
    buildLedgerEntry({ command: first, fingerprint: requestFingerprint(first), result: storedResult({ commandId: 'cmd-1' }) }),
    buildLedgerEntry({ command: second, fingerprint: requestFingerprint(second), result: storedResult({ commandId: 'cmd-2' }) }),
  ];
  const mixed = validated({ commandId: 'cmd-1', idempotencyKey: 'idem-2', params: { itemId: 'c1', volumeDb: -6 } });
  const decision = resolveIdempotency({ entries, command: mixed, fingerprint: requestFingerprint(mixed) });
  assert.equal(decision.kind, 'conflict');
  assert.equal(decision.reason, 'id-and-key-hit-different-records');
});

test('legacy entries without a fingerprint and entries without a result fail closed', () => {
  const command = validated();
  const legacy = { commandId: command.commandId, idempotencyKey: command.idempotencyKey, result: storedResult() };
  const legacyDecision = resolveIdempotency({ entries: [legacy], command, fingerprint: requestFingerprint(command) });
  assert.equal(legacyDecision.kind, 'conflict');
  assert.equal(legacyDecision.reason, 'legacy-record-unverifiable');

  const noResult = buildLedgerEntry({ command, fingerprint: requestFingerprint(command), result: null });
  const noResultDecision = resolveIdempotency({
    entries: [noResult],
    command,
    fingerprint: requestFingerprint(command),
  });
  assert.equal(noResultDecision.kind, 'conflict');
  assert.equal(noResultDecision.reason, 'result-unavailable');
});

test('the ledger is durable and unbounded, so eviction cannot hide history', () => {
  const { root, projectId } = createWorkspace();
  const entries = [];
  for (let index = 0; index < APPLIED_HISTORY_LIMIT + 25; index += 1) {
    const command = validated({ commandId: `cmd-${index}`, idempotencyKey: `idem-${index}`, params: { itemId: 'c1', volumeDb: -index / 10 } });
    entries.push(
      buildLedgerEntry({
        command,
        fingerprint: requestFingerprint(command),
        result: storedResult({ commandId: command.commandId }),
        txnId: `txn-${index}`,
      }),
    );
  }
  for (const entry of entries) appendLedgerEntry(root, projectId, entry);

  const read = readLedger(root, projectId);
  assert.equal(read.entries.length, entries.length, 'the ledger keeps every applied command');
  assert.equal(read.corruptLines.length, 0);

  // The in-file index would have evicted the oldest entries by now.
  let state = { appliedCommands: [] };
  for (const entry of entries) {
    state = recordApplied(state, { commandId: entry.commandId, idempotencyKey: entry.idempotencyKey, operationType: entry.operationType, params: { itemId: 'c1', volumeDb: 0 } }, entry.result, {
      fingerprint: entry.fingerprint,
      txnId: entry.txnId,
    });
  }
  assert.equal(state.appliedCommands.length, APPLIED_HISTORY_LIMIT);
  assert.equal(state.appliedHistoryTruncated, true);
  assert.equal(state.appliedHistoryEvictedCount, 25);

  // The evicted command is still recognised through the ledger.
  const evicted = entries[0];
  const command = validated({ commandId: evicted.commandId, idempotencyKey: evicted.idempotencyKey, params: { itemId: 'c1', volumeDb: 0 } });
  const decision = resolveIdempotency({ entries: read.entries, command, fingerprint: evicted.fingerprint });
  assert.equal(decision.kind, 'replay', 'an evicted command must never be silently re-executed');
});

test('a corrupt ledger line is reported, a torn tail is tolerated', () => {
  const { root, projectId } = createWorkspace();
  const file = path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const command = validated();
  const valid = buildLedgerEntry({
    command,
    fingerprint: requestFingerprint(command),
    result: storedResult(),
    txnId: 'txn-1',
  });
  fs.writeFileSync(file, `${JSON.stringify(valid)}\nnot-json\n`);
  const corrupt = readLedger(root, projectId);
  assert.equal(corrupt.entries.length, 1);
  assert.equal(corrupt.corruptLines.length, 1);
  assert.equal(corrupt.corruptLines[0].tornTail, false);

  fs.writeFileSync(file, `${JSON.stringify(valid)}\n{"commandId":"b"`);
  const torn = readLedger(root, projectId);
  assert.equal(torn.corruptLines.length, 1);
  assert.equal(torn.corruptLines[0].tornTail, true);
});

test('fingerprints are stable across processes (pure function of content)', () => {
  const command = validated();
  const expected = requestFingerprint(command);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-fp-'));
  const file = path.join(dir, 'cmd.json');
  fs.writeFileSync(file, JSON.stringify(command));
  const reparsed = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.equal(requestFingerprint(reparsed), expected);
});

test('makeCommand helper produces valid envelopes', () => {
  const command = makeCommand({ projectId: 'p1', operationType: 'addClip', params: { mediaId: 'm-video', startFrame: 0 }, expectedRevision: 0 });
  const result = validateCommand(command);
  assert.equal(result.ok, true, result.message);
});
