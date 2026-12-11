import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { EditCommandExecutor } from '../src/executor.mjs';
import { acquireProjectLock, releaseProjectLock } from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { commandFor } from './helpers/r1-fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const EXECUTOR_MODULE = pathToFileURL(path.join(HERE, '..', 'src', 'executor.mjs')).href;

test('apply and recover both respect the same project lock', async () => {
  const { root, projectId } = createWorkspace();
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
  });

  const applied = await executor.execute(commandFor(projectId, { expectedRevision: 0 }));
  assert.equal(applied.status, 'rejected');
  assert.equal(applied.code, 'LOCK_UNAVAILABLE');
  assert.equal(calls.length, 0);

  await assert.rejects(() => executor.recover(projectId), (error) => error.code === 'LOCK_UNAVAILABLE');
  releaseProjectLock(root, projectId, held.token);
  const recovered = await executor.recover(projectId);
  assert.equal(recovered.revision, 0);
});

test('recover from an independent child process cannot bypass a held project lock', async () => {
  const { root, projectId } = createWorkspace();
  const held = await acquireProjectLock(root, projectId, { commandId: 'held-sync' });
  const script = [
    `import { EditCommandExecutor } from ${JSON.stringify(EXECUTOR_MODULE)};`,
    "const [root,projectId]=process.argv.slice(1);",
    "const executor=new EditCommandExecutor({workspaceRoot:root,freecutRoot:'unused',lock:{waitMs:0}});",
    "try{await executor.recover(projectId);console.log('RECOVERED');process.exit(0);}",
    "catch(error){console.log('REJECTED:'+error.code);process.exit(2);}",
  ].join('');
  const child = spawnSync(process.execPath, ['-e', script, root, projectId], { encoding: 'utf8' });
  assert.equal(child.status, 2);
  assert.equal(child.stdout.trim(), 'REJECTED:LOCK_UNAVAILABLE');
  releaseProjectLock(root, projectId, held.token);
});
