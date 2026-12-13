/**
 * R00.2.5-T02-R2.1 task C: owner key paths must be checked on the REAL target.
 *
 * `path.resolve()` alone cannot see a parent-directory symlink/junction. These
 * tests use temporary repositories and temporary keys only; no real owner key is
 * created or read. C08/C09 cover the dangling-final-component bypass: such a
 * link is invisible to `existsSync()` but must still be refused by the lstat
 * based rule shared by load and write.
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

function createDanglingFileSymlink(target, link) {
  try {
    fs.symlinkSync(target, link, 'file');
    return true;
  } catch (error) {
    if (['EPERM', 'EACCES', 'UNKNOWN'].includes(error.code)) return false;
    throw error;
  }
}

function fakeDanglingLinkStat() {
  return {
    isSymbolicLink: () => true,
    isFile: () => false,
    isDirectory: () => false,
  };
}

/**
 * Fault injection at the single filesystem boundary used by principal.mjs.
 *
 * Only used by C08/C09 when the host cannot create a file symlink (Windows
 * without Developer Mode / SeCreateSymbolicLinkPrivilege). It keeps the
 * "refuse, and write nothing" invariant covered in that environment; the real
 * dangling-link case is exercised whenever the OS allows the symlink.
 */
function withDanglingLinkAt(target, fn) {
  const original = fs.lstatSync;
  const expected = path.resolve(target);
  fs.lstatSync = function patched(file, ...rest) {
    if (path.resolve(String(file)) === expected) return fakeDanglingLinkStat();
    return original.call(this, file, ...rest);
  };
  try {
    return fn();
  } finally {
    fs.lstatSync = original;
  }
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

test('C08: writeOwnerKey refuses a dangling final-component link into the repository', (t) => {
  const repo = repoWith();
  const linkDir = tempRoot('dangling-write');
  const link = path.join(linkDir, 'owner-key.json');
  const inside = path.join(repo, 'keys', 'owner-key.json');
  const attempt = () => writeOwnerKey(link, generateOwnerKey(), { repoRoot: repo });

  if (createDanglingFileSymlink(inside, link)) {
    assert.throws(attempt, /regular file|link/);
  } else {
    t.diagnostic('file symlink creation unavailable on this host; using lstat fault injection');
    withDanglingLinkAt(link, () => assert.throws(attempt, /regular file|link/));
  }
  assert.equal(fs.existsSync(inside), false, 'the repository target must not be created');
  assert.equal(fs.existsSync(path.join(repo, 'keys', 'owner-key.json')), false);
});

test('C09: loadOwnerKey refuses a dangling final-component link', (t) => {
  const repo = repoWith();
  const linkDir = tempRoot('dangling-load');
  const link = path.join(linkDir, 'owner-key.json');
  const inside = path.join(repo, 'keys', 'owner-key.json');
  const attempt = (mustExist) => () => loadOwnerKey(link, { repoRoot: repo, mustExist });

  if (createDanglingFileSymlink(inside, link)) {
    assert.throws(attempt(true), /regular file|link/);
    assert.throws(attempt(false), /regular file|link/);
  } else {
    t.diagnostic('file symlink creation unavailable on this host; using lstat fault injection');
    withDanglingLinkAt(link, () => {
      assert.throws(attempt(true), /regular file|link/);
      assert.throws(attempt(false), /regular file|link/);
    });
  }
  assert.equal(fs.existsSync(inside), false);
});

test('C10: a normal key outside the repository is still created and read', () => {
  const repo = repoWith();
  const outside = path.join(tempRoot('outside-c10'), 'nested', 'owner-key.json');
  const key = generateOwnerKey();
  const written = writeOwnerKey(outside, key, { repoRoot: repo });
  const loaded = loadOwnerKey(outside, { repoRoot: repo });
  assert.deepEqual(loaded.key, key);
  assert.equal(loaded.keyId, written.keyId);
  assert.equal(fs.lstatSync(outside).isFile(), true);
});

test('C11: the parent-junction guard still refuses access into the repository', (t) => {
  if (process.platform !== 'win32') {
    t.skip('Windows junction test');
    return;
  }
  const repo = repoWith();
  const linkDir = path.join(tempRoot('junction-c11'), 'keys');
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
    () => writeOwnerKey(path.join(linkDir, 'new-key.json'), generateOwnerKey(), { repoRoot: repo }),
    /outside the repository/,
  );
  assert.throws(
    () => loadOwnerKey(path.join(linkDir, 'owner-key.json'), { repoRoot: repo }),
    /outside the repository/,
  );
  assert.equal(fs.existsSync(path.join(repo, 'keys', 'new-key.json')), false);
});

test('C12: a plain path inside the repository is still refused', () => {
  const repo = repoWith();
  const inside = path.join(repo, 'keys', 'owner-key.json');
  assert.throws(
    () => writeOwnerKey(inside, generateOwnerKey(), { repoRoot: repo }),
    /outside the repository/,
  );
  assert.equal(fs.existsSync(inside), false);
  fs.writeFileSync(inside, '{"schemaVersion":"coframe.owner-key/v1"}');
  assert.throws(() => loadOwnerKey(inside, { repoRoot: repo }), /outside the repository/);
});

test('C13: Windows case aliases are still refused', (t) => {
  if (process.platform !== 'win32') {
    t.skip('Windows case-insensitivity test');
    return;
  }
  const repo = repoWith();
  assert.throws(
    () => writeOwnerKey(path.join(repo.toLowerCase(), 'keys', 'owner-key.json'), generateOwnerKey(), {
      repoRoot: repo.toUpperCase(),
    }),
    /outside the repository/,
  );
});

test('C14: a normally loaded key still signs and authorizes a command', () => {
  const repo = repoWith();
  const outside = path.join(tempRoot('outside-c14'), 'owner-key.json');
  const written = writeOwnerKey(outside, generateOwnerKey(), { repoRoot: repo });
  const loaded = loadOwnerKey(outside, { repoRoot: repo });
  const owner = createOwnerPrincipal({ actor: 'owner-r2.1-r1', key: loaded.key, keyId: loaded.keyId });
  const command = {
    commandId: 'cmd-c14',
    projectId: 'p1',
    operationType: 'trimClip',
    source: { kind: 'human' },
    force: true,
  };
  const signed = signOwnerCommand(command, owner);
  assert.equal(authorizeCommand(signed, owner).ok, true);

  const other = createOwnerPrincipal({ actor: 'other', key: generateOwnerKey() });
  assert.equal(authorizeCommand(signed, other).ok, false);
  assert.equal(written.keyId, loaded.keyId);
});

test('C15: tests use only temporary random keys and never a real owner key', () => {
  const first = generateOwnerKey();
  const second = generateOwnerKey();
  assert.equal(first.length, 32);
  assert.notDeepEqual(first, second);

  const repo = repoWith();
  const outside = path.join(tempRoot('outside-c15'), 'owner-key.json');
  const written = writeOwnerKey(outside, first, { repoRoot: repo });
  const tmp = path.resolve(os.tmpdir()).toLowerCase();
  assert.ok(path.resolve(written.path).toLowerCase().startsWith(tmp), 'test key must live under the OS temp root');
  const homeKey = path.join(os.homedir(), '.coframe', 'owner-key.json');
  assert.notEqual(path.resolve(outside), path.resolve(homeKey));
  assert.deepEqual(fs.readdirSync(path.join(repo, 'keys')), []);
  assert.equal(fs.existsSync(path.join(repo, 'keys', 'owner-key.json')), false);
});
