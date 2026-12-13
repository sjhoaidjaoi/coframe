/**
 * R00.2.5-T02-R2.1 task A: the recovery plan must bind every input the recovery
 * path actually reads, and must refuse non-regular / linked inputs.
 *
 * These tests mutate real files after a grant is issued and assert that the
 * executor refuses the stale grant BEFORE any recovery write. They do not use a
 * mock plan: `buildRecoveryPlan` and `EditCommandExecutor.recover` run against a
 * real temporary workspace.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { EditCommandExecutor } from '../src/executor.mjs';
import { createOwnerPrincipal, generateOwnerKey } from '../src/principal.mjs';
import {
  buildRecoveryPlan,
  createRecoveryGrant,
  recoveryAuditPath,
  recoveryPlanDigest,
} from '../src/recovery-authorization.mjs';
import { createWorkspace, readLines } from './helpers/workspace.mjs';

const PROJECT_ID = 'p1';

function setup() {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const owner = createOwnerPrincipal({ actor: 'owner-r2.1', key: generateOwnerKey() });
  const executor = new EditCommandExecutor({
    workspaceRoot: ws.root,
    freecutRoot: 'unused',
    lock: { waitMs: 2000 },
    principal: owner,
  });
  const grant = (options = {}) =>
    createRecoveryGrant({
      principal: owner,
      plan: buildRecoveryPlan(ws.root, PROJECT_ID),
      ...options,
    });
  return { ws, owner, executor, grant };
}

function coframeFile(ws, name) {
  return path.join(ws.coframeDir, name);
}

function writeCoframeFile(ws, name, content) {
  fs.mkdirSync(ws.coframeDir, { recursive: true });
  fs.writeFileSync(coframeFile(ws, name), content);
}

function assertNoRecoveryWrite(ws) {
  assert.equal(fs.existsSync(coframeFile(ws, 'edit-state.json')), false, 'no edit-state may be created');
  assert.equal(fs.existsSync(coframeFile(ws, 'oplog.jsonl')), false, 'no op log may be created');
}

const staleGrant = (error) =>
  error?.code === 'RECOVERY_GRANT_INVALID' && /plan|changed|mismatch/i.test(error.message);

test('A01: changing legacy-migration-pending.json invalidates an issued grant', async () => {
  const { ws, executor, grant } = setup();
  writeCoframeFile(ws, 'legacy-migration-pending.json', JSON.stringify({ schemaVersion: 'coframe.legacy-migration/v1', migrationId: 'm1' }));
  const stale = grant();
  writeCoframeFile(ws, 'legacy-migration-pending.json', JSON.stringify({ schemaVersion: 'coframe.legacy-migration/v1', migrationId: 'm2' }));
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A02: changing legacy-migration-report.json invalidates an issued grant', async () => {
  const { ws, executor, grant } = setup();
  writeCoframeFile(ws, 'legacy-migration-report.json', JSON.stringify({ path: 'a', entries: [] }));
  const stale = grant();
  writeCoframeFile(ws, 'legacy-migration-report.json', JSON.stringify({ path: 'b', entries: [] }));
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A03: changing a legacy backup invalidates an issued grant', async () => {
  const { ws, executor, grant } = setup();
  const backups = coframeFile(ws, 'legacy-backups');
  fs.mkdirSync(backups, { recursive: true });
  fs.writeFileSync(path.join(backups, 'edit-state.v1.1.aaaaaaaa.json'), '{"revision":1}');
  const stale = grant();
  fs.writeFileSync(path.join(backups, 'edit-state.v1.1.aaaaaaaa.json'), '{"revision":2}');
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A04: a key input that disappears invalidates an issued grant', async () => {
  const { ws, executor, grant } = setup();
  const journal = coframeFile(ws, 'journal');
  fs.mkdirSync(journal, { recursive: true });
  fs.writeFileSync(path.join(journal, 'j1.json'), '{"schemaVersion":"coframe.journal/v1"}');
  const stale = grant();
  fs.rmSync(path.join(journal, 'j1.json'));
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A05: a key input that appears invalidates an issued grant', async () => {
  const { ws, executor, grant } = setup();
  const stale = grant();
  const journal = coframeFile(ws, 'journal');
  fs.mkdirSync(journal, { recursive: true });
  fs.writeFileSync(path.join(journal, 'j1.json'), '{"schemaVersion":"coframe.journal/v1"}');
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A06: adding or removing a journal file invalidates an issued grant', async () => {
  const { ws, executor, grant } = setup();
  const journal = coframeFile(ws, 'journal');
  fs.mkdirSync(journal, { recursive: true });
  fs.writeFileSync(path.join(journal, 'a.json'), '{}');
  fs.writeFileSync(path.join(journal, 'b.json'), '{}');
  const stale = grant();
  fs.writeFileSync(path.join(journal, 'c.json'), '{}');
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A07: directory listing and digest are deterministic across creation order', () => {
  const first = setup().ws;
  const second = setup().ws;
  for (const [ws, names] of [
    [first, ['b.json', 'a.json']],
    [second, ['a.json', 'b.json']],
  ]) {
    const journal = coframeFile(ws, 'journal');
    fs.mkdirSync(journal, { recursive: true });
    for (const name of names) fs.writeFileSync(path.join(journal, name), '{"same":true}');
    fs.mkdirSync(coframeFile(ws, 'legacy-backups'), { recursive: true });
  }
  const planA = buildRecoveryPlan(first.root, PROJECT_ID);
  const planB = buildRecoveryPlan(second.root, PROJECT_ID);
  assert.deepEqual(
    planA.journals.map((entry) => entry.file),
    ['projects/p1/coframe/journal/a.json', 'projects/p1/coframe/journal/b.json'],
  );
  assert.deepEqual(planA.journals, planB.journals);
  const digest = recoveryPlanDigest(planA);
  // Re-reading the same bytes in a different timestamp/order must not change it.
  fs.utimesSync(path.join(first.coframeDir, 'journal', 'a.json'), new Date(), new Date());
  assert.equal(recoveryPlanDigest(buildRecoveryPlan(first.root, PROJECT_ID)), digest);
});

test('A08: a symlinked key input is refused', (t) => {
  const { ws } = setup();
  const journal = coframeFile(ws, 'journal');
  fs.mkdirSync(journal, { recursive: true });
  const outside = path.join(ws.root, 'outside.json');
  fs.writeFileSync(outside, '{}');
  try {
    fs.symlinkSync(outside, path.join(journal, 'linked.json'), 'file');
  } catch (error) {
    if (error.code === 'EPERM' || error.code === 'EACCES') {
      t.skip('creating a file symlink requires Windows Developer Mode/privilege');
      return;
    }
    throw error;
  }
  assert.throws(
    () => buildRecoveryPlan(ws.root, PROJECT_ID),
    (error) => error.code === 'RECOVERY_PLAN_UNSAFE',
  );
});

test('A09: a non-regular key input is refused', () => {
  const { ws } = setup();
  const journal = coframeFile(ws, 'journal');
  fs.mkdirSync(path.join(journal, 'dir.json'), { recursive: true });
  assert.throws(
    () => buildRecoveryPlan(ws.root, PROJECT_ID),
    (error) => error.code === 'RECOVERY_PLAN_UNSAFE',
  );
});

test('A10: a normal owner grant still recovers', async () => {
  const { ws, executor, grant } = setup();
  const result = await executor.recover(PROJECT_ID, { authorization: grant() });
  assert.equal(result.status, 'recovered');
  assert.equal(result.revision, 0);
  assert.equal(result.authorization.auditComplete, undefined);
  const audit = readLines(recoveryAuditPath(ws.root, PROJECT_ID));
  assert.deepEqual(audit.map((entry) => entry.result), ['started', 'succeeded']);
});

test('A11: changing project.json after issue performs no recovery write', async () => {
  const { ws, executor, grant } = setup();
  const stale = grant();
  const projectFile = path.join(ws.projectDir, 'project.json');
  const project = JSON.parse(fs.readFileSync(projectFile, 'utf8'));
  fs.writeFileSync(projectFile, JSON.stringify({ ...project, name: 'mutated after grant' }, null, 2));
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  assertNoRecoveryWrite(ws);
});

test('A12: an old grant cannot be reused after the plan changes and a new grant exists', async () => {
  const { ws, executor, grant } = setup();
  await executor.recover(PROJECT_ID, { authorization: grant() });
  const stale = grant();
  const projectFile = path.join(ws.projectDir, 'project.json');
  const project = JSON.parse(fs.readFileSync(projectFile, 'utf8'));
  fs.writeFileSync(projectFile, JSON.stringify({ ...project, name: 'changed before the fresh grant' }, null, 2));
  const fresh = grant();
  await assert.rejects(() => executor.recover(PROJECT_ID, { authorization: stale }), staleGrant);
  const result = await executor.recover(PROJECT_ID, { authorization: fresh });
  assert.equal(result.status, 'recovered');
});
