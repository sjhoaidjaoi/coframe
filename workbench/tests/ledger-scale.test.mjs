import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import {
  FINGERPRINT_VERSION,
  LEDGER_SCHEMA_VERSION,
  buildLedgerIndex,
  readLedgerDetailed,
  requestFingerprint,
  resolveIdempotency,
} from '../src/idempotency.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { commandFor, resultFor } from './helpers/r1-fixtures.mjs';

function makeEntry(index, projectId) {
  const command = commandFor(projectId, {
    commandId: `scale-${index}`,
    idempotencyKey: `scale-key-${index}`,
    params: { itemId: `clip-${index}`, volumeDb: -(index % 60) },
  });
  const result = resultFor(command, {
    affected: { clipIds: [`clip-${index}`], linkedClipIds: [`clip-${index}`] },
    txnId: `txn-scale-${index}`,
  });
  return {
    schemaVersion: LEDGER_SCHEMA_VERSION,
    fingerprintVersion: FINGERPRINT_VERSION,
    fingerprint: requestFingerprint(command),
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    projectId,
    operationType: command.operationType,
    revisionBefore: index,
    revisionAfter: index + 1,
    appliedAt: result.executedAt,
    txnId: result.txnId,
    result,
    command,
  };
}

test('100k append-only records retain correct duplicate and new lookups', { timeout: 180_000 }, (t) => {
  const { root, projectId } = createWorkspace();
  const file = path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const total = 100_000;
  const lastCommands = [];
  let chunk = [];
  for (let index = 0; index < total; index += 1) {
    const entry = makeEntry(index, projectId);
    const { command, ...serialized } = entry;
    chunk.push(`${JSON.stringify(serialized)}\n`);
    if (index >= total - 10) lastCommands.push(command);
    if (chunk.length === 1000) {
      fs.appendFileSync(file, chunk.join(''));
      chunk = [];
    }
  }
  if (chunk.length > 0) fs.appendFileSync(file, chunk.join(''));
  assert.equal(fs.statSync(file).size > 0, true);

  const beforeMemory = process.memoryUsage().heapUsed;
  const started = process.hrtime.bigint();
  const parsed = readLedgerDetailed(root, projectId);
  const readMs = Number(process.hrtime.bigint() - started) / 1e6;
  const indexStarted = process.hrtime.bigint();
  const index = buildLedgerIndex(parsed.entries);
  const indexMs = Number(process.hrtime.bigint() - indexStarted) / 1e6;
  assert.equal(parsed.entries.length, total);
  assert.equal(index.count, total);
  assert.equal(index.duplicateCommandIds.length, 0);
  assert.equal(index.duplicateIdempotencyKeys.length, 0);
  assert.equal(fs.readFileSync(file, 'utf8').trim().split('\n').length, total);

  const lookupStarted = process.hrtime.bigint();
  for (const command of lastCommands) {
    const decision = resolveIdempotency({
      index,
      command,
      fingerprint: requestFingerprint(command),
    });
    assert.equal(decision.kind, 'replay');
  }
  const lookupMs = Number(process.hrtime.bigint() - lookupStarted) / 1e6;
  const fresh = commandFor(projectId, {
    commandId: 'fresh-100k',
    idempotencyKey: 'fresh-key-100k',
    params: { itemId: 'new-clip', volumeDb: -1 },
  });
  assert.equal(
    resolveIdempotency({ index, command: fresh, fingerprint: requestFingerprint(fresh) }).kind,
    'new',
  );

  t.diagnostic(JSON.stringify({
    records: total,
    bytes: fs.statSync(file).size,
    readMs,
    indexMs,
    lookupMs,
    heapDeltaBytes: process.memoryUsage().heapUsed - beforeMemory,
  }));
});

test('duplicate command identities and damaged indexes never become new', () => {
  const { projectId } = createWorkspace();
  const first = makeEntry(1, projectId);
  const duplicate = { ...first, result: { ...first.result, message: 'different' } };
  const index = buildLedgerIndex([first, duplicate].map(({ command, ...entry }) => entry));
  const decision = resolveIdempotency({
    index,
    command: first.command,
    fingerprint: requestFingerprint(first.command),
  });
  assert.equal(decision.kind, 'conflict');
  assert.equal(decision.reason, 'ambiguous-history');
});
