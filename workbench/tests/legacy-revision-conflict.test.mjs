/**
 * R00.2-R1 second independent review, defect A02.
 *
 * Legacy (v1) migration used `inspected.state.revision` — the revision written in
 * the v1 sidecar — and ignored every other history source. When the op log, the
 * ledger or a journal carried a HIGHER revision the migration silently adopted the
 * LOWER one, so the project reopened at a revision that never existed and later
 * `expectedRevision` checks disagreed with reality.
 *
 * A revision disagreement between history sources is not resolvable by picking a
 * minimum or a maximum: it means history was lost or forked, and must block the
 * automatic migration and require owner arbitration.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { STATE_SCHEMA_VERSION } from '../src/command-schema.mjs';
import { appendOpLog, loadEditState } from '../src/state-store.mjs';
import { journalDir } from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { commandFor, ledgerEntryFor, makeTransaction, resultFor } from './helpers/r1-fixtures.mjs';

function coframe(root, projectId) {
  return path.join(root, 'projects', projectId, 'coframe');
}

function sidecarPath(root, projectId) {
  return path.join(coframe(root, projectId), 'edit-state.json');
}

function legacyState(projectId, overrides = {}) {
  return {
    schemaVersion: 'coframe.edit-state/v1',
    projectId,
    revision: 2,
    timelineHash: 'sha256:legacy-timeline',
    appliedCommands: [
      { commandId: 'legacy-1', idempotencyKey: 'legacy-key-1', operationType: 'setVolume', revisionBefore: 1, revisionAfter: 2 },
      { commandId: 'legacy-2', idempotencyKey: 'legacy-key-2', operationType: 'setVolume', revisionBefore: 0, revisionAfter: 1 },
    ],
    externalChangeCount: 0,
    ...overrides,
  };
}

function writeLegacy(root, projectId, state) {
  fs.mkdirSync(coframe(root, projectId), { recursive: true });
  const bytes = JSON.stringify(state, null, 2);
  fs.writeFileSync(sidecarPath(root, projectId), bytes);
  return fs.readFileSync(sidecarPath(root, projectId));
}

function seedOplogTo(root, projectId, revision) {
  for (let value = revision - 3; value < revision; value += 1) {
    appendOpLog(root, projectId, {
      type: 'command-applied',
      commandId: `oplog-${value + 1}`,
      idempotencyKey: `oplog-key-${value + 1}`,
      revisionBefore: value,
      revisionAfter: value + 1,
      at: '2026-12-10T00:00:00.000Z',
    });
  }
}

function seedLedgerTo(root, projectId, revision) {
  const command = commandFor(projectId, { commandId: 'ledger-high', idempotencyKey: 'ledger-high' });
  const result = resultFor(command, { revisionBefore: revision - 1, revisionAfter: revision, txnId: 'txn-ledger-high' });
  const file = path.join(coframe(root, projectId), 'idempotency.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(ledgerEntryFor(command, result, 'txn-ledger-high'))}\n`);
}

function seedCommittedJournal(root, projectId, project, revision) {
  const target = structuredClone(project);
  target.timeline.masterBusDb = -7;
  const txn = makeTransaction(project, target);
  txn.revisionBefore = revision - 1;
  txn.revisionAfter = revision;
  txn.state = 'committed';
  const dir = journalDir(root, projectId);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `${txn.txnId}.json`), JSON.stringify(txn, null, 2));
}

function assertBlockedMigration(root, projectId, beforeBytes) {
  let thrown = null;
  try {
    loadEditState(root, projectId, JSON.parse(fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8')), {
      reason: 'legacy-revision-conflict',
    });
  } catch (error) {
    thrown = error;
  }
  assert.ok(thrown, 'migration must be blocked');
  assert.equal(thrown.code, 'MIGRATION_CONFLICT', `unexpected code ${thrown.code}: ${thrown.message}`);
  assert.ok(fs.readFileSync(sidecarPath(root, projectId)).equals(beforeBytes), 'the original v1 sidecar must be preserved byte-for-byte');
  const migrated = JSON.parse(fs.readFileSync(sidecarPath(root, projectId), 'utf8'));
  assert.equal(migrated.schemaVersion, 'coframe.edit-state/v1', 'no v2 sidecar may be written on conflict');
  return thrown;
}

test('a higher op-log revision blocks automatic migration instead of adopting the lower sidecar revision', () => {
  const { root, projectId, project } = createWorkspace();
  const beforeBytes = writeLegacy(root, projectId, legacyState(projectId));
  seedOplogTo(root, projectId, 6);

  const error = assertBlockedMigration(root, projectId, beforeBytes);
  assert.equal(error.detail?.revisionConflict, true);
  assert.ok(
    JSON.stringify(error.detail ?? {}).includes('6'),
    'the diagnostic must report the higher source revision',
  );
  assert.equal(fs.existsSync(path.join(coframe(root, projectId), 'idempotency.jsonl')), false, 'no ledger may be created');
  assert.equal(
    fs.existsSync(path.join(coframe(root, projectId), 'legacy-migration-report.json')),
    true,
    'a read-only report must record the conflict',
  );
  const report = JSON.parse(fs.readFileSync(path.join(coframe(root, projectId), 'legacy-migration-report.json'), 'utf8'));
  assert.equal(report.status, 'OWNER_REVIEW_REQUIRED');
  assert.equal(report.errorCode, 'legacyRevisionConflict');
});

test('a higher ledger revision blocks automatic migration', () => {
  const { root, projectId } = createWorkspace();
  const beforeBytes = writeLegacy(root, projectId, legacyState(projectId));
  seedLedgerTo(root, projectId, 9);
  assertBlockedMigration(root, projectId, beforeBytes);
});

test('a higher committed journal revision blocks automatic migration', () => {
  const { root, projectId, project } = createWorkspace();
  const beforeBytes = writeLegacy(root, projectId, legacyState(projectId));
  seedCommittedJournal(root, projectId, project, 11);
  assertBlockedMigration(root, projectId, beforeBytes);
});

test('a revisionBefore/revisionAfter inversion in legacy history blocks migration', () => {
  const { root, projectId } = createWorkspace();
  const state = legacyState(projectId, {
    appliedCommands: [
      { commandId: 'legacy-1', idempotencyKey: 'legacy-key-1', operationType: 'setVolume', revisionBefore: 5, revisionAfter: 4 },
    ],
  });
  const beforeBytes = writeLegacy(root, projectId, state);
  const project = JSON.parse(fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8'));
  let thrown = null;
  try {
    loadEditState(root, projectId, project, { reason: 'inverted' });
  } catch (error) {
    thrown = error;
  }
  assert.ok(thrown);
  assert.equal(thrown.code, 'MIGRATION_CONFLICT');
  assert.ok(fs.readFileSync(sidecarPath(root, projectId)).equals(beforeBytes));
});

test('agreeing history sources still migrate at their shared revision', () => {
  const { root, projectId, project } = createWorkspace();
  writeLegacy(root, projectId, legacyState(projectId));
  seedOplogTo(root, projectId, 2);

  const loaded = loadEditState(root, projectId, project, { reason: 'legacy-agree' });
  assert.equal(loaded.migrated, true);
  assert.equal(loaded.state.revision, 2, 'the shared revision must be preserved exactly');
  assert.equal(loaded.state.schemaVersion, STATE_SCHEMA_VERSION);
  const backups = fs.readdirSync(path.join(coframe(root, projectId), 'legacy-backups'));
  assert.equal(backups.length, 1, 'the original v1 sidecar must be retained as a byte-exact backup');
});

test('a legacy migration conflict never advances the revision to the maximum', () => {
  const { root, projectId } = createWorkspace();
  writeLegacy(root, projectId, legacyState(projectId));
  seedOplogTo(root, projectId, 12);
  const beforeBytes = fs.readFileSync(sidecarPath(root, projectId));
  assertBlockedMigration(root, projectId, beforeBytes);
  const stillLegacy = JSON.parse(fs.readFileSync(sidecarPath(root, projectId), 'utf8'));
  assert.equal(stillLegacy.revision, 2, 'neither the lower nor the higher revision may be adopted silently');
  assert.equal(stillLegacy.schemaVersion, 'coframe.edit-state/v1');
});
