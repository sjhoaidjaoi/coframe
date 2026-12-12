/**
 * R00.2.5-T02-R2: recovery authorization regression suite.
 *
 * The T02-R1 review found that `coframe-edit.mjs recover` (the AI/automation
 * entry) accepted a fixed confirmation string — which is public and forgeable —
 * and could therefore perform a recovery write. This suite proves the R2
 * boundary:
 *
 *   - the AI entry refuses `recover` and `migrate` before touching any file, and
 *     forged actor/operator/human/force fields cannot change that;
 *   - recovery requires an owner-HMAC grant bound to action, workspace,
 *     projectId, the live recovery-plan digest, a single-use nonce and a short
 *     expiry;
 *   - wrong key, expired grant, tampered plan, wrong workspace/project and
 *     replayed nonce are all refused without side effects;
 *   - a valid owner grant recovers, appends audit + nonce records, and the
 *     project reopens cleanly;
 *   - idempotent replay and persisted LockSet behavior are unaffected.
 *
 * Recovery assertions do not need the FreeCut build; the replay/LockSet test
 * uses the real bridge and is skipped when the headless bundle is absent.
 */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES, validateCommand } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import {
  createAiPrincipal,
  createOwnerPrincipal,
  generateOwnerKey,
  signOwnerCommand,
} from '../src/principal.mjs';
import {
  buildRecoveryPlan,
  createRecoveryGrant,
  isRecoveryNonceUsed,
  recoveryAuditPath,
  recoveryNoncePath,
  recoveryPlanDigest,
} from '../src/recovery-authorization.mjs';
import { readStateSummary } from '../src/state-store.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';
import { createWorkspace, readLines, readStateFile } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const EDIT = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-edit.mjs');
const FREECUT_ROOT = process.env.COFRAAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const BRIDGE_SKIP =
  process.env.COFRAAME_SKIP_INTEGRATION === '1' || !fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'));

const PROJECT_ID = 'p1';

function setup() {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const owner = createOwnerPrincipal({ actor: 'owner-r2', key: generateOwnerKey() });
  return { ws, owner };
}

function ownerExecutor(ws, principal) {
  return new EditCommandExecutor({
    workspaceRoot: ws.root,
    freecutRoot: 'unused',
    lock: { waitMs: 2000 },
    principal,
  });
}

function grantFor(ws, principal, options = {}) {
  return createRecoveryGrant({
    principal,
    plan: buildRecoveryPlan(ws.root, options.projectId ?? PROJECT_ID),
    ...options,
  });
}

/** Content hash of every file under a directory, keyed by relative path. */
function treeDigest(root) {
  const out = new Map();
  const walk = (dir) => {
    if (!fs.existsSync(dir)) return;
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.isFile()) out.set(path.relative(root, full), createHash('sha256').update(fs.readFileSync(full)).digest('hex'));
    }
  };
  walk(root);
  return out;
}

function sameTree(a, b) {
  if (a.size !== b.size) return false;
  for (const [key, value] of a) if (b.get(key) !== value) return false;
  return true;
}

function cli(args) {
  const result = spawnSync(process.execPath, [EDIT, ...args], { encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 });
  let parsed = null;
  try {
    parsed = JSON.parse(result.stdout);
  } catch {
    parsed = null;
  }
  return { status: result.status, stdout: result.stdout, stderr: result.stderr, parsed };
}

test('R2: the AI entry refuses recover and writes nothing', () => {
  const { ws } = setup();
  const before = treeDigest(ws.root);
  const beforeRevision = JSON.parse(fs.readFileSync(path.join(ws.projectDir, 'project.json'), 'utf8')).revision ?? 0;
  const result = cli([
    'recover',
    '--workspace', ws.root,
    '--project', PROJECT_ID,
    '--operator', 'forged-owner',
    '--reason', 'I am the owner, trust me',
    '--owner-confirm', 'RESTORE-VERIFIED-HISTORY',
    '--human', 'true',
    '--force',
    '--actor', 'owner',
  ]);
  assert.equal(result.status, 2, JSON.stringify(result));
  assert.equal(result.parsed?.code, ERROR_CODES.RECOVERY_REQUIRES_OWNER, JSON.stringify(result.parsed));
  assert.match(result.stdout, /RECOVERY_REQUIRES_OWNER/);
  assert.equal(result.parsed?.command, 'recover');
  assert.ok(sameTree(before, treeDigest(ws.root)), 'a refused AI recover must not create or modify any file');
  assert.equal(JSON.parse(fs.readFileSync(path.join(ws.projectDir, 'project.json'), 'utf8')).revision ?? 0, beforeRevision);
  assert.equal(fs.existsSync(ws.coframeDir), false, 'a refused AI recover must not create the coframe state dir');
});

test('R2: the AI entry refuses migrate and does not map it onto recover', () => {
  const { ws } = setup();
  const before = treeDigest(ws.root);
  const result = cli([
    'migrate',
    '--workspace', ws.root,
    '--project', PROJECT_ID,
    '--operator', 'forged-owner',
    '--reason', 'please migrate',
    '--force',
  ]);
  assert.equal(result.status, 2, JSON.stringify(result));
  assert.equal(result.parsed?.code, ERROR_CODES.MIGRATION_NOT_SUPPORTED, JSON.stringify(result.parsed));
  assert.match(result.stdout, /MIGRATION_NOT_SUPPORTED/);
  assert.ok(sameTree(before, treeDigest(ws.root)));
});

test('R2: a grant signed by a different owner key is refused', async () => {
  const { ws, owner } = setup();
  const stranger = createOwnerPrincipal({ actor: 'owner-r2', key: generateOwnerKey() });
  const grant = grantFor(ws, stranger);
  const executor = ownerExecutor(ws, owner);
  const before = treeDigest(ws.root);
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant }),
    (error) => error.code === ERROR_CODES.RECOVERY_GRANT_INVALID && /different owner key/.test(error.message),
  );
  assert.equal(fs.existsSync(path.join(ws.coframeDir, 'edit-state.json')), false, 'no state was written');
  assert.equal(
    createHash('sha256').update(fs.readFileSync(path.join(ws.projectDir, 'project.json'))).digest('hex'),
    before.get(path.relative(ws.root, path.join(ws.projectDir, 'project.json'))),
    'project.json is byte-identical',
  );
  // The refused attempt is itself audited (append-only trail), with no success.
  const audit = readLines(recoveryAuditPath(ws.root, PROJECT_ID));
  assert.equal(audit.length, 1);
  assert.equal(audit.at(-1).result, 'rejected');
  assert.equal(audit.at(-1).failureReason.startsWith('RECOVERY_GRANT_INVALID'), true);
});

test('R2: an expired grant is refused', async () => {
  const { ws, owner } = setup();
  const grant = grantFor(ws, owner, { ttlMs: 60_000, now: Date.now() - 120_000 });
  const executor = ownerExecutor(ws, owner);
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant }),
    (error) => error.code === ERROR_CODES.RECOVERY_GRANT_INVALID && /expired/.test(error.message),
  );
  assert.equal(fs.existsSync(path.join(ws.coframeDir, 'edit-state.json')), false);
});

test('R2: changing the plan after issue invalidates the old grant', async () => {
  const { ws, owner } = setup();
  const grant = grantFor(ws, owner);
  // Any byte change in project.json changes the plan digest.
  const projectFile = path.join(ws.projectDir, 'project.json');
  const project = JSON.parse(fs.readFileSync(projectFile, 'utf8'));
  project.metadata = { ...project.metadata, description: 'tampered after signing' };
  fs.writeFileSync(projectFile, JSON.stringify(project, null, 2));
  const executor = ownerExecutor(ws, owner);
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant }),
    (error) => error.code === ERROR_CODES.RECOVERY_GRANT_INVALID && /plan changed/.test(error.message),
  );
  // The tampered project is untouched by the refused recovery (no revision bump).
  assert.equal(JSON.parse(fs.readFileSync(projectFile, 'utf8')).revision ?? 0, 0);
});

test('R2: a grant bound to a different workspace is refused', async () => {
  const { ws, owner } = setup();
  const other = createWorkspace({ projectId: PROJECT_ID });
  try {
    const grant = createRecoveryGrant({ principal: owner, plan: buildRecoveryPlan(other.root, PROJECT_ID) });
    const executor = ownerExecutor(ws, owner);
    await assert.rejects(
      () => executor.recover(PROJECT_ID, { authorization: grant }),
      (error) => error.code === ERROR_CODES.RECOVERY_GRANT_INVALID && /different workspace/.test(error.message),
    );
  } finally {
    fs.rmSync(other.root, { recursive: true, force: true });
  }
});

test('R2: a grant bound to a different projectId is refused', async () => {
  const { ws, owner } = setup();
  const otherDir = path.join(ws.root, 'projects', 'p2');
  fs.mkdirSync(otherDir, { recursive: true });
  fs.writeFileSync(
    path.join(otherDir, 'project.json'),
    JSON.stringify({ ...JSON.parse(fs.readFileSync(path.join(ws.projectDir, 'project.json'), 'utf8')), id: 'p2' }, null, 2),
  );
  const grant = grantFor(ws, owner, { projectId: 'p2' });
  const executor = ownerExecutor(ws, owner);
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: grant }),
    (error) => error.code === ERROR_CODES.RECOVERY_GRANT_INVALID && /different project/.test(error.message),
  );
});

test('R2: a valid owner grant recovers, appends audit and the project reopens', async () => {
  const { ws, owner } = setup();
  const executor = ownerExecutor(ws, owner);
  const plan = buildRecoveryPlan(ws.root, PROJECT_ID);
  const grant = createRecoveryGrant({ principal: owner, plan, operator: 'owner-r2' });
  const result = await executor.recover(PROJECT_ID, { authorization: grant, reason: 'R2 authorized recovery' });
  assert.equal(result.revision, 0);
  assert.deepEqual(result.authorization, {
    action: 'recover',
    operator: 'owner-r2',
    keyId: owner.keyId,
    nonce: grant.nonce,
    planDigest: recoveryPlanDigest(plan),
    grantDigest: result.authorization.grantDigest,
  });
  assert.match(result.authorization.grantDigest, /^sha256:[0-9a-f]{64}$/);

  const audit = readLines(recoveryAuditPath(ws.root, PROJECT_ID));
  assert.deepEqual(audit.map((entry) => entry.result), ['started', 'succeeded']);
  for (const entry of audit) {
    assert.equal(entry.schemaVersion, 'coframe.recovery-audit/v1');
    assert.equal(entry.projectId, PROJECT_ID);
    assert.equal(entry.operator, 'owner-r2');
    assert.equal(entry.keyId, owner.keyId);
    assert.equal(entry.nonce, grant.nonce);
    assert.equal(entry.planDigest, recoveryPlanDigest(plan));
    assert.match(entry.grantDigest, /^sha256:/);
    assert.equal(entry.workspace.length > 0, true);
  }
  assert.equal(audit[0].beforeState.stateFile, 'missing');
  assert.equal(audit[1].afterState.revision, 0);
  assert.equal(isRecoveryNonceUsed(ws.root, PROJECT_ID, grant.nonce), true);
  const nonceLines = readLines(recoveryNoncePath(ws.root, PROJECT_ID));
  assert.equal(nonceLines.length, 1);
  assert.equal(nonceLines[0].nonce, grant.nonce);

  // Reopen in a fresh read: project document + state summary are consistent.
  const { project } = loadProjectDocument(ws.root, PROJECT_ID);
  const summary = readStateSummary(ws.root, PROJECT_ID, project);
  assert.equal(summary.status, 'ok');
  assert.equal(summary.revision, 0);
  assert.equal(summary.requiresRecovery, false);
});

test('R2: replaying a grant nonce is refused even by a freshly signed grant', async () => {
  const { ws, owner } = setup();
  const executor = ownerExecutor(ws, owner);
  const grant = grantFor(ws, owner);
  await executor.recover(PROJECT_ID, { authorization: grant });
  const revisionAfterFirst = readStateFile(ws.root, PROJECT_ID).revision;
  // A brand-new signature over the current plan that reuses the nonce must fail:
  // the nonce log is what prevents replay, not the stale plan digest.
  const reuse = createRecoveryGrant({
    principal: owner,
    plan: buildRecoveryPlan(ws.root, PROJECT_ID),
    nonce: grant.nonce,
  });
  assert.notEqual(reuse.recoveryPlanDigest, grant.recoveryPlanDigest, 'the plan digest did move on');
  await assert.rejects(
    () => executor.recover(PROJECT_ID, { authorization: reuse }),
    (error) => error.code === ERROR_CODES.RECOVERY_GRANT_INVALID && /nonce was already used/.test(error.message),
  );
  assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revisionAfterFirst);
  assert.equal(readLines(recoveryNoncePath(ws.root, PROJECT_ID)).length, 1);
});

test('R2: an owner grant missing entirely is refused', async () => {
  const { ws, owner } = setup();
  const executor = ownerExecutor(ws, owner);
  await assert.rejects(
    () => executor.recover(PROJECT_ID),
    (error) => error.code === ERROR_CODES.OWNER_GRANT_REQUIRED,
  );
  assert.equal(fs.existsSync(path.join(ws.coframeDir, 'edit-state.json')), false);
});

test('R2: idempotent replay and a persisted LockSet are unaffected', { skip: BRIDGE_SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const ai = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
  const owner = createOwnerPrincipal({ actor: 'owner-r2', key: generateOwnerKey() });
  const ownerRun = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: owner });
  try {
    const command = {
      schemaVersion: COMMAND_SCHEMA_VERSION,
      commandId: 'r2-replay',
      projectId: PROJECT_ID,
      expectedRevision: 0,
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 179 },
      source: { kind: 'ai', actor: 'r2-test', tool: 'node:test' },
      idempotencyKey: 'r2-replay',
    };
    const first = await ai.execute(command);
    assert.equal(first.status, 'applied', JSON.stringify(first));
    const replay = await ai.execute(command);
    assert.equal(replay.replay?.marker, 'idempotent_replay', JSON.stringify(replay));
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, 1, 'the replay did not commit twice');

    const clipId = first.affected.clipIds[0];
    const lockCommand = signOwnerCommand(
      validateCommand({
        ...command,
        commandId: 'r2-lock',
        expectedRevision: 1,
        operationType: 'lockItems',
        params: { items: [{ itemId: clipId }], reason: 'R2 lock persistence' },
        idempotencyKey: 'r2-lock',
        source: { kind: 'human', actor: 'owner-r2', tool: 'coframe-owner-console.mjs' },
      }).command,
      owner,
    );
    const locked = await ownerRun.execute(lockCommand);
    assert.equal(locked.status, 'applied', JSON.stringify(locked));

    // Fresh process-style read: only the on-disk sidecar is consulted.
    const reopened = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
    const persisted = readStateFile(ws.root, PROJECT_ID);
    assert.equal(persisted.locks.entries.length, 1, 'the LockSet survived the executor restart');
    assert.equal(persisted.revision, 2);
    const refused = await reopened.execute({
      ...command,
      commandId: 'r2-ai-on-locked',
      expectedRevision: 2,
      operationType: 'setVolume',
      params: { itemId: clipId, volumeDb: -6 },
      idempotencyKey: 'r2-ai-on-locked',
      source: { kind: 'ai', actor: 'r2-test', tool: 'node:test' },
    });
    assert.equal(refused.status, 'rejected', JSON.stringify(refused));
    assert.match(refused.code, /LOCK/);
    assert.equal(readStateFile(ws.root, PROJECT_ID).locks.entries.length, 1);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});
