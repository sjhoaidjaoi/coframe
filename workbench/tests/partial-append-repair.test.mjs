import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import {
  JOURNAL_SCHEMA_VERSION,
  applyTransaction,
  markCommitted,
  missingAppendSteps,
  writeJournal,
} from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { makeTransaction, snapshotFiles } from './helpers/r1-fixtures.mjs';

function setup() {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -8;
  const txn = makeTransaction(workspace.project, target);
  writeJournal(workspace.root, workspace.projectId, txn);
  const coframe = path.join(workspace.root, 'projects', workspace.projectId, 'coframe');
  const oplogStep = txn.steps.find((step) => step.kind === 'oplog');
  const ledgerStep = txn.steps.find((step) => step.kind === 'ledger');
  return {
    ...workspace,
    target,
    txn,
    coframe,
    oplog: path.join(coframe, 'oplog.jsonl'),
    ledger: path.join(coframe, 'idempotency.jsonl'),
    oplogEntries: oplogStep.entries.map((entry, index) => ({ ...entry, txnId: txn.txnId, seq: index })),
    ledgerEntry: { ...ledgerStep.entry, txnId: txn.txnId },
  };
}

function writeLines(file, entries) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, entries.map((entry) => `${JSON.stringify(entry)}\n`).join(''));
}

test('command-applied without command-result reports the exact missing seq', () => {
  const f = setup();
  writeLines(f.oplog, [f.oplogEntries[0]]);
  writeLines(f.ledger, [f.ledgerEntry]);
  const missing = missingAppendSteps(f.root, f.projectId, f.txn);
  assert.equal(missing.count, 1);
  assert.deepEqual(missing.keys, [`${f.txn.txnId}:1`]);
});

test('command-result without command-applied reports the exact missing seq', () => {
  const f = setup();
  writeLines(f.oplog, [f.oplogEntries[1]]);
  writeLines(f.ledger, [f.ledgerEntry]);
  const missing = missingAppendSteps(f.root, f.projectId, f.txn);
  assert.equal(missing.count, 1);
  assert.deepEqual(missing.keys, [`${f.txn.txnId}:0`]);
});

test('identical existing records are idempotently skipped', () => {
  const f = setup();
  writeLines(f.oplog, f.oplogEntries);
  writeLines(f.ledger, [f.ledgerEntry]);
  const before = snapshotFiles([f.oplog, f.ledger]);
  const missing = missingAppendSteps(f.root, f.projectId, f.txn);
  assert.equal(missing.count, 0);
  const applied = applyTransaction(f.root, f.projectId, f.txn, { only: ['oplog', 'ledger'] });
  assert.deepEqual(applied, ['oplog(+0)', 'ledger(+0)']);
  assert.deepEqual(snapshotFiles([f.oplog, f.ledger]), before);
});

test('same txnId/seq with different content is an append conflict', () => {
  const f = setup();
  writeLines(f.oplog, [
    f.oplogEntries[0],
    { ...f.oplogEntries[1], status: 'rejected', code: 'VERIFICATION_FAILED' },
  ]);
  writeLines(f.ledger, [f.ledgerEntry]);
  assert.throws(
    () => missingAppendSteps(f.root, f.projectId, f.txn),
    (error) => error.code === 'JOURNAL_APPEND_CONFLICT',
  );
});

test('ledger identity collision with different content is an append conflict', () => {
  const f = setup();
  const tampered = structuredClone(f.ledgerEntry);
  tampered.result.affected.clipIds = ['other'];
  writeLines(f.oplog, f.oplogEntries);
  writeLines(f.ledger, [tampered]);
  assert.throws(
    () => missingAppendSteps(f.root, f.projectId, f.txn),
    (error) => error.code === 'JOURNAL_APPEND_CONFLICT',
  );
});

test('committed journal append repair never rewrites documents', () => {
  const f = setup();
  applyTransaction(f.root, f.projectId, f.txn);
  markCommitted(f.root, f.projectId, f.txn);
  const project = path.join(f.root, 'projects', f.projectId, 'project.json');
  const media = path.join(f.root, 'projects', f.projectId, 'media-links.json');
  const sidecar = path.join(f.coframe, 'edit-state.json');
  const before = snapshotFiles([project, media, sidecar]);
  fs.writeFileSync(f.oplog, '');
  applyTransaction(f.root, f.projectId, f.txn, { only: ['oplog', 'ledger'] });
  assert.deepEqual(snapshotFiles([project, media, sidecar]), before);
  assert.equal(fs.readFileSync(f.oplog, 'utf8').trim().split('\n').length, 2);
  assert.equal(f.txn.schemaVersion, JOURNAL_SCHEMA_VERSION);
});
