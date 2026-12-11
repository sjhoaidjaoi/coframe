/**
 * R00.2-R1 second independent review, defect C01.
 *
 * `createCompleteFileExclusive` used a hard link as its atomic create-if-absent
 * primitive and silently fell back to `renameSync` when the filesystem reported
 * EPERM/ENOTSUP/EXDEV. `rename` REPLACES an existing destination, so two writers
 * could both believe they own the lock: the loser's freshly created lock file was
 * silently destroyed by the winner's rename.
 *
 * The repair removes that downgrade. When no atomic exclusive-create primitive is
 * available the lock acquisition must fail closed and leave the other writer's
 * lock untouched.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { acquireProjectLock, lockPath, releaseProjectLock } from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';

function forceHardLinkUnavailable(code = 'EPERM') {
  const originalLink = fs.linkSync;
  const originalRename = fs.renameSync;
  fs.linkSync = function patchedLinkSync() {
    const error = new Error(`hard link is not available (${code})`);
    error.code = code;
    throw error;
  };
  return {
    originalLink,
    originalRename,
    restore() {
      fs.linkSync = originalLink;
      fs.renameSync = originalRename;
    },
  };
}

function readLockPayload(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

test('lock acquisition fails closed when the filesystem cannot hard-link', async () => {
  const { root, projectId } = createWorkspace();
  const patch = forceHardLinkUnavailable('EPERM');
  try {
    await assert.rejects(
      () => acquireProjectLock(root, projectId, { commandId: 'no-hardlink', waitMs: 0 }),
      (error) => error.code === 'LOCK_EXCLUSIVE_CREATE_UNSUPPORTED',
      'acquiring a lock without an atomic exclusive-create primitive must fail closed',
    );
  } finally {
    patch.restore();
  }
  assert.equal(fs.existsSync(lockPath(root, projectId)), false, 'no lock may be published');
  const leftovers = fs
    .readdirSync(path.dirname(lockPath(root, projectId)))
    .filter((name) => name.includes('.candidate-'));
  assert.deepEqual(leftovers, [], 'the candidate file must be cleaned up');
});

test('an existing lock is never overwritten when hard links are unavailable', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const competitor = {
    token: 'competitor-token',
    pid: process.pid,
    hostname: os.hostname(),
    acquiredAt: Date.now(),
    expiresAt: Date.now() + 60_000,
  };
  fs.writeFileSync(file, JSON.stringify(competitor));
  const before = fs.readFileSync(file);

  const patch = forceHardLinkUnavailable('ENOTSUP');
  try {
    await assert.rejects(() => acquireProjectLock(root, projectId, { waitMs: 0 }));
  } finally {
    patch.restore();
  }
  assert.ok(fs.readFileSync(file).equals(before), 'the competitor lock must stay byte-identical');
  assert.equal(readLockPayload(file).token, 'competitor-token');
});

test('a competing lock created inside the exclusive-create window is never replaced', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({
      token: 'windows-race-competitor',
      pid: process.pid,
      hostname: os.hostname(),
      acquiredAt: Date.now(),
      expiresAt: Date.now() + 60_000,
    }),
  );
  const before = fs.readFileSync(file);

  const patch = forceHardLinkUnavailable('EPERM');
  // If the implementation ever publishes the lock with a rename, flag it: a
  // rename would have replaced the competitor lock above.
  let injected = false;
  fs.renameSync = function patchedRenameSync(from, to, ...rest) {
    if (path.resolve(to) === path.resolve(file)) injected = true;
    return patch.originalRename(from, to, ...rest);
  };

  let acquired = null;
  try {
    acquired = await acquireProjectLock(root, projectId, { commandId: 'race-window', waitMs: 0 });
  } catch (error) {
    assert.ok(
      ['LOCK_EXCLUSIVE_CREATE_UNSUPPORTED', 'LOCK_UNAVAILABLE', 'LOCK_STATE_UNKNOWN'].includes(error.code),
      `unexpected error ${error.code}`,
    );
  } finally {
    patch.restore();
  }

  assert.equal(acquired, null, 'a lock that already exists must never be acquired by replacing it');
  assert.equal(
    injected,
    false,
    'the lock must never be published by rename: rename replaces a competing owner lock',
  );
  assert.ok(fs.readFileSync(file).equals(before), 'the competitor lock must stay byte-identical');
  assert.equal(readLockPayload(file).token, 'windows-race-competitor');
});

test('the normal atomic path still publishes a complete lock payload', async () => {
  const { root, projectId } = createWorkspace();
  const lock = await acquireProjectLock(root, projectId, { commandId: 'normal-path', waitMs: 0 });
  const payload = readLockPayload(lockPath(root, projectId));
  assert.equal(payload.token, lock.token);
  assert.equal(payload.commandId, 'normal-path');
  assert.equal(typeof payload.pid, 'number');
  releaseProjectLock(root, projectId, lock.token);
  assert.equal(fs.existsSync(lockPath(root, projectId)), false);
});

test('a live owner blocks a second acquisition and is never evicted', async () => {
  const { root, projectId } = createWorkspace();
  const held = await acquireProjectLock(root, projectId, { commandId: 'owner-a', waitMs: 0 });
  await assert.rejects(
    () => acquireProjectLock(root, projectId, { commandId: 'owner-b', waitMs: 0 }),
    (error) => error.code === 'LOCK_UNAVAILABLE',
  );
  assert.equal(readLockPayload(lockPath(root, projectId)).token, held.token);
  releaseProjectLock(root, projectId, held.token);
});

test('a stale lock from a dead local process is still reclaimed exactly once', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({ token: 'dead', pid: 999_999, hostname: os.hostname(), acquiredAt: 1, expiresAt: 2 }),
  );
  const lock = await acquireProjectLock(root, projectId, { commandId: 'reclaimer', waitMs: 0 });
  assert.ok(lock.token);
  const evidence = fs.readdirSync(path.dirname(file)).filter((name) => name.includes('lock.json.stale-'));
  assert.equal(evidence.length, 1, 'the reclaimed lock must be retained as evidence');
  assert.equal(readLockPayload(file).token, lock.token);
  releaseProjectLock(root, projectId, lock.token);
});

test('a lock owned by another hostname fails closed instead of being reclaimed', async () => {
  const { root, projectId } = createWorkspace();
  const file = lockPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({ token: 'remote', pid: 999_999, hostname: 'another-host', acquiredAt: 1, expiresAt: 2 }),
  );
  await assert.rejects(
    () => acquireProjectLock(root, projectId, { waitMs: 0 }),
    (error) => error.code === 'LOCK_OWNER_HOST_UNKNOWN',
  );
  assert.equal(readLockPayload(file).hostname, 'another-host');
});

test('release never deletes a lock owned by a different token', async () => {
  const { root, projectId } = createWorkspace();
  const held = await acquireProjectLock(root, projectId, { commandId: 'owner', waitMs: 0 });
  assert.equal(releaseProjectLock(root, projectId, 'not-my-token'), false);
  assert.equal(readLockPayload(lockPath(root, projectId)).token, held.token);
  assert.equal(releaseProjectLock(root, projectId, held.token), true);
});
