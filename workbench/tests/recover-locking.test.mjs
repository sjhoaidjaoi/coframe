/**
 * R00.2.5-T02-R2: recovery keeps the same project lock as `apply`, and the AI
 * entry cannot reach recovery at all.
 *
 * Recovery is now an owner-only write, so these tests construct a real owner
 * principal and mint a single-use grant for the live recovery plan, exactly like
 * `coframe-owner-console.mjs recover`.
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { EditCommandExecutor } from '../src/executor.mjs';
import { acquireProjectLock, releaseProjectLock } from '../src/journal.mjs';
import { createOwnerPrincipal, generateOwnerKey } from '../src/principal.mjs';
import { buildRecoveryPlan, createRecoveryGrant } from '../src/recovery-authorization.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { commandFor } from './helpers/r1-fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const moduleUrl = (name) => pathToFileURL(path.join(HERE, '..', 'src', name)).href;
const EXECUTOR_MODULE = moduleUrl('executor.mjs');

function ownerAuthority(root, projectId) {
  const owner = createOwnerPrincipal({ actor: 'owner-lock-test', key: generateOwnerKey() });
  const grant = () => createRecoveryGrant({ principal: owner, plan: buildRecoveryPlan(root, projectId) });
  return { owner, grant };
}

test('apply and recover both respect the same project lock', async () => {
  const { root, projectId } = createWorkspace();
  const { owner, grant } = ownerAuthority(root, projectId);
  const held = await acquireProjectLock(root, projectId, { commandId: 'held-by-test' });
  const calls = [];
  const executor = new EditCommandExecutor({
    workspaceRoot: root,
    freecutRoot: 'unused',
    bridge: {
      async apply(input) {
        calls.push(input);
      },
    },
    lock: { waitMs: 0 },
    principal: owner,
  });

  const applied = await executor.execute(commandFor(projectId, { expectedRevision: 0 }));
  assert.equal(applied.status, 'rejected');
  assert.equal(applied.code, 'LOCK_UNAVAILABLE');
  assert.equal(calls.length, 0);

  await assert.rejects(
    () => executor.recover(projectId, { authorization: grant() }),
    (error) => error.code === 'LOCK_UNAVAILABLE',
  );
  releaseProjectLock(root, projectId, held.token);
  const recovered = await executor.recover(projectId, { authorization: grant() });
  assert.equal(recovered.revision, 0);
});

test('the AI entry is refused before it can contend for the project lock', async () => {
  const { root, projectId } = createWorkspace();
  const ai = new EditCommandExecutor({ workspaceRoot: root, freecutRoot: 'unused', lock: { waitMs: 0 } });
  await assert.rejects(
    () => ai.recover(projectId),
    (error) => error.code === 'RECOVERY_REQUIRES_OWNER',
  );
});

test('recover from an independent child process cannot bypass a held project lock', async () => {
  const { root, projectId } = createWorkspace();
  const held = await acquireProjectLock(root, projectId, { commandId: 'held-sync' });
  const script = [
    `import { EditCommandExecutor } from ${JSON.stringify(EXECUTOR_MODULE)};`,
    `import { createOwnerPrincipal, generateOwnerKey } from ${JSON.stringify(moduleUrl('principal.mjs'))};`,
    `import { buildRecoveryPlan, createRecoveryGrant } from ${JSON.stringify(moduleUrl('recovery-authorization.mjs'))};`,
    "const [root,projectId]=process.argv.slice(1);",
    "const owner=createOwnerPrincipal({actor:'owner-child',key:generateOwnerKey()});",
    "const executor=new EditCommandExecutor({workspaceRoot:root,freecutRoot:'unused',lock:{waitMs:0},principal:owner});",
    'try{',
    '  const plan=buildRecoveryPlan(root,projectId);',
    '  const grant=createRecoveryGrant({principal:owner,plan});',
    '  await executor.recover(projectId,{authorization:grant});',
    "  console.log('RECOVERED');process.exit(0);",
    "}catch(error){console.log('REJECTED:'+error.code);process.exit(2);}",
  ].join('');
  const child = spawnSync(process.execPath, ['-e', script, root, projectId], { encoding: 'utf8' });
  assert.equal(child.status, 2);
  assert.equal(child.stdout.trim(), 'REJECTED:LOCK_UNAVAILABLE');
  releaseProjectLock(root, projectId, held.token);
});
