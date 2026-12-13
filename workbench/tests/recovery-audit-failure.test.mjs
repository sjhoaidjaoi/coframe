/**
 * R00.2.5-T02-R2.1 task B: recovery audit persistence is fail-closed.
 *
 * A missing "started" record stops the recovery before reconcile/load; a failed
 * recovery tries to persist "failed"; a completed recovery whose "succeeded"
 * record cannot be written is reported as RECOVERY_COMPLETED_AUDIT_INCOMPLETE,
 * never as plain success.
 *
 * Faults are real filesystem faults (a directory where the audit file belongs)
 * or the executor's controlled fault hook for the post-write success window.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { EditCommandExecutor } from '../src/executor.mjs';
import { createOwnerPrincipal, generateOwnerKey } from '../src/principal.mjs';
import {
  buildRecoveryPlan,
  consumeRecoveryNonce,
  createRecoveryGrant,
  isRecoveryNonceUsed,
  recoveryAuditPath,
  recoveryNoncePath,
} from '../src/recovery-authorization.mjs';
import { createWorkspace, readLines } from './helpers/workspace.mjs';

const PROJECT_ID = 'p1';

function setup({ faultHook = null } = {}) {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const owner = createOwnerPrincipal({ actor: 'owner-r2.1', key: generateOwnerKey() });
  const executor = new EditCommandExecutor({
    workspaceRoot: ws.root,
    freecutRoot: 'unused',
    lock: { waitMs: 2000 },
    principal: owner,
    faultHook,
  });
  const grant = () =>
    createRecoveryGrant({
      principal: owner,
      plan: buildRecoveryPlan(ws.root, PROJECT_ID),
    });
  return { ws, owner, executor, grant };
}

function editedStatePath(ws) {
  return path.join(ws.coframeDir, 'edit-state.json');
}

function assertNoRecoveryWrite(ws) {
  assert.equal(fs.existsSync(editedStatePath(ws)), false, 'recovery must not initialize edit-state');
  assert.equal(fs.existsSync(path.join(ws.coframeDir, 'journal')), false, 'recovery must not create a journal');
  assert.equal(fs.existsSync(path.join(ws.coframeDir, 'oplog.jsonl')), false, 'recovery must not create an op log');
}

test('B01/B03: an unwritable audit target stops the recovery before any write', async () => {
  const { ws, executor, grant } = setup();
  fs.mkdirSync(recoveryAuditPath(ws.root, PROJECT_ID), { recursive: true });
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant() }),
    (error) => error.code === 'RECOVERY_AUDIT_FAILED' && error.details?.phase === 'started',
  );
  assertNoRecoveryWrite(ws);
  // The one-time nonce is already burned; losing a grant is the accepted cost.
  assert.equal(isRecoveryNonceUsed(ws.root, PROJECT_ID, readLines(recoveryNoncePath(ws.root, PROJECT_ID))[0].nonce), true);
});

test('B02: a failed "started" append never reaches reconcile/load', async () => {
  const points = [];
  const { ws, executor, grant } = setup({
    faultHook: (point) => {
      points.push(point);
      if (point === 'recovery-audit-started') throw new Error('injected started-audit failure');
    },
  });
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant() }),
    (error) => error.code === 'RECOVERY_AUDIT_FAILED' && error.details?.causeCode === 'Error',
  );
  assertNoRecoveryWrite(ws);
  assert.deepEqual(points, ['recovery-audit-started']);
});

test('B04: an unreadable nonce log refuses recovery without a write', async () => {
  const { ws, executor, grant } = setup();
  fs.mkdirSync(recoveryNoncePath(ws.root, PROJECT_ID), { recursive: true });
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant() }),
    (error) => error.code === 'RECOVERY_GRANT_INVALID',
  );
  assertNoRecoveryWrite(ws);
  assert.equal(readLines(recoveryAuditPath(ws.root, PROJECT_ID)).length, 0);
});

test('B05: a recovery execution failure persists a failed audit record', async () => {
  const { ws, executor, grant } = setup();
  fs.mkdirSync(path.join(ws.coframeDir, 'journal'), { recursive: true });
  fs.writeFileSync(path.join(ws.coframeDir, 'journal', 'bad.json'), '{not valid json');
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: grant() }), (error) => {
    assert.notEqual(error.code, 'RECOVERY_AUDIT_FAILED');
    return true;
  });
  const audit = readLines(recoveryAuditPath(ws.root, PROJECT_ID));
  assert.deepEqual(audit.map((entry) => entry.result), ['started', 'failed']);
  assert.match(audit[1].failureReason, /JOURNAL|JSON|journal/i);
});

test('B06: a completed recovery with a failed success audit is explicitly incomplete', async () => {
  const { ws, executor, grant } = setup({
    faultHook: (point) => {
      if (point === 'recovery-audit-succeeded') throw new Error('injected succeeded-audit failure');
    },
  });
  const result = await executor.recover(PROJECT_ID, { authorization: grant() });
  assert.equal(result.status, 'recovery-completed-audit-incomplete');
  assert.equal(result.code, 'RECOVERY_COMPLETED_AUDIT_INCOMPLETE');
  assert.equal(result.audit.persisted, false);
  assert.equal(result.audit.phase, 'succeeded');
  assert.equal(result.authorization.auditComplete, false);
  assert.equal(result.revision, 0);
  assert.equal(fs.existsSync(editedStatePath(ws)), true, 'the recovery itself did complete');
  assert.deepEqual(
    readLines(recoveryAuditPath(ws.root, PROJECT_ID)).map((entry) => entry.result),
    ['started'],
  );
});

test('B07: an audit failure is never converted into a successful result', async () => {
  const { executor, grant } = setup({
    faultHook: (point) => {
      if (point === 'recovery-audit-started') throw new Error('injected');
    },
  });
  let result = null;
  try {
    result = await executor.recover(PROJECT_ID, { authorization: grant() });
  } catch (error) {
    assert.equal(error.code, 'RECOVERY_AUDIT_FAILED');
  }
  assert.equal(result, null);
});

test('B08: consuming a nonce twice is refused', () => {
  const { ws, owner, grant } = setup();
  const value = grant();
  consumeRecoveryNonce(ws.root, PROJECT_ID, value);
  assert.equal(isRecoveryNonceUsed(ws.root, PROJECT_ID, value.nonce), true);
  assert.throws(
    () => consumeRecoveryNonce(ws.root, PROJECT_ID, value),
    (error) => error.code === 'RECOVERY_GRANT_INVALID',
  );
  assert.equal(readLines(recoveryNoncePath(ws.root, PROJECT_ID)).length, 1);
});

test('B09: the normal owner recovery still succeeds and records started/succeeded', async () => {
  const { ws, executor, grant } = setup();
  const result = await executor.recover(PROJECT_ID, { authorization: grant() });
  assert.equal(result.status, 'recovered');
  assert.deepEqual(
    readLines(recoveryAuditPath(ws.root, PROJECT_ID)).map((entry) => entry.result),
    ['started', 'succeeded'],
  );
});
