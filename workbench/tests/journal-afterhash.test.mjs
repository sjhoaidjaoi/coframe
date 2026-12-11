/**
 * R00.2-R1 second independent review, defect B01.
 *
 * The previous repair checked the *current* `project.json` against the journal's
 * declared before/after hashes. It never proved that the document carried inside
 * the journal itself still hashes to `projectHashAfter`. A tampered or truncated
 * journal payload was therefore written over the real project while the recovery
 * reported success, and the resulting file no longer matched the hash the journal
 * promised.
 *
 * Every check below must happen BEFORE `project.json` is modified.
 */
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
    sidecar: path.join(projectDir, 'coframe', 'edit-state.json'),
    oplog: path.join(projectDir, 'coframe', 'oplog.jsonl'),
    ledger: path.join(projectDir, 'coframe', 'idempotency.jsonl'),
  };
}

function setup(masterBusDb = -4) {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = masterBusDb;
  const txn = makeTransaction(workspace.project, target);
  return { ...workspace, target, txn };
}

test('normal before state is applied and the result matches afterHash', () => {
  const { root, projectId, txn } = setup(-4);
  writeJournal(root, projectId, txn);
  const report = reconcileLocked(root, projectId);
  assert.equal(report.recovered.length, 1);
  const written = JSON.parse(fs.readFileSync(paths(root, projectId).project, 'utf8'));
  assert.equal(written.timeline.masterBusDb, -4);
  assert.equal(authoritativeEditStateHash(written), txn.steps[0].projectHashAfter);
});

test('normal after state never rewrites the project document', () => {
  const { root, projectId, txn } = setup(-5);
  writeJournal(root, projectId, txn);
  applyTransaction(root, projectId, txn, { only: ['project'] });
  const before = snapshotFiles([paths(root, projectId).project]);
  assert.equal(authoritativeEditStateHash(JSON.parse(fs.readFileSync(paths(root, projectId).project, 'utf8'))), txn.projectHashAfter);
  const report = reconcileLocked(root, projectId);
  assert.equal(report.recovered.length, 1);
  assert.deepEqual(snapshotFiles([paths(root, projectId).project]), before);
});

test('a third manual hash is preserved and requires owner review', () => {
  const { root, projectId, project, txn } = setup(-6);
  writeJournal(root, projectId, txn);
  const manual = structuredClone(project);
  manual.timeline.masterBusDb = -12;
  fs.writeFileSync(paths(root, projectId).project, JSON.stringify(manual, null, 2));
  const beforeManual = fs.readFileSync(paths(root, projectId).project);
  assert.throws(
    () => reconcileLocked(root, projectId),
    (error) => error.code === 'RECOVERY_CONFLICT',
  );
  assert.ok(fs.readFileSync(paths(root, projectId).project).equals(beforeManual));
});

test('a journal document that does not hash to afterHash is refused before any write', () => {
  const { root, projectId, txn } = setup(-4);
  writeJournal(root, projectId, txn);

  // Tamper the payload only. `projectHashAfter` still describes the *original*
  // intended document, so the journal can no longer prove what it will write.
  txn.steps[0].document = structuredClone(txn.steps[0].document);
  txn.steps[0].document.timeline.masterBusDb = -77;
  assert.notEqual(
    authoritativeEditStateHash(txn.steps[0].document),
    txn.steps[0].projectHashAfter,
    'fixture must actually diverge from the declared afterHash',
  );

  const projectFile = paths(root, projectId).project;
  const beforeProject = fs.readFileSync(projectFile);
  const beforeAux = snapshotFiles([
    paths(root, projectId).sidecar,
    paths(root, projectId).oplog,
    paths(root, projectId).ledger,
  ]);

  assert.throws(
    () => applyTransaction(root, projectId, txn),
    (error) => ['RECOVERY_CONFLICT', 'JOURNAL_SCHEMA_INVALID'].includes(error.code),
  );
  assert.ok(fs.readFileSync(projectFile).equals(beforeProject), 'the project document must not be rewritten');
  assert.deepEqual(
    snapshotFiles([
      paths(root, projectId).sidecar,
      paths(root, projectId).oplog,
      paths(root, projectId).ledger,
    ]),
    beforeAux,
    'no sidecar/oplog/ledger write may happen for a tampered journal',
  );
  assert.equal(JSON.parse(fs.readFileSync(projectFile, 'utf8')).timeline.masterBusDb, 0);
});

test('a tampered journal is converted into a conflict record and never replayed', () => {
  const { root, projectId, project, txn } = setup(-4);
  const tampered = structuredClone(txn);
  tampered.steps[0].document.timeline.masterBusDb = -77;
  writeJournal(root, projectId, tampered);

  const projectFile = paths(root, projectId).project;
  const beforeProject = fs.readFileSync(projectFile);

  assert.throws(
    () => reconcileLocked(root, projectId),
    (error) => error.code === 'RECOVERY_CONFLICT' && error.detail?.ownerAction === 'OWNER_REVIEW_REQUIRED',
  );
  assert.ok(fs.readFileSync(projectFile).equals(beforeProject));
  const conflicts = fs.readdirSync(journalDir(root, projectId)).filter((name) => name.includes('.conflict-'));
  assert.equal(conflicts.length, 1, 'exactly one independent conflict record must be written');
  // The original journal must stay byte-identical so the owner can inspect it.
  const original = JSON.parse(fs.readFileSync(path.join(journalDir(root, projectId), `${txn.txnId}.json`), 'utf8'));
  assert.equal(original.state, 'prepared');
  assert.equal(original.steps[0].document.timeline.masterBusDb, -77);

  // A second reconcile must not reset the conflict or replay anything.
  assert.throws(() => reconcileLocked(root, projectId), (error) => error.code === 'RECOVERY_CONFLICT');
  assert.ok(fs.readFileSync(projectFile).equals(beforeProject));
});

test('a journal-level afterHash that disagrees with its project step is rejected', () => {
  const { root, projectId, project, txn } = setup(-4);
  const other = structuredClone(project);
  other.timeline.masterBusDb = -33;
  txn.projectHashAfter = authoritativeEditStateHash(other);
  writeJournal(root, projectId, txn);
  const beforeProject = fs.readFileSync(paths(root, projectId).project);
  assert.throws(
    () => applyTransaction(root, projectId, txn),
    (error) => error.code === 'JOURNAL_SCHEMA_INVALID' || error.code === 'RECOVERY_CONFLICT',
  );
  assert.ok(fs.readFileSync(paths(root, projectId).project).equals(beforeProject));
});

test('journal document projectId and revision must match the transaction', () => {
  const { root, projectId, txn } = setup(-4);

  const wrongProject = structuredClone(txn);
  const sidecarStep = wrongProject.steps.find((step) => step.kind === 'sidecar');
  sidecarStep.document.projectId = 'some-other-project';
  const projectFile = paths(root, projectId).project;
  const beforeProject = fs.readFileSync(projectFile);
  assert.throws(
    () => applyTransaction(root, projectId, wrongProject),
    (error) => ['JOURNAL_SCHEMA_INVALID', 'RECOVERY_CONFLICT'].includes(error.code),
  );
  assert.ok(fs.readFileSync(projectFile).equals(beforeProject));

  const wrongRevision = structuredClone(txn);
  const revisionStep = wrongRevision.steps.find((step) => step.kind === 'sidecar');
  revisionStep.document.revision = 91;
  assert.throws(
    () => applyTransaction(root, projectId, wrongRevision),
    (error) => ['JOURNAL_SCHEMA_INVALID', 'RECOVERY_CONFLICT'].includes(error.code),
  );
  assert.ok(fs.readFileSync(projectFile).equals(beforeProject));
});

test('an interrupted recovery resumes without rewriting the project twice', () => {
  const { root, projectId, txn } = setup(-8);
  writeJournal(root, projectId, txn);
  let exited = false;
  assert.throws(
    () =>
      applyTransaction(root, projectId, txn, {
        faultHook: (point) => {
          if (point === 'after-project' && !exited) {
            exited = true;
            throw new Error('simulated crash after the project write');
          }
        },
      }),
    /simulated crash/,
  );
  const written = JSON.parse(fs.readFileSync(paths(root, projectId).project, 'utf8'));
  assert.equal(authoritativeEditStateHash(written), txn.projectHashAfter);
  const before = snapshotFiles([paths(root, projectId).project]);
  const report = reconcileLocked(root, projectId);
  assert.equal(report.recovered.length, 1);
  assert.deepEqual(snapshotFiles([paths(root, projectId).project]), before, 'the completed project write must not repeat');
  assert.ok(fs.existsSync(paths(root, projectId).sidecar));
  assert.ok(fs.existsSync(paths(root, projectId).ledger));
});
