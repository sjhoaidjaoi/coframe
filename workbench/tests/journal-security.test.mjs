import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  JOURNAL_MAX_BYTES,
  JournalError,
  listJournals,
  readJournal,
  reconcileLocked,
  writeJournal,
} from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { makeTransaction } from './helpers/r1-fixtures.mjs';

function txnForProject() {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -1;
  return { ...workspace, target, txn: makeTransaction(workspace.project, target) };
}

test('unsafe txnId values are rejected without creating a file outside the journal', () => {
  const { root, projectId, txn } = txnForProject();
  const outside = path.join(root, 'outside');
  for (const txnId of ['../outside', '..\\outside', 'txn-/absolute', 'txn-\0bad', `txn-${'a'.repeat(200)}`]) {
    assert.throws(
      () => writeJournal(root, projectId, { ...txn, txnId }),
      (error) => error.code === 'JOURNAL_SCHEMA_INVALID',
      txnId,
    );
  }
  assert.equal(fs.existsSync(outside), false);
});

test('journal basename and project identity must match the load context', () => {
  const { root, projectId, txn } = txnForProject();
  const file = writeJournal(root, projectId, txn);
  const mismatched = path.join(path.dirname(file), 'txn-other-name.json');
  fs.copyFileSync(file, mismatched);
  assert.throws(() => readJournal(mismatched), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');
  assert.throws(() => listJournals(root, projectId), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');

  const wrongProject = JSON.parse(fs.readFileSync(file, 'utf8'));
  wrongProject.projectId = 'p2';
  fs.writeFileSync(file, JSON.stringify(wrongProject, null, 2));
  assert.throws(() => readJournal(file, { workspaceRoot: root, projectId }), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');
});

test('unknown schema, unknown step, missing hashes and oversized files are rejected', () => {
  const { root, projectId, txn } = txnForProject();
  const dir = path.join(root, 'projects', projectId, 'coframe', 'journal');
  fs.mkdirSync(dir, { recursive: true });

  const cases = [
    { ...txn, schemaVersion: 'coframe.txn-journal/v99' },
    { ...txn, steps: [{ kind: 'shell', command: 'whoami' }] },
    {
      ...txn,
      projectHashBefore: undefined,
      steps: txn.steps.map((step) => step.kind === 'project' ? { ...step, projectHashBefore: undefined } : step),
    },
  ];
  for (const value of cases) {
    fs.writeFileSync(path.join(dir, `${value.txnId}.json`), JSON.stringify(value));
    assert.throws(() => listJournals(root, projectId), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');
    fs.unlinkSync(path.join(dir, `${value.txnId}.json`));
  }
  fs.writeFileSync(path.join(dir, 'txn-oversized.json'), Buffer.alloc(JOURNAL_MAX_BYTES + 1, 0x20));
  assert.throws(
    () => listJournals(root, projectId),
    (error) => error instanceof JournalError || error.code === 'FILE_TOO_LARGE',
  );
});

test('symlinked journal files and journal directories are never followed', (t) => {
  const { root, projectId, txn } = txnForProject();
  const dir = path.join(root, 'projects', projectId, 'coframe', 'journal');
  const outsideDir = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-journal-target-'));
  fs.mkdirSync(dir, { recursive: true });
  const outsideFile = path.join(outsideDir, `${txn.txnId}.json`);
  fs.writeFileSync(outsideFile, JSON.stringify(txn));
  try {
    fs.symlinkSync(outsideFile, path.join(dir, `${txn.txnId}.json`), 'file');
  } catch (error) {
    if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) {
      t.skip(`host does not permit file symlink creation: ${error.code}`);
      return;
    }
    throw error;
  }
  assert.throws(() => listJournals(root, projectId), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');

  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(path.dirname(dir), { recursive: true });
  try {
    fs.symlinkSync(outsideDir, dir, 'junction');
  } catch (error) {
    if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) return;
    throw error;
  }
  assert.throws(
    () => writeJournal(root, projectId, txn),
    (error) => ['SYMLINK_REJECTED', 'JOURNAL_SCHEMA_INVALID'].includes(error.code),
  );
});

test('a symlinked project directory is rejected before any journal write', () => {
  const { root } = txnForProject();
  const projects = path.join(root, 'projects');
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-project-target-'));
  const linkedProject = path.join(projects, 'linked-project');
  try {
    fs.symlinkSync(outside, linkedProject, 'junction');
  } catch (error) {
    if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) return;
    throw error;
  }
  const project = { id: 'linked-project', metadata: { fps: 30 }, timeline: { tracks: [], items: [] } };
  const target = structuredClone(project);
  target.timeline.masterBusDb = -3;
  const txn = makeTransaction(project, target);
  assert.throws(
    () => writeJournal(root, 'linked-project', txn),
    (error) => ['SYMLINK_REJECTED', 'JOURNAL_SCHEMA_INVALID'].includes(error.code),
  );
  assert.equal(fs.readdirSync(outside).length, 0);
});

test('a valid legacy prepared journal is recognized but never replayed', () => {
  const { root, projectId, project } = txnForProject();
  const dir = path.join(root, 'projects', projectId, 'coframe', 'journal');
  fs.mkdirSync(dir, { recursive: true });
  const legacy = {
    schemaVersion: 'coframe.txn-journal/v1',
    txnId: 'txn-legacy-security',
    projectId,
    commandId: 'legacy',
    createdAt: '2026-12-10T00:00:00.000Z',
    state: 'prepared',
    steps: [{ kind: 'project', document: { ...project, marker: 'unsafe' } }],
  };
  fs.writeFileSync(path.join(dir, 'txn-legacy-security.json'), JSON.stringify(legacy));
  assert.equal(listJournals(root, projectId).length, 1);
  assert.throws(() => reconcileLocked(root, projectId), (error) => error.code === 'RECOVERY_CONFLICT');
});
