/**
 * R00.2-R1 second independent review, defect A03.
 *
 * Recoverability was decided by counting successfully parsed records. A ledger
 * (or op log) that existed but was damaged produced zero parsed records, so the
 * project was classified as brand new and initialized at revision 0 — silently
 * declaring a project with real, unrecoverable-looking history to be empty.
 *
 * File EXISTENCE has to be part of the decision, and an unverifiable history
 * source must block initialization instead of being treated as absent.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { loadEditState } from '../src/state-store.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { commandFor, ledgerEntryFor, resultFor } from './helpers/r1-fixtures.mjs';

function coframe(root, projectId) {
  return path.join(root, 'projects', projectId, 'coframe');
}

function ledgerPath(root, projectId) {
  return path.join(coframe(root, projectId), 'idempotency.jsonl');
}

function oplogPath(root, projectId) {
  return path.join(coframe(root, projectId), 'oplog.jsonl');
}

function sidecarPath(root, projectId) {
  return path.join(coframe(root, projectId), 'edit-state.json');
}

function writeRaw(file, bytes) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, bytes);
  return fs.readFileSync(file);
}

function expectBlocked(root, projectId, project, expectedSources) {
  let error = null;
  try {
    loadEditState(root, projectId, project, { reason: 'corrupt-ledger-init' });
  } catch (caught) {
    error = caught;
  }
  assert.ok(error, 'initialization at revision 0 must be refused');
  assert.equal(error.code, 'STATE_CORRUPTED', `unexpected code ${error.code}: ${error.message}`);
  assert.ok(error.detail?.sources, 'the failure must carry read-only source diagnostics');
  for (const [source, expected] of Object.entries(expectedSources)) {
    assert.equal(error.detail.sources[source], expected, `source ${source}`);
  }
  assert.equal(fs.existsSync(sidecarPath(root, projectId)), false, 'no sidecar may be created');
  return error;
}

test('a damaged ledger without a sidecar is never treated as a brand-new project', () => {
  const { root, projectId, project } = createWorkspace();
  const before = writeRaw(ledgerPath(root, projectId), '{"schemaVersion":"coframe.idempotency-ledger/v1",\n');
  expectBlocked(root, projectId, project, { ledger: 'damaged', sidecar: 'absent', oplog: 'absent' });
  assert.ok(fs.readFileSync(ledgerPath(root, projectId)).equals(before), 'the damaged ledger must be preserved byte-for-byte');
});

test('an existing but empty ledger file is not a brand-new project', () => {
  const { root, projectId, project } = createWorkspace();
  const before = writeRaw(ledgerPath(root, projectId), '');
  expectBlocked(root, projectId, project, { ledger: 'empty' });
  assert.equal(fs.readFileSync(ledgerPath(root, projectId)).length, 0);
  assert.ok(fs.readFileSync(ledgerPath(root, projectId)).equals(before));
});

test('a partially valid ledger blocks initialization and is preserved', () => {
  const { root, projectId, project } = createWorkspace();
  const command = commandFor(projectId, { commandId: 'partial-1', idempotencyKey: 'partial-key-1' });
  const result = resultFor(command, { revisionBefore: 0, revisionAfter: 1, txnId: 'txn-partial-1' });
  const valid = JSON.stringify(ledgerEntryFor(command, result, 'txn-partial-1'));
  const before = writeRaw(ledgerPath(root, projectId), `${valid}\n{"truncated":\n`);
  expectBlocked(root, projectId, project, { ledger: 'damaged', oplog: 'absent' });
  assert.ok(fs.readFileSync(ledgerPath(root, projectId)).equals(before), 'no repair of a damaged ledger is permitted here');
});

test('a damaged op log without a sidecar blocks instead of resetting to revision 0', () => {
  const { root, projectId, project } = createWorkspace();
  const before = writeRaw(
    oplogPath(root, projectId),
    '{"type":"command-applied","revisionAfter":4}\n{"type":"broken"\n',
  );
  expectBlocked(root, projectId, project, { oplog: 'damaged' });
  assert.ok(fs.readFileSync(oplogPath(root, projectId)).equals(before), 'the op log must not be rewritten');
});

test('a truly new project still initializes at revision zero', () => {
  const { root, projectId, project } = createWorkspace();
  const loaded = loadEditState(root, projectId, project, { reason: 'genuinely-new' });
  assert.equal(loaded.state.revision, 0);
  assert.equal(loaded.state.recoveryUnverified, false);
  assert.equal(loaded.recovered, false);
  assert.ok(fs.existsSync(sidecarPath(root, projectId)));
  assert.ok(fs.existsSync(oplogPath(root, projectId)));
});

test('a damaged ledger with a readable sidecar is not silently overwritten', () => {
  const { root, projectId, project } = createWorkspace();
  // Build a real, consistent state first, then damage the ledger underneath it.
  loadEditState(root, projectId, project, { reason: 'seed' });
  const state = JSON.parse(fs.readFileSync(sidecarPath(root, projectId), 'utf8'));
  const damaged = writeRaw(ledgerPath(root, projectId), 'not-json-at-all\n');
  let error = null;
  try {
    loadEditState(root, projectId, project, { reason: 'damaged-ledger-with-sidecar' });
  } catch (caught) {
    error = caught;
  }
  assert.ok(error);
  assert.equal(error.code, 'STATE_CORRUPTED');
  assert.ok(fs.readFileSync(ledgerPath(root, projectId)).equals(damaged), 'the damaged ledger must be preserved');
  const after = JSON.parse(fs.readFileSync(sidecarPath(root, projectId), 'utf8'));
  assert.equal(after.revision, state.revision, 'the sidecar revision must not move');
});
