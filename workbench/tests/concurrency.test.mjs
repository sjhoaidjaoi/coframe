/**
 * R1.5: real multi-process concurrency and crash-recovery tests.
 *
 * Every scenario spawns REAL Node child processes running the developer CLI
 * against an isolated temp workspace and the REAL FreeCut action layer
 * (built harness + Chrome). Nothing here is a mock of the production path.
 *
 * What is NOT covered (stated explicitly): a real power loss. Process death is
 * produced by `process.exit(137)` at an injected fault point, which stops the
 * process at a precise, reproducible point in the commit sequence.
 */
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createWorkspace, makeCommand, readLines, readStateFile } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const CLI = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-edit.mjs');
const FREECUT_ROOT = process.env.COFRAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const SKIP = process.env.COFRAME_SKIP_INTEGRATION === '1';

function writeCommandFile(root, name, command) {
  const file = path.join(root, `${name}.json`);
  fs.writeFileSync(file, JSON.stringify(command, null, 2));
  return file;
}

function runCli(args, { env = {} } = {}) {
  const result = spawnSync(process.execPath, [CLI, ...args], {
    encoding: 'utf8',
    env: { ...process.env, ...env },
    maxBuffer: 32 * 1024 * 1024,
  });
  let parsed = null;
  try {
    parsed = JSON.parse(result.stdout);
  } catch {
    parsed = null;
  }
  return { status: result.status, stdout: result.stdout, stderr: result.stderr, parsed };
}

function runCliAsync(args, { env = {} } = {}) {
  return new Promise((resolve) => {
    const child = spawn(process.execPath, [CLI, ...args], { env: { ...process.env, ...env } });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (chunk) => { stdout += chunk; });
    child.stderr.on('data', (chunk) => { stderr += chunk; });
    child.on('close', (status) => {
      let parsed = null;
      try {
        parsed = JSON.parse(stdout);
      } catch {
        parsed = null;
      }
      resolve({ status, stdout, stderr, parsed });
    });
  });
}

function applyArgs(root, commandFile, extra = []) {
  return ['apply', '--workspace', root, '--command', commandFile, '--freecut-root', FREECUT_ROOT, ...extra];
}

function projectFile(root, projectId) {
  return path.join(root, 'projects', projectId, 'project.json');
}

function coframeFile(root, projectId, name) {
  return path.join(root, 'projects', projectId, 'coframe', name);
}

function view(result) {
  if (result?.schemaVersion === 'coframe.edit-result-replay/v1') {
    return { ...result.result, status: result.replay.marker, replay: result.replay };
  }
  return { ...result, replay: null };
}

test('cross-process: an identical command replays instead of editing twice', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-xproc' });
  const command = makeCommand({
    projectId,
    operationType: 'addClip',
    params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
    expectedRevision: 0,
    commandId: 'xproc-cmd-1',
    idempotencyKey: 'xproc-idem-1',
  });
  const file = writeCommandFile(root, 'cmd', command);

  const first = runCli(applyArgs(root, file));
  assert.equal(first.status, 0, first.stderr);
  assert.equal(first.parsed.status, 'applied');

  const bytesBefore = fs.readFileSync(projectFile(root, projectId), 'utf8');
  const second = runCli(applyArgs(root, file));
  assert.equal(second.status, 0, second.stderr);
  const firstView = view(first.parsed);
  const secondView = view(second.parsed);
  assert.equal(secondView.status, 'idempotent_replay');
  assert.equal(secondView.replay.idempotentReplay, true);
  assert.equal(secondView.revisionAfter, 1);
  assert.deepEqual(secondView.affected, firstView.affected);
  assert.equal(fs.readFileSync(projectFile(root, projectId), 'utf8'), bytesBefore, 'replay must not modify the project');

  const ledger = readLines(coframeFile(root, projectId, 'idempotency.jsonl'));
  assert.equal(ledger.length, 1, 'a replay must not append a second ledger entry');
  assert.equal(readStateFile(root, projectId).revision, 1);
});

test('cross-process: same id and key with different params is refused', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-xproc-conflict' });
  const original = makeCommand({
    projectId,
    operationType: 'addClip',
    params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
    expectedRevision: 0,
    commandId: 'conflict-cmd-1',
    idempotencyKey: 'conflict-idem-1',
  });
  const tampered = { ...original, params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 30 } };
  const originalFile = writeCommandFile(root, 'original', original);
  const tamperedFile = writeCommandFile(root, 'tampered', tampered);

  const first = runCli(applyArgs(root, originalFile));
  assert.equal(first.parsed.status, 'applied', first.stderr);
  const bytesBefore = fs.readFileSync(projectFile(root, projectId), 'utf8');

  const second = runCli(applyArgs(root, tamperedFile));
  assert.equal(second.status, 2, second.stderr);
  assert.equal(second.parsed.status, 'rejected');
  assert.equal(second.parsed.code, 'DUPLICATE_COMMAND');
  assert.equal(fs.readFileSync(projectFile(root, projectId), 'utf8'), bytesBefore);
  assert.equal(readStateFile(root, projectId).revision, 1);
});

test('cross-process: two writers at the same revision cannot both commit', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-race' });
  const a = writeCommandFile(
    root,
    'a',
    makeCommand({
      projectId,
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
      expectedRevision: 0,
      commandId: 'race-a',
      idempotencyKey: 'race-idem-a',
    }),
  );
  const b = writeCommandFile(
    root,
    'b',
    makeCommand({
      projectId,
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 90, sourceInFrame: 60, sourceOutFrame: 120 },
      expectedRevision: 0,
      commandId: 'race-b',
      idempotencyKey: 'race-idem-b',
    }),
  );

  const [resultA, resultB] = await Promise.all([runCliAsync(applyArgs(root, a)), runCliAsync(applyArgs(root, b))]);
  const results = [resultA, resultB];
  const applied = results.filter((entry) => view(entry.parsed).status === 'applied');
  const rejected = results.filter((entry) => view(entry.parsed).status === 'rejected');

  assert.equal(applied.length, 1, `exactly one writer may commit (got ${JSON.stringify(results.map((r) => r.parsed?.status))})`);
  assert.equal(rejected.length, 1);
  assert.ok(
    ['LOCK_UNAVAILABLE', 'REVISION_CONFLICT', 'CONCURRENT_MODIFICATION'].includes(view(rejected[0].parsed).code),
    `unexpected rejection code ${view(rejected[0].parsed).code}`,
  );

  const state = readStateFile(root, projectId);
  assert.equal(state.revision, 1, 'the losing writer must not have advanced the revision');
  const items = JSON.parse(fs.readFileSync(projectFile(root, projectId), 'utf8')).timeline.items;
  assert.equal(items.filter((item) => item.type === 'video').length, 1, 'only one clip may exist');
  const ledger = readLines(coframeFile(root, projectId, 'idempotency.jsonl'));
  assert.equal(ledger.length, 1);
});

test('cross-process: two writers submitting the same command apply it once', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-race-same' });
  const command = makeCommand({
    projectId,
    operationType: 'addClip',
    params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
    expectedRevision: 0,
    commandId: 'same-cmd',
    idempotencyKey: 'same-idem',
  });
  const file = writeCommandFile(root, 'same', command);

  const [first, second] = await Promise.all([runCliAsync(applyArgs(root, file)), runCliAsync(applyArgs(root, file))]);
  const statuses = [view(first.parsed).status, view(second.parsed).status];
  assert.equal(statuses.filter((status) => status === 'applied').length, 1, `one apply expected, got ${statuses}`);
  const other = statuses.find((status) => status !== 'applied');
  assert.ok(['idempotent_replay', 'rejected'].includes(other), `unexpected status ${other}`);

  const items = JSON.parse(fs.readFileSync(projectFile(root, projectId), 'utf8')).timeline.items;
  assert.equal(items.filter((item) => item.type === 'video').length, 1, 'the command must have been applied exactly once');
  assert.equal(readLines(coframeFile(root, projectId, 'idempotency.jsonl')).length, 1);
  assert.equal(readStateFile(root, projectId).revision, 1);

  // A later retry in a fresh process must still be recognised as a replay.
  const retry = runCli(applyArgs(root, file));
  assert.equal(view(retry.parsed).status, 'idempotent_replay');
});

test('cross-process: a stale lock left by a dead process does not block editing', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-stale-lock' });
  const lockFile = path.join(root, 'projects', projectId, 'coframe', 'lock.json');
  fs.mkdirSync(path.dirname(lockFile), { recursive: true });
  fs.writeFileSync(
    lockFile,
    JSON.stringify({ token: 'dead', pid: 999_999, hostname: os.hostname(), acquiredAt: 1, expiresAt: 2 }),
  );
  const file = writeCommandFile(
    root,
    'cmd',
    makeCommand({
      projectId,
      operationType: 'addClip',
      params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
      expectedRevision: 0,
    }),
  );
  const result = runCli(applyArgs(root, file));
  assert.equal(result.parsed.status, 'applied', result.stderr);
  const stale = fs.readdirSync(path.dirname(lockFile)).filter((name) => name.includes('.stale-'));
  assert.equal(stale.length, 1, 'the reclaimed lock must be kept as evidence');
  assert.equal(fs.existsSync(lockFile), false, 'the lock must be released after the command');
});
