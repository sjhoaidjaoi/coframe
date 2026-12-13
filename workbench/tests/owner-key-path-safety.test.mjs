/**
 * R00.2.5-T02-R2.1 task C: owner key paths must be checked on the REAL target.
 *
 * `path.resolve()` alone cannot see a parent-directory symlink/junction. These
 * tests use temporary repositories and temporary keys only; no real owner key is
 * created or read.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  authorizeCommand,
  createOwnerPrincipal,
  generateOwnerKey,
  loadOwnerKey,
  signOwnerCommand,
  writeOwnerKey,
} from '../src/principal.mjs';

function tempRoot(label) {
  return fs.mkdtempSync(path.join(os.tmpdir(), `coframe-${label}-`));
}

function repoWith(keys = true) {
  const root = tempRoot('repo');
  fs.mkdirSync(path.join(root, 'workbench'), { recursive: true });
  if (keys) fs.mkdirSync(path.join(root, 'keys'), { recursive: true });
  return root;
}

test('C01: an owner key inside the repository is refused', () => {
  const repo = repoWith();
  const inside = path.join(repo, 'keys', 'owner-key.json');
  assert.throws(
    () => writeOwnerKey(inside, generateOwnerKey(), { repoRoot: repo }),
    /outside the repository/,
  );
  fs.writeFileSync(inside, '{"schemaVersion":"coframe.owner-key/v1"}');
  assert.throws(
    () => loadOwnerKey(inside, { repoRoot: repo }),
    /outside the repository/,
  );
});

test('C02: a normal key outside the repository is allowed', () => {
  const repo = repoWith();
  const outside = path.join(tempRoot('outside'), 'coframe', 'owner-key.json');
  const written = writeOwnerKey(outside, generateOwnerKey(), { repoRoot: repo });
  const loaded = loadOwnerKey(outside, { repoRoot: repo });
  assert.equal(loaded.key.toString('base64url'), written.key.toString('base64url'));
  assert.equal(loaded.keyId, written.keyId);
});

test('C03: a final-component symlink into the repository is refused', (t) => {
  const repo = repoWith();
  const inside = path.join(repo, 'keys', 'target.json');
  fs.writeFileSync(inside, '{}');
  const link = path.join(tempRoot('link'), 'owner-key.json');
  try {
    fs.symlinkSync(inside, link, 'file');
  } catch (error) {
    if (error.code === 'EPERM' || error.code === 'EACCES') {
      t.skip('creating a file symlink requires Windows Developer Mode/privilege');
      return;
    }
    throw error;
  }
  assert.throws(() => loadOwnerKey(link, { repoRoot: repo }), /outside the repository|regular file/);
  assert.throws(() => writeOwnerKey(link, generateOwnerKey(), { repoRoot: repo }), /outside the repository|regular file/);
});

test('C04: a parent-directory junction into the repository is refused', (t) => {
  if (process.platform !== 'win32') {
    t.skip('Windows junction test');
    return;
  }
  const repo = repoWith();
  const linkDir = path.join(tempRoot('junction'), 'keys');
  try {
    fs.symlinkSync(path.join(repo, 'keys'), linkDir, 'junction');
  } catch (error) {
    if (error.code === 'EPERM' || error.code === 'EACCES') {
      t.skip('creating a junction requires the Windows symlink privilege');
      return;
    }
    throw error;
  }
  assert.throws(
    () => loadOwnerKey(path.join(linkDir, 'owner-key.json'), { repoRoot: repo }),
    /outside the repository/,
  );
  assert.throws(
    () => writeOwnerKey(path.join(linkDir, 'new-key.json'), generateOwnerKey(), { repoRoot: repo }),
    /outside the repository/,
  );
  assert.equal(fs.existsSync(path.join(repo, 'keys', 'new-key.json')), false);
});

test('C05: Windows case aliases cannot bypass the repository check', (t) => {
  if (process.platform !== 'win32') {
    t.skip('Windows case-insensitivity test');
    return;
  }
  const repo = repoWith();
  const aliasedRepo = repo.toUpperCase();
  const target = path.join(repo.toLowerCase(), 'keys', 'owner-key.json');
  assert.throws(
    () => writeOwnerKey(target, generateOwnerKey(), { repoRoot: aliasedRepo }),
    /outside the repository/,
  );
});

test('C06: a normal owner key still loads and signs a command', () => {
  const repo = repoWith();
  const outside = path.join(tempRoot('outside'), 'owner-key.json');
  const written = writeOwnerKey(outside, generateOwnerKey(), { repoRoot: repo });
  const loaded = loadOwnerKey(outside, { repoRoot: repo });
  const owner = createOwnerPrincipal({ actor: 'owner-r2.1', key: loaded.key, keyId: loaded.keyId });
  const command = {
    commandId: 'cmd-c06',
    projectId: 'p1',
    operationType: 'trimClip',
    source: { kind: 'human' },
    force: true,
  };
  const signed = signOwnerCommand(command, owner);
  const authorization = authorizeCommand(signed, owner);
  assert.equal(authorization.ok, true);
  assert.equal(written.keyId, loaded.keyId);
});

test('C07: writeOwnerKey cannot write through a parent symlink into the repository', (t) => {
  if (process.platform !== 'win32') {
    t.skip('Windows junction test');
    return;
  }
  const repo = repoWith();
  const linkDir = path.join(tempRoot('junction-write'), 'keys');
  try {
    fs.symlinkSync(path.join(repo, 'keys'), linkDir, 'junction');
  } catch (error) {
    if (error.code === 'EPERM' || error.code === 'EACCES') {
      t.skip('creating a junction requires the Windows symlink privilege');
      return;
    }
    throw error;
  }
  assert.throws(
    () => writeOwnerKey(path.join(linkDir, 'owner-key.json'), generateOwnerKey(), { repoRoot: repo }),
    /outside the repository/,
  );
  assert.equal(fs.existsSync(path.join(repo, 'keys', 'owner-key.json')), false);
});
