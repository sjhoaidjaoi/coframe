/**
 * R00.2-R1 second independent review, defect C02.
 *
 * `appendGuarded` decided whether to prefix a newline by reading the WHOLE
 * append-only file through `readRegularFile`, whose default safety limit is
 * 64 MiB. Any ledger larger than that could therefore never be appended to:
 * a legitimate `apply` failed with FILE_TOO_LARGE even though it only needed the
 * final byte.
 *
 * These tests use a real ledger larger than 64 MiB. Nothing is mocked: the file
 * is written to disk, appended through the journal protocol, re-read and every
 * line is parsed.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { applyTransaction } from '../src/journal.mjs';
import { JOURNAL_SCHEMA_VERSION } from '../src/journal.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { commandFor, ledgerEntryFor, resultFor } from './helpers/r1-fixtures.mjs';

const MIB = 1024 * 1024;
const TARGET_BYTES = 64 * MIB + 4 * MIB; // comfortably above the 64 MiB read limit
const RECORD_COUNT = 72;
const PADDING = Math.ceil(TARGET_BYTES / RECORD_COUNT);

function ledgerFile(root, projectId) {
  return path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl');
}

function bulkEntry(projectId, index) {
  const command = commandFor(projectId, {
    commandId: `bulk-${index}`,
    idempotencyKey: `bulk-key-${index}`,
    params: { itemId: `clip-${index}`, volumeDb: -(index % 60) },
  });
  const result = resultFor(command, {
    revisionBefore: index,
    revisionAfter: index + 1,
    txnId: `txn-bulk-${index}`,
    message: `${'x'.repeat(PADDING)}`,
  });
  return ledgerEntryFor(command, result, `txn-bulk-${index}`);
}

function transactionWithLedgerEntry(project, projectId, entry, txnId) {
  const hash = authoritativeEditStateHash(project);
  return {
    schemaVersion: JOURNAL_SCHEMA_VERSION,
    txnId,
    projectId,
    commandId: entry.commandId,
    createdAt: '2026-12-10T00:00:00.000Z',
    state: 'prepared',
    hashVersion: EDIT_STATE_HASH_VERSION,
    projectHashBefore: hash,
    projectHashAfter: hash,
    revisionBefore: entry.revisionBefore,
    revisionAfter: entry.revisionAfter,
    steps: [
      // The real commit path always carries a project step; the ledger step is
      // the only step applied here (`only: ['ledger']`).
      { kind: 'project', document: project, projectHashBefore: hash, projectHashAfter: hash },
      { kind: 'ledger', entry },
    ],
  };
}

test('a ledger larger than 64 MiB can still be appended to without reading the whole file', { timeout: 600_000 }, (t) => {
  const { root, projectId, project } = createWorkspace();
  const file = ledgerFile(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });

  const entries = [];
  const chunks = [];
  for (let index = 0; index < RECORD_COUNT; index += 1) {
    const entry = bulkEntry(projectId, index);
    entries.push(entry);
    chunks.push(`${JSON.stringify(entry)}\n`);
  }
  fs.writeFileSync(file, chunks.join(''));
  const originalBytes = fs.readFileSync(file);
  assert.ok(originalBytes.length > 64 * MIB, `fixture must exceed 64 MiB, got ${originalBytes.length}`);
  assert.equal(originalBytes.at(-1), 0x0a, 'fixture must end with a newline');

  const appended = commandFor(projectId, {
    commandId: 'beyond-64mib',
    idempotencyKey: 'beyond-64mib-key',
    params: { itemId: 'clip-new', volumeDb: -3 },
  });
  const appendedResult = resultFor(appended, {
    revisionBefore: RECORD_COUNT,
    revisionAfter: RECORD_COUNT + 1,
    txnId: 'txn-beyond-64mib',
  });
  const appendedEntry = ledgerEntryFor(appended, appendedResult, 'txn-beyond-64mib');
  const txn = transactionWithLedgerEntry(project, projectId, appendedEntry, 'txn-beyond-64mib');

  const started = process.hrtime.bigint();
  const applied = applyTransaction(root, projectId, txn, { only: ['ledger'] });
  const appendMs = Number(process.hrtime.bigint() - started) / 1e6;
  assert.deepEqual(applied, ['ledger(+1)']);

  const after = fs.readFileSync(file);
  assert.ok(after.length > originalBytes.length, 'the file must grow');
  const prefix = after.subarray(0, originalBytes.length);
  assert.ok(prefix.equals(originalBytes), 'not one byte of existing history may change');

  const text = after.toString('utf8');
  const lines = text.split('\n').filter((line) => line.trim().length > 0);
  assert.equal(lines.length, RECORD_COUNT + 1, 'exactly one record was appended and none were lost');
  for (const line of lines) {
    const parsed = JSON.parse(line);
    assert.equal(typeof parsed.commandId, 'string');
    assert.equal(typeof parsed.idempotencyKey, 'string');
  }
  const lastLine = JSON.parse(lines.at(-1));
  assert.equal(lastLine.commandId, 'beyond-64mib');
  assert.deepEqual(lastLine.result, appendedResult);

  // Re-applying the same transaction is a no-op and never duplicates history.
  assert.deepEqual(applyTransaction(root, projectId, txn, { only: ['ledger'] }), ['ledger(+0)']);
  assert.equal(fs.readFileSync(file).length, after.length);

  t.diagnostic(
    JSON.stringify({
      bytesBefore: originalBytes.length,
      bytesAfter: after.length,
      records: lines.length,
      appendMs,
    }),
  );
});

test('duplicate identity conflicts are still detected in a ledger beyond 64 MiB', { timeout: 600_000 }, () => {
  const { root, projectId, project } = createWorkspace();
  const file = ledgerFile(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });

  const entries = [];
  for (let index = 0; index < RECORD_COUNT; index += 1) entries.push(bulkEntry(projectId, index));
  fs.writeFileSync(file, entries.map((entry) => `${JSON.stringify(entry)}\n`).join(''));
  assert.ok(fs.statSync(file).size > 64 * MIB);

  // Same command identity as the first record, different content.
  const clashing = {
    ...entries[0],
    result: { ...entries[0].result, message: 'conflicting payload' },
  };
  const txn = transactionWithLedgerEntry(project, projectId, clashing, 'txn-clash');
  assert.throws(
    () => applyTransaction(root, projectId, txn, { only: ['ledger'] }),
    (error) => error.code === 'JOURNAL_APPEND_CONFLICT',
  );
  assert.equal(
    fs.readFileSync(file).toString('utf8').split('\n').filter((line) => line.trim().length > 0).length,
    RECORD_COUNT,
    'no record may be appended on conflict',
  );
});

test('a ledger beyond 64 MiB without a trailing newline is still appended correctly', { timeout: 600_000 }, () => {
  const { root, projectId, project } = createWorkspace();
  const file = ledgerFile(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });

  const entries = [];
  for (let index = 0; index < RECORD_COUNT; index += 1) entries.push(bulkEntry(projectId, index));
  const body = entries.map((entry) => `${JSON.stringify(entry)}\n`).join('');
  fs.writeFileSync(file, body.replace(/\n$/, ''));
  assert.ok(fs.statSync(file).size > 64 * MIB);
  assert.notEqual(fs.readFileSync(file).at(-1), 0x0a);

  const appended = commandFor(projectId, {
    commandId: 'no-trailing-newline',
    idempotencyKey: 'no-trailing-newline-key',
    params: { itemId: 'clip-tail', volumeDb: -2 },
  });
  const appendedResult = resultFor(appended, {
    revisionBefore: RECORD_COUNT,
    revisionAfter: RECORD_COUNT + 1,
    txnId: 'txn-tail',
  });
  const appendedEntry = ledgerEntryFor(appended, appendedResult, 'txn-tail');
  const txn = transactionWithLedgerEntry(project, projectId, appendedEntry, 'txn-tail');
  assert.deepEqual(applyTransaction(root, projectId, txn, { only: ['ledger'] }), ['ledger(+1)']);

  const lines = fs
    .readFileSync(file)
    .toString('utf8')
    .split('\n')
    .filter((line) => line.trim().length > 0);
  assert.equal(lines.length, RECORD_COUNT + 1, 'the missing newline must not merge two records');
  for (const line of lines) JSON.parse(line);
});
