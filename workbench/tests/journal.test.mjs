/**
 * R1.4 unit-level tests for the lock and the write-ahead journal.
 *
 * These exercise the mechanism directly (no command layer, no action layer):
 * lock exclusivity, stale-lock reclaim, crash between journal steps, repeated
 * reconciliation and append repair after truncation.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  JournalError,
  acquireProjectLock,
  applyTransaction,
  listJournals,
  lockPath,
  markCommitted,
  missingAppendSteps,
  readJournal,
  reconcile,
  releaseProjectLock,
  writeJournal,
} from '../src/journal.mjs';
import { authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { FINGERPRINT_VERSION, LEDGER_SCHEMA_VERSION } from '../src/idempotency.mjs';
import { createWorkspace, readLines } from './helpers/workspace.mjs';

function makeTxn(projectId, project, overrides = {}) {
  const target = { id: projectId, marker: 'committed-project' };
  const projectHashBefore = authoritativeEditStateHash(project);
  const projectHashAfter = authoritativeEditStateHash(target);
  return {
    schemaVersion: 'coframe.txn-journal/v2',
    txnId: 'txn-test-1',
    projectId,
    commandId: 'cmd-1',
    createdAt: '2026-12-10T00:00:00.000Z',
    state: 'prepared',
    hashVersion: 'coframe.edit-state-hash/v2',
    projectHashBefore,
    projectHashAfter,
    revisionBefore: 0,
    revisionAfter: 1,
    steps: [
      { kind: 'project', document: target, projectHashBefore, projectHashAfter },
      { kind: 'media-links', document: { version: '1.0', mediaIds: [{ id: 'm-video', addedAt: 1 }] } },
      { kind: 'sidecar', document: { schemaVersion: 'coframe.edit-state/v2', projectId, revision: 1 } },
      { kind: 'oplog', entries: [{ type: 'command-applied', commandId: 'cmd-1' }, { type: 'command-result', commandId: 'cmd-1' }] },
      {
        kind: 'ledger',
        entry: {
          schemaVersion: LEDGER_SCHEMA_VERSION,
          fingerprintVersion: FINGERPRINT_VERSION,
          fingerprint: `sha256:${'0'.repeat(64)}`,
          commandId: 'cmd-1',
          idempotencyKey: 'idem-1',
          projectId,
          operationType: 'setVolume',
          revisionBefore: 0,
          revisionAfter: 1,
          appliedAt: '2026-12-10T00:00:00.000Z',
          txnId: 'txn-test-1',
          result: {
            schemaVersion: 'coframe.edit-result/v1',
            commandId: 'cmd-1',
            projectId,
            operationType: 'setVolume',
            status: 'applied',
            code: 'OK',
            message: 'applied',
            revisionBefore: 0,
            revisionAfter: 1,
            idempotentReplay: false,
            affected: { clipIds: ['c1'], linkedClipIds: ['c1'] },
            verification: { passed: true, checks: [] },
            inverse: null,
            durationMs: 1,
            executedAt: '2026-12-10T00:00:00.000Z',
            txnId: 'txn-test-1',
          },
        },
      },
    ],
    ...overrides,
  };
}

test('the lock is exclusive and only the owner can release it', async () => {
  const { root, projectId } = createWorkspace();
  const first = await acquireProjectLock(root, projectId, { commandId: 'cmd-1' });
  await assert.rejects(
    () => acquireProjectLock(root, projectId, { commandId: 'cmd-2', waitMs: 0 }),
    (error) => error instanceof JournalError && error.code === 'LOCK_UNAVAILABLE',
  );
  assert.equal(releaseProjectLock(root, projectId, 'not-my-token'), false, 'a foreign token must not release the lock');
  assert.ok(fs.existsSync(lockPath(root, projectId)));
  assert.equal(releaseProjectLock(root, projectId, first.token), true);
  const second = await acquireProjectLock(root, projectId, { commandId: 'cmd-3' });
  assert.ok(second.token);
  releaseProjectLock(root, projectId, second.token);
});

test('a stale lock from a dead process is reclaimed and kept as evidence', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({ token: 'dead', pid: 999_999, hostname: os.hostname(), acquiredAt: 1, expiresAt: 2 }),
  );
  const lock = await acquireProjectLock(root, projectId, { commandId: 'cmd-1', waitMs: 0 });
  assert.ok(lock.token);
  const staleFiles = fs.readdirSync(path.dirname(file)).filter((name) => name.includes('.stale-'));
  assert.equal(staleFiles.length, 1, 'the reclaimed lock must be preserved for diagnosis');
  releaseProjectLock(root, projectId, lock.token);
});

test('a live lock past its TTL is never stolen', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({ token: 'live', pid: process.pid, hostname: os.hostname(), acquiredAt: 1, expiresAt: 2 }),
  );
  await assert.rejects(
    () => acquireProjectLock(root, projectId, { commandId: 'cmd-1', waitMs: 0 }),
    (error) => error.code === 'LOCK_UNAVAILABLE',
  );
});

test('a journal is written before any target file changes', () => {
  const { root, projectId, project } = createWorkspace();
  const txn = makeTxn(projectId, project);
  const before = fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8');
  writeJournal(root, projectId, txn);
  const after = fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8');
  assert.equal(before, after, 'writing the journal must not touch the project document');
  assert.equal(listJournals(root, projectId).length, 1);
});

test('a crash between journal steps is repaired by reconcile', async () => {
  const { root, projectId, project } = createWorkspace();
  const txn = makeTxn(projectId, project);
  writeJournal(root, projectId, txn);

  // Simulate a crash after the project document was written but before the rest.
  applyTransaction(root, projectId, txn, {
    only: ['project'],
    faultHook: () => {},
  });
  assert.equal(JSON.parse(fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8')).marker, 'committed-project');
  assert.equal(fs.existsSync(path.join(root, 'projects', projectId, 'coframe', 'edit-state.json')), false);

  const report = await reconcile(root, projectId);
  assert.equal(report.recovered.length, 1);
  const sidecar = JSON.parse(fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'edit-state.json'), 'utf8'));
  assert.equal(sidecar.revision, 1);
  const oplog = readLines(path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl'));
  assert.equal(oplog.length, 2);
  const ledger = readLines(path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl'));
  assert.equal(ledger.length, 1);
});

test('reconcile is idempotent: running it again changes nothing', async () => {
  const { root, projectId, project } = createWorkspace();
  const txn = makeTxn(projectId, project);
  writeJournal(root, projectId, txn);
  await reconcile(root, projectId);

  const snapshot = () => ({
    project: fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8'),
    sidecar: fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'edit-state.json'), 'utf8'),
    oplog: fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl'), 'utf8'),
    ledger: fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl'), 'utf8'),
  });
  const first = snapshot();
  const second = await reconcile(root, projectId);
  assert.equal(second.recovered.length, 0);
  assert.equal(second.alreadyCommitted.length, 1);
  assert.deepEqual(snapshot(), first);
});

test('a truncated op log of a committed transaction is repaired without touching documents', async () => {
  const { root, projectId, project } = createWorkspace();
  const txn = makeTxn(projectId, project);
  writeJournal(root, projectId, txn);
  applyTransaction(root, projectId, txn);
  markCommitted(root, projectId, txn);

  const projectBefore = fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8');
  const oplogFile = path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl');
  fs.writeFileSync(oplogFile, '');
  const missing = missingAppendSteps(
    root,
    projectId,
    readJournal(path.join(root, 'projects', projectId, 'coframe', 'journal', `${txn.txnId}.json`)),
  );
  assert.equal(missing.count, 2, 'only the two op-log records are missing; the ledger remains durable');
  assert.deepEqual(missing.keys.slice(0, 2), ['txn-test-1:0', 'txn-test-1:1']);

  const report = await reconcile(root, projectId);
  assert.equal(report.repairedAppends.length, 1);
  assert.equal(readLines(oplogFile).length, 2);
  assert.equal(
    fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8'),
    projectBefore,
    'repairing append-only files must never rewrite a document a later commit may own',
  );
});

test('a corrupt journal entry is reported instead of being applied blindly', () => {
  const { root, projectId } = createWorkspace();
  const dir = path.join(root, 'projects', projectId, 'coframe', 'journal');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'txn-broken.json'), '{ not json');
  assert.throws(() => listJournals(root, projectId), (error) => error instanceof JournalError && error.code === 'JOURNAL_CORRUPTED');
});
