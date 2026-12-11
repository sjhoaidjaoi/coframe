import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { EditCommandExecutor } from '../src/executor.mjs';
import { writeJournal } from '../src/journal.mjs';
import { loadEditState } from '../src/state-store.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import {
  commandFor,
  ledgerEntryFor,
  makeTransaction,
  resultFor,
  snapshotFiles,
  writeLedger,
} from './helpers/r1-fixtures.mjs';

function frame() {
  let value = 0;
  return () => value++;
}

test('ledger-only recovery never resets revision to zero and gates new writes', async () => {
  const { root, projectId, project } = createWorkspace();
  const command = commandFor(projectId);
  const result = resultFor(command, { revisionBefore: 7, revisionAfter: 8 });
  writeLedger(root, projectId, [ledgerEntryFor(command, result)]);

  const loaded = loadEditState(root, projectId, project, { reason: 'ledger-only' });
  assert.equal(loaded.state.revision, 8);
  assert.equal(loaded.state.recoveryUnverified, true);

  const calls = [];
  const executor = new EditCommandExecutor({
    workspaceRoot: root,
    freecutRoot: 'unused',
    bridge: {
      async apply(input) {
        calls.push(input);
        throw new Error('bridge must not be called');
      },
    },
    now: frame(),
  });
  const blocked = await executor.execute(
    commandFor(projectId, {
      commandId: 'new-after-ledger-only',
      idempotencyKey: 'new-after-ledger-only',
      expectedRevision: 8,
    }),
  );
  assert.equal(blocked.status, 'rejected');
  assert.equal(blocked.code, 'RECOVERY_REQUIRED');
  assert.equal(calls.length, 0);
});

test('verified replay remains available in an unverified recovery state', async () => {
  const { root, projectId, project } = createWorkspace();
  const command = commandFor(projectId);
  const result = resultFor(command, { revisionBefore: 7, revisionAfter: 8 });
  const entry = ledgerEntryFor(command, result);
  writeLedger(root, projectId, [entry]);
  loadEditState(root, projectId, project, { reason: 'ledger-only' });

  const projectFile = path.join(root, 'projects', projectId, 'project.json');
  const before = snapshotFiles([projectFile]);
  const calls = [];
  const executor = new EditCommandExecutor({
    workspaceRoot: root,
    freecutRoot: 'unused',
    bridge: {
      async apply(input) {
        calls.push(input);
      },
    },
  });
  const replay = await executor.execute({ ...command, expectedRevision: 0 });
  assert.equal(replay.schemaVersion, 'coframe.edit-result-replay/v1');
  assert.deepEqual(replay.result, result);
  assert.equal(replay.replay.marker, 'idempotent_replay');
  assert.equal(calls.length, 0);
  assert.deepEqual(snapshotFiles([projectFile]), before);
});

test('state inspection is byte/mtime read-only even when recovery is required', () => {
  const { root, projectId, project } = createWorkspace();
  const command = commandFor(projectId);
  const result = resultFor(command, { revisionBefore: 7, revisionAfter: 8 });
  writeLedger(root, projectId, [ledgerEntryFor(command, result)]);
  const coframeDir = path.join(root, 'projects', projectId, 'coframe');
  const files = fs.readdirSync(coframeDir).map((name) => path.join(coframeDir, name));
  const before = snapshotFiles(files);
  const executor = new EditCommandExecutor({ workspaceRoot: root, freecutRoot: 'unused' });
  const summary = executor.readState(projectId);
  assert.equal(summary.revision, 8);
  assert.equal(summary.requiresRecovery, true);
  assert.equal(summary.recoveryUnverified, true);
  assert.deepEqual(snapshotFiles(files), before);
  assert.equal(project.id, projectId);
});

test('pending journal requires lock-protected reconcile instead of fresh initialization', () => {
  const { root, projectId, project } = createWorkspace();
  const target = structuredClone(project);
  target.timeline.masterBusDb = -3;
  const txn = makeTransaction(project, target);
  writeJournal(root, projectId, txn);
  assert.throws(
    () => loadEditState(root, projectId, project, { reason: 'pending-journal' }),
    (error) => error.code === 'RECOVERY_REQUIRED',
  );
});

test('a truly empty workspace still permits first revision zero', () => {
  const { root, projectId, project } = createWorkspace();
  const loaded = loadEditState(root, projectId, project, { reason: 'first-run' });
  assert.equal(loaded.state.revision, 0);
  assert.equal(loaded.state.recoveryUnverified, false);
});
