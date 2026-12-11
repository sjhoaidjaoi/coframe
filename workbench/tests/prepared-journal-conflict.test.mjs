import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { applyTransaction, journalDir, reconcileLocked, writeJournal } from '../src/journal.mjs';
import { authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { makeTransaction, snapshotFiles } from './helpers/r1-fixtures.mjs';

function paths(root, projectId) {
  const projectDir = path.join(root, 'projects', projectId);
  return {
    project: path.join(projectDir, 'project.json'),
    mediaLinks: path.join(projectDir, 'media-links.json'),
    coframe: path.join(projectDir, 'coframe'),
    sidecar: path.join(projectDir, 'coframe', 'edit-state.json'),
    oplog: path.join(projectDir, 'coframe', 'oplog.jsonl'),
    ledger: path.join(projectDir, 'coframe', 'idempotency.jsonl'),
  };
}

test('prepared journal resumes when the project is still at before', () => {
  const { root, projectId, project } = createWorkspace();
  const target = structuredClone(project);
  target.timeline.masterBusDb = -4;
  const txn = makeTransaction(project, target);
  writeJournal(root, projectId, txn);
  const report = reconcileLocked(root, projectId);
  assert.equal(report.recovered.length, 1);
  const after = JSON.parse(fs.readFileSync(paths(root, projectId).project, 'utf8'));
  assert.equal(after.timeline.masterBusDb, -4);
  assert.equal(authoritativeEditStateHash(after), txn.projectHashAfter);
});

test('prepared journal at after only fills sidecar and append-only state', () => {
  const { root, projectId, project } = createWorkspace();
  const target = structuredClone(project);
  target.timeline.masterBusDb = -5;
  const txn = makeTransaction(project, target);
  writeJournal(root, projectId, txn);
  applyTransaction(root, projectId, txn, { only: ['project'] });
  const before = snapshotFiles([paths(root, projectId).project]);
  const report = reconcileLocked(root, projectId);
  assert.equal(report.recovered.length, 1);
  assert.deepEqual(snapshotFiles([paths(root, projectId).project]), before);
  assert.ok(fs.existsSync(paths(root, projectId).sidecar));
  assert.ok(fs.existsSync(paths(root, projectId).ledger));
});

test('a third project hash is preserved and becomes an owner-review conflict', () => {
  const { root, projectId, project } = createWorkspace();
  const target = structuredClone(project);
  target.timeline.masterBusDb = -6;
  const txn = makeTransaction(project, target);
  writeJournal(root, projectId, txn);

  const manual = structuredClone(project);
  manual.timeline.masterBusDb = -12;
  const projectFile = paths(root, projectId).project;
  fs.writeFileSync(projectFile, JSON.stringify(manual, null, 2));
  const beforeManual = fs.readFileSync(projectFile);
  const beforeAux = snapshotFiles([
    paths(root, projectId).sidecar,
    paths(root, projectId).oplog,
    paths(root, projectId).ledger,
  ]);

  assert.throws(
    () => reconcileLocked(root, projectId),
    (error) => error.code === 'RECOVERY_CONFLICT' && error.detail.ownerAction === 'OWNER_REVIEW_REQUIRED',
  );
  assert.ok(fs.readFileSync(projectFile).equals(beforeManual), 'manual project bytes must remain exact');
  assert.deepEqual(
    snapshotFiles([
      paths(root, projectId).sidecar,
      paths(root, projectId).oplog,
      paths(root, projectId).ledger,
    ]),
    beforeAux,
    'no committed sidecar/oplog/ledger state may be written on conflict',
  );

  const journalFiles = fs.readdirSync(journalDir(root, projectId));
  assert.equal(journalFiles.filter((name) => name.includes('.conflict-')).length, 1);
  const original = JSON.parse(fs.readFileSync(path.join(journalDir(root, projectId), `${txn.txnId}.json`), 'utf8'));
  assert.equal(original.state, 'prepared', 'the original journal must not be overwritten');

  assert.throws(() => reconcileLocked(root, projectId), (error) => error.code === 'RECOVERY_CONFLICT');
});

test('legacy prepared journal without hashes is not replayed', () => {
  const { root, projectId, project } = createWorkspace();
  const dir = journalDir(root, projectId);
  fs.mkdirSync(dir, { recursive: true });
  const legacy = {
    schemaVersion: 'coframe.txn-journal/v1',
    txnId: 'txn-legacy-1',
    projectId,
    commandId: 'cmd-legacy-1',
    createdAt: '2026-12-10T00:00:00.000Z',
    state: 'prepared',
    steps: [{ kind: 'project', document: { ...project, marker: 'must-not-apply' } }],
  };
  fs.writeFileSync(path.join(dir, 'txn-legacy-1.json'), JSON.stringify(legacy, null, 2));
  const before = fs.readFileSync(paths(root, projectId).project);
  assert.throws(
    () => reconcileLocked(root, projectId),
    (error) => error.code === 'RECOVERY_CONFLICT' && /legacy prepared journal/.test(error.message),
  );
  assert.ok(fs.readFileSync(paths(root, projectId).project).equals(before));
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, 'txn-legacy-1.json'), 'utf8')).state, 'prepared');
});

test('project precondition detects an injection between planning and apply', () => {
  const { root, projectId, project } = createWorkspace();
  const target = structuredClone(project);
  target.timeline.masterBusDb = -9;
  const txn = makeTransaction(project, target);

  const injected = structuredClone(project);
  injected.timeline.masterBusDb = -15;
  fs.writeFileSync(paths(root, projectId).project, JSON.stringify(injected, null, 2));
  assert.throws(
    () => applyTransaction(root, projectId, txn, { only: ['project'] }),
    (error) => error.code === 'RECOVERY_CONFLICT',
  );
  assert.equal(JSON.parse(fs.readFileSync(paths(root, projectId).project, 'utf8')).timeline.masterBusDb, -15);
});
