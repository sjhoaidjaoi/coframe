/**
 * R00.2-R1 second independent review, defect A01.
 *
 * A v2 sidecar that passed the strict schema check was treated as "history is
 * complete". When the idempotency ledger (or the op log) was missing while the
 * sidecar still listed applied commands, the ledger lookup returned nothing and
 * the already-executed command was classified as NEW — so it was executed against
 * the real FreeCut action layer a second time.
 *
 * The acceptance requirement is explicit: an already-executed command must never
 * be judged new when a history source is incomplete, and a genuine bridge call is
 * the only proof that matters.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { EditCommandExecutor } from '../src/executor.mjs';
import { STATE_SCHEMA_VERSION, validateCommand } from '../src/command-schema.mjs';
import { appendOpLog, loadEditState, recordApplied, saveEditState } from '../src/state-store.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { requestFingerprint } from '../src/idempotency.mjs';
import { createWorkspace, makeCommand, readStateFile } from './helpers/workspace.mjs';
import { commandFor, ledgerEntryFor, resultFor, writeLedger } from './helpers/r1-fixtures.mjs';

function coframeDir(root, projectId) {
  return path.join(root, 'projects', projectId, 'coframe');
}

function sidecarPath(root, projectId) {
  return path.join(coframeDir(root, projectId), 'edit-state.json');
}

function ledgerPath(root, projectId) {
  return path.join(coframeDir(root, projectId), 'idempotency.jsonl');
}

function oplogPath(root, projectId) {
  return path.join(coframeDir(root, projectId), 'oplog.jsonl');
}

/** A structurally valid v2 sidecar that claims one applied command at revision 1. */
function seedSidecarHistory(root, projectId, project, { command, entry, revision = 1, flags = {} }) {
  const hash = authoritativeEditStateHash(project);
  const state = {
    schemaVersion: STATE_SCHEMA_VERSION,
    projectId,
    revision,
    hashVersion: EDIT_STATE_HASH_VERSION,
    authoritativeHash: hash,
    timelineHash: hash,
    initializedAt: '2026-12-10T00:00:00.000Z',
    updatedAt: '2026-12-10T00:00:00.000Z',
    lastCommandId: command?.commandId ?? null,
    appliedCommands: entry ? [entry] : [],
    externalChangeCount: 0,
    recoveryUnverified: false,
    legacyHistoryUnverifiable: false,
    migrationConflict: false,
    recoveryConflict: false,
    ...flags,
  };
  fs.mkdirSync(coframeDir(root, projectId), { recursive: true });
  fs.writeFileSync(sidecarPath(root, projectId), JSON.stringify(state, null, 2));
  return { state, hash };
}

/**
 * The stored fingerprint is always computed from the VALIDATED command, exactly
 * like the executor does. Building history from the raw envelope would produce a
 * different digest because validation materialises default fields.
 */
function validated(raw) {
  const result = validateCommand(raw);
  assert.equal(result.ok, true, `fixture command is invalid: ${result.code} ${result.message}`);
  return result.command;
}

function buildHistory(projectId, overrides = {}) {
  const command = validated(
    commandFor(projectId, {
      commandId: 'cmd-a01-1',
      idempotencyKey: 'idem-a01-1',
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
      ...overrides,
    }),
  );
  const result = resultFor(command, { revisionBefore: 0, revisionAfter: 1, txnId: 'txn-a01-1' });
  return { command, result, entry: ledgerEntryFor(command, result, 'txn-a01-1') };
}

function newCommand(projectId) {
  return validated(
    commandFor(projectId, {
      commandId: 'cmd-a01-new',
      idempotencyKey: 'idem-a01-new',
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 90, sourceInFrame: 60, sourceOutFrame: 120 },
      expectedRevision: 1,
    }),
  );
}

function executorWithSpy(root) {
  const calls = [];
  const executor = new EditCommandExecutor({
    workspaceRoot: root,
    freecutRoot: 'unused',
    bridge: {
      async apply(input) {
        calls.push(input);
        throw new Error('the bridge must never be called for a known or blocked command');
      },
    },
    lock: { waitMs: 0 },
  });
  return { executor, calls };
}

function assertNeverNewSucceeded(result, calls) {
  assert.equal(calls.length, 0, 'the FreeCut bridge must not be called');
  if (result?.schemaVersion === 'coframe.edit-result-replay/v1') {
    assert.equal(result.replay.idempotentReplay, true);
    return;
  }
  assert.equal(result.status, 'rejected', `expected a replay or a rejection, got ${JSON.stringify(result)}`);
  assert.ok(
    ['RECOVERY_REQUIRED', 'OWNER_REVIEW_REQUIRED', 'IDEMPOTENCY_HISTORY_UNVERIFIABLE', 'RECOVERY_CONFLICT'].includes(
      result.code,
    ),
    `unexpected rejection code ${result.code}`,
  );
}

test('a missing ledger never turns a recorded command into a new edit', async () => {
  const { root, projectId, project } = createWorkspace();
  const { command, entry } = buildHistory(projectId);
  seedSidecarHistory(root, projectId, project, { command, entry });
  assert.equal(fs.existsSync(ledgerPath(root, projectId)), false);

  const { executor, calls } = executorWithSpy(root);
  const result = await executor.execute({ ...command, expectedRevision: 1 });
  assertNeverNewSucceeded(result, calls);

  const state = readStateFile(root, projectId);
  assert.equal(state.recoveryUnverified, true, 'an incomplete history source must gate new writes');
  assert.ok(fs.existsSync(ledgerPath(root, projectId)), 'the recoverable record must be restored, not dropped');
});

test('a valid but empty ledger file never turns a recorded command into a new edit', async () => {
  const { root, projectId, project } = createWorkspace();
  const { command, entry } = buildHistory(projectId);
  seedSidecarHistory(root, projectId, project, { command, entry });
  fs.writeFileSync(ledgerPath(root, projectId), '');

  const { executor, calls } = executorWithSpy(root);
  const result = await executor.execute({ ...command, expectedRevision: 1 });
  assertNeverNewSucceeded(result, calls);
  assert.equal(readStateFile(root, projectId).recoveryUnverified, true);
});

test('a ledger missing only the claimed record is repaired instead of re-executed', async () => {
  const { root, projectId, project } = createWorkspace();
  const { command, entry } = buildHistory(projectId);
  seedSidecarHistory(root, projectId, project, { command, entry });

  // An unrelated, complete record exists; the claimed one does not.
  const other = buildHistory(projectId, { commandId: 'cmd-a01-other', idempotencyKey: 'idem-a01-other' });
  writeLedger(root, projectId, [other.entry]);

  const { executor, calls } = executorWithSpy(root);
  const result = await executor.execute({ ...command, expectedRevision: 1 });
  assertNeverNewSucceeded(result, calls);

  const lines = fs.readFileSync(ledgerPath(root, projectId), 'utf8').split('\n').filter((line) => line.trim());
  const ids = lines.map((line) => JSON.parse(line).commandId);
  assert.deepEqual(ids, ['cmd-a01-other', 'cmd-a01-1'], 'the missing record must be appended, never replaced');
  assert.equal(readStateFile(root, projectId).recoveryUnverified, true);
});

test('a ledger record with the same identity but a different request fingerprint fails closed', async () => {
  const { root, projectId, project } = createWorkspace();
  const { command, entry } = buildHistory(projectId);
  seedSidecarHistory(root, projectId, project, { command, entry });

  const otherContent = validated(
    commandFor(projectId, {
      commandId: 'cmd-a01-1',
      idempotencyKey: 'idem-a01-1',
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 10, sourceInFrame: 0, sourceOutFrame: 30 },
    }),
  );
  const conflicting = { ...entry, fingerprint: requestFingerprint(otherContent) };
  assert.notEqual(conflicting.fingerprint, entry.fingerprint, 'fixture must really diverge');
  writeLedger(root, projectId, [conflicting]);
  const ledgerBefore = fs.readFileSync(ledgerPath(root, projectId));

  const { executor, calls } = executorWithSpy(root);
  const result = await executor.execute(newCommand(projectId));
  assert.equal(calls.length, 0);
  assert.equal(result.status, 'rejected');
  assert.ok(
    ['OWNER_REVIEW_REQUIRED', 'RECOVERY_REQUIRED', 'IDEMPOTENCY_HISTORY_UNVERIFIABLE'].includes(result.code),
    result.code,
  );
  assert.ok(fs.readFileSync(ledgerPath(root, projectId)).equals(ledgerBefore), 'the ledger must not be rewritten');
  const state = readStateFile(root, projectId);
  assert.ok(
    state.recoveryConflict === true || state.recoveryUnverified === true,
    'a content conflict must gate writes',
  );
});

test('new commands are blocked while the history source is incomplete', async () => {
  const { root, projectId, project } = createWorkspace();
  const { command, entry } = buildHistory(projectId);
  seedSidecarHistory(root, projectId, project, { command, entry });

  const { executor, calls } = executorWithSpy(root);
  const blocked = await executor.execute(newCommand(projectId));
  assert.equal(blocked.status, 'rejected');
  assert.ok(['RECOVERY_REQUIRED', 'OWNER_REVIEW_REQUIRED'].includes(blocked.code), blocked.code);
  assert.equal(calls.length, 0);
});

test('a sidecar claiming history with no ledger and no op log still blocks new writes', async () => {
  const { root, projectId, project } = createWorkspace();
  const { command, entry } = buildHistory(projectId);
  seedSidecarHistory(root, projectId, project, { command, entry });
  assert.equal(fs.existsSync(ledgerPath(root, projectId)), false);
  assert.equal(fs.existsSync(oplogPath(root, projectId)), false);

  const { executor, calls } = executorWithSpy(root);
  const result = await executor.execute(newCommand(projectId));
  assert.equal(result.status, 'rejected');
  assert.equal(calls.length, 0);
  assert.equal(readStateFile(root, projectId).recoveryUnverified, true);
});

test('a fully consistent sidecar, ledger and op log still allows a new command', async () => {
  const { root, projectId, project } = createWorkspace();
  const { state } = loadEditState(root, projectId, project, { reason: 'consistent-setup' });
  const hash = authoritativeEditStateHash(project);

  const applied = validated(
    commandFor(projectId, {
      commandId: 'cmd-a01-consistent',
      idempotencyKey: 'idem-a01-consistent',
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
    }),
  );
  const appliedResult = resultFor(applied, { revisionBefore: 0, revisionAfter: 1, txnId: 'txn-a01-consistent' });
  const entry = ledgerEntryFor(applied, appliedResult, 'txn-a01-consistent');

  const next = recordApplied(state, applied, appliedResult, {
    fingerprint: requestFingerprint(applied),
    txnId: 'txn-a01-consistent',
  });
  next.revision = 1;
  next.lastCommandId = applied.commandId;
  next.authoritativeHash = hash;
  next.timelineHash = hash;
  saveEditState(root, projectId, next);
  writeLedger(root, projectId, [entry]);
  appendOpLog(root, projectId, {
    type: 'command-applied',
    commandId: applied.commandId,
    idempotencyKey: applied.idempotencyKey,
    txnId: 'txn-a01-consistent',
    revisionBefore: 0,
    revisionAfter: 1,
    stateHash: hash,
    hashVersion: EDIT_STATE_HASH_VERSION,
    at: '2026-12-10T00:00:00.000Z',
  });

  const calls = [];
  const executor = new EditCommandExecutor({
    workspaceRoot: root,
    freecutRoot: 'unused',
    bridge: {
      async apply(input) {
        calls.push(input);
        throw new Error('bridge reached');
      },
    },
    lock: { waitMs: 0 },
  });

  const fresh = validated(
    makeCommand({
      projectId,
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
      expectedRevision: 1,
      commandId: 'cmd-a01-allowed',
      idempotencyKey: 'idem-a01-allowed',
    }),
  );
  const result = await executor.execute(fresh);
  assert.equal(calls.length, 1, `a consistent history must not gate new work (got ${result.code})`);

  const replay = await executor.execute(applied);
  assert.equal(replay.schemaVersion, 'coframe.edit-result-replay/v1');
  assert.equal(calls.length, 1, 'the replay must not reach the bridge a second time');
});
