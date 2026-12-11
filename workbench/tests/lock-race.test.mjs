import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { acquireProjectLock, lockPath, releaseProjectLock } from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const JOURNAL_MODULE = pathToFileURL(path.join(HERE, '..', 'src', 'journal.mjs')).href;

function contenderScript() {
  return [
    "import fs from 'node:fs';",
    "import path from 'node:path';",
    `import { acquireProjectLock, releaseProjectLock } from ${JSON.stringify(JOURNAL_MODULE)};`,
    "const [root,projectId,holdMs,readyDir,label]=process.argv.slice(1);",
    "// Barrier: when a ready directory is supplied, both contenders announce",
    "// readiness and only start racing once both are up. Without it a slow",
    "// child boot can turn the race into a legal sequential acquisition.",
    "if(readyDir&&readyDir!=='-'){",
    " fs.mkdirSync(readyDir,{recursive:true});",
    " fs.writeFileSync(path.join(readyDir,label+'.ready'),'1');",
    " const started=Date.now();",
    " while(fs.readdirSync(readyDir).filter(n=>n.endsWith('.ready')).length<2){",
    "  if(Date.now()-started>10000){console.log('BARRIER_TIMEOUT');process.exit(4);}",
    "  await new Promise(r=>setTimeout(r,5));",
    " }",
    "}",
    "try{",
    "const lock=await acquireProjectLock(root,projectId,{commandId:'race',waitMs:0});",
    "const active=path.join(root,'projects',projectId,'coframe','active-owner');",
    "let activeHandle;",
    "try{activeHandle=fs.openSync(active,'wx');}catch(error){if(error.code==='EEXIST'){console.log('OVERLAP');process.exit(3);}throw error;}",
    "console.log('ACQUIRED');",
    "await new Promise(r=>setTimeout(r,Number(holdMs)));",
    "fs.closeSync(activeHandle);",
    "fs.unlinkSync(active);",
    "releaseProjectLock(root,projectId,lock.token);",
    "process.exit(0);",
    "}catch(error){",
    "console.log('REJECTED:'+error.code);",
    "process.exit(2);",
    "}",
  ].join('\n');
}

function runContender(root, projectId, holdMs = 25, readyDir = '-', label = 'solo') {
  return new Promise((resolve) => {
    const child = spawn(
      process.execPath,
      ['-e', contenderScript(), root, projectId, String(holdMs), readyDir, label],
      {
        stdio: ['ignore', 'pipe', 'pipe'],
      },
    );
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (chunk) => { stdout += chunk; });
    child.stderr.on('data', (chunk) => { stderr += chunk; });
    child.on('close', (status) => resolve({ status, stdout: stdout.trim(), stderr }));
  });
}

test('20+ independent processes never observe two owners', async () => {
  const { root, projectId } = createWorkspace();
  const results = await Promise.all(Array.from({ length: 24 }, () => runContender(root, projectId, 80)));
  const acquired = results.filter((entry) => entry.stdout === 'ACQUIRED');
  assert.ok(acquired.length >= 1, JSON.stringify(results));
  assert.equal(results.filter((entry) => entry.stdout === 'OVERLAP').length, 0, JSON.stringify(results));
  assert.equal(fs.existsSync(lockPath(root, projectId)), false);
});

test('two reclaimers cannot both move the same stale lock', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({
      token: 'dead',
      pid: 999_999,
      hostname: os.hostname(),
      acquiredAt: 1,
      expiresAt: 2,
    }),
  );
  // The two contenders synchronise on a readiness barrier so they genuinely
  // race over the same stale lock. Without it, a slow child boot lets the
  // second contender acquire legally after the first released, which is not a
  // race violation but used to fail the "exactly one ACQUIRED" assertion.
  const readyDir = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-lock-race-'));
  try {
    const results = await Promise.all([
      runContender(root, projectId, 150, readyDir, 'left'),
      runContender(root, projectId, 150, readyDir, 'right'),
    ]);
    assert.equal(results.filter((entry) => entry.stdout === 'ACQUIRED').length, 1, JSON.stringify(results));
    assert.equal(results.filter((entry) => entry.stdout === 'OVERLAP').length, 0, JSON.stringify(results));
  } finally {
    fs.rmSync(readyDir, { recursive: true, force: true });
  }
  const evidence = fs.readdirSync(path.dirname(file)).filter((name) => name.includes('lock.json.stale-'));
  assert.equal(evidence.length, 1);
  assert.equal(fs.existsSync(file), false);
});

test('a different hostname is never treated as a dead owner', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({
      token: 'remote',
      pid: 1,
      hostname: 'different-host',
      acquiredAt: 1,
      expiresAt: 2,
    }),
  );
  await assert.rejects(
    () => acquireProjectLock(root, projectId, { waitMs: 0 }),
    (error) => error.code === 'LOCK_OWNER_HOST_UNKNOWN',
  );
  assert.ok(fs.existsSync(file));
});

test('a recent malformed lock is preserved, while an expired one is quarantined', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, '{"partial":');
  await assert.rejects(
    () => acquireProjectLock(root, projectId, { waitMs: 0 }),
    (error) => error.code === 'LOCK_STATE_UNKNOWN',
  );
  assert.equal(fs.readFileSync(file, 'utf8'), '{"partial":');

  const old = new Date(Date.now() - 60_000);
  fs.utimesSync(file, old, old);
  const lock = await acquireProjectLock(root, projectId, { waitMs: 0 });
  assert.ok(lock.token);
  const quarantined = fs.readdirSync(path.dirname(file)).filter((name) => name.includes('.malformed.') && name.endsWith('.quarantine'));
  assert.equal(quarantined.length, 1);
  releaseProjectLock(root, projectId, lock.token);
});

test('lock payloads observed on disk are always complete JSON', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  for (let index = 0; index < 100; index += 1) {
    const lock = await acquireProjectLock(root, projectId, { commandId: `observe-${index}`, waitMs: 0 });
    const parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
    assert.equal(parsed.token, lock.token);
    assert.equal(typeof parsed.pid, 'number');
    assert.equal(typeof parsed.expiresAt, 'number');
    releaseProjectLock(root, projectId, lock.token);
  }
});
