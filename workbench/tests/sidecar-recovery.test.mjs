/**
 * R1.3: a damaged sidecar must never be treated as a first run.
 *
 * Covered states: missing file, corrupt JSON, schema error, illegal revision,
 * project-id mismatch, missing sidecar with existing history, and a corrupt op
 * log. Recovery is only allowed from a verified log; everything else fails
 * closed and keeps the damaged file as evidence.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { readLedger, resolveIdempotency, requestFingerprint } from '../src/idempotency.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import {
  EditStateError,
  appendOpLog,
  loadEditState,
  readOpLogStrict,
  recoverStateFromOpLog,
} from '../src/state-store.mjs';
import { createWorkspace, readStateFile } from './helpers/workspace.mjs';

function sidecarPath(root, projectId) {
  return path.join(root, 'projects', projectId, 'coframe', 'edit-state.json');
}

function writeSidecar(root, projectId, contents) {
  const file = sidecarPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, typeof contents === 'string' ? contents : JSON.stringify(contents, null, 2));
  return file;
}

function seedHistory(root, projectId, project) {
  appendOpLog(root, projectId, { type: 'state-initialized', revision: 0, stateHash: 'sha256:old', at: '2026-12-10T00:00:00.000Z' });
  appendOpLog(root, projectId, {
    type: 'command-applied',
    schemaVersion: 'coframe.edit-command/v1',
    commandId: 'cmd-1',
    idempotencyKey: 'idem-1',
    operationType: 'setVolume',
    params: { itemId: 'c1', volumeDb: -6 },
    revisionBefore: 0,
    revisionAfter: 1,
    stateHash: authoritativeEditStateHash(project),
    hashVersion: EDIT_STATE_HASH_VERSION,
    at: '2026-12-10T00:00:01.000Z',
  });
}

test('a corrupt sidecar with no history fails closed and keeps the file', () => {
  const { root, projectId, project } = createWorkspace();
  const file = writeSidecar(root, projectId, '{ this is not json');
  assert.throws(
    () => loadEditState(root, projectId, project),
    (error) => error instanceof EditStateError && error.code === 'STATE_CORRUPTED',
  );
  assert.ok(fs.existsSync(file), 'the damaged sidecar must not be deleted');
  const quarantined = fs.readdirSync(path.dirname(file)).filter((name) => name.includes('edit-state.invalid'));
  assert.equal(quarantined.length, 1, 'a quarantined copy must be kept as evidence');
});

test('a corrupt sidecar is recovered from a verified op log, never reset to 0', () => {
  const { root, projectId, project } = createWorkspace();
  seedHistory(root, projectId, project);
  writeSidecar(root, projectId, '{"schemaVersion": "coframe.edit-state/v2", "projectId":');

  const loaded = loadEditState(root, projectId, project);
  assert.equal(loaded.recovered, true);
  assert.equal(loaded.state.revision, 1, 'revision must come from the log, not from a fresh 0');
  assert.equal(loaded.state.recoveredFrom, 'oplog');
  const log = readOpLogStrict(root, projectId);
  assert.equal(log.entries.at(-1).type, 'state-recovered');
});

test('a missing sidecar with existing history is not treated as a first run', () => {
  const { root, projectId, project } = createWorkspace();
  seedHistory(root, projectId, project);
  const loaded = loadEditState(root, projectId, project);
  assert.equal(loaded.recovered, true);
  assert.equal(loaded.state.revision, 1);
  assert.notEqual(loaded.state.revision, 0);
});

test('a missing sidecar with no history is a genuine first initialization', () => {
  const { root, projectId, project } = createWorkspace();
  const loaded = loadEditState(root, projectId, project);
  assert.equal(loaded.recovered, false);
  assert.equal(loaded.state.revision, 0);
});

test('an illegal revision is a schema error, not a silent reset', () => {
  const { root, projectId, project } = createWorkspace();
  writeSidecar(root, projectId, {
    schemaVersion: 'coframe.edit-state/v2',
    projectId,
    revision: 'seven',
    timelineHash: 'sha256:x',
    appliedCommands: [],
  });
  assert.throws(
    () => loadEditState(root, projectId, project),
    (error) => error instanceof EditStateError && error.code === 'STATE_CORRUPTED',
  );
});

test('an unknown schemaVersion is refused', () => {
  const { root, projectId, project } = createWorkspace();
  writeSidecar(root, projectId, {
    schemaVersion: 'coframe.edit-state/v99',
    projectId,
    revision: 3,
    timelineHash: 'sha256:x',
    appliedCommands: [],
  });
  assert.throws(() => loadEditState(root, projectId, project), (error) => error.code === 'STATE_CORRUPTED');
});

test('a sidecar belonging to another project is never adopted', () => {
  const { root, projectId, project } = createWorkspace();
  writeSidecar(root, projectId, {
    schemaVersion: 'coframe.edit-state/v2',
    projectId: 'someone-else',
    revision: 12,
    authoritativeHash: 'sha256:x',
    timelineHash: 'sha256:x',
    appliedCommands: [],
  });
  assert.throws(
    () => loadEditState(root, projectId, project),
    (error) => error instanceof EditStateError && error.code === 'PROJECT_STATE_UNREADABLE',
  );
  const state = readStateFile(root, projectId);
  assert.equal(state.projectId, 'someone-else', 'the foreign sidecar must be left untouched');
});

test('a corrupt op log blocks recovery instead of resetting history', () => {
  const { root, projectId, project } = createWorkspace();
  seedHistory(root, projectId, project);
  const logFile = path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl');
  fs.appendFileSync(logFile, 'this line is not json\n');
  assert.throws(
    () => recoverStateFromOpLog(root, projectId, project, { reason: 'test' }),
    (error) => error instanceof EditStateError && error.code === 'STATE_CORRUPTED',
  );
  assert.throws(() => loadEditState(root, projectId, project), (error) => error.code === 'STATE_CORRUPTED');
});

test('a torn final op-log line is tolerated and reported as torn, not as corruption', () => {
  const { root, projectId, project } = createWorkspace();
  seedHistory(root, projectId, project);
  const logFile = path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl');
  fs.appendFileSync(logFile, '{"type":"command-applied","commandId":"cmd-2"');
  const read = readOpLogStrict(root, projectId);
  assert.equal(read.corruptLines.length, 1);
  assert.equal(read.corruptLines[0].tornTail, true);
});

test('recovered history cannot be used to bypass idempotency protection', () => {
  const { root, projectId, project } = createWorkspace();
  seedHistory(root, projectId, project);
  const loaded = loadEditState(root, projectId, project);
  assert.equal(loaded.recovered, true);

  const ledger = readLedger(root, projectId);
  assert.equal(ledger.entries.length, 1, 'history must be rebuilt into the ledger');
  const entry = ledger.entries[0];
  assert.equal(entry.commandId, 'cmd-1');
  assert.equal(entry.result, null, 'R00.2.4 never stored the full result');

  const command = {
    schemaVersion: 'coframe.edit-command/v1',
    projectId,
    operationType: 'setVolume',
    params: { itemId: 'c1', volumeDb: -6 },
    commandId: 'cmd-1',
    idempotencyKey: 'idem-1',
  };
  const decision = resolveIdempotency({
    entries: ledger.entries,
    command,
    fingerprint: requestFingerprint(command),
  });
  assert.equal(decision.kind, 'conflict', 'a retry of recovered history must be refused, not re-executed');
  assert.equal(decision.reason, 'legacy-record-unverifiable');
});
