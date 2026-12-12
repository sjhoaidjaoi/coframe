/**
 * R1.5: real fault injection and recovery.
 *
 * Each scenario kills a REAL child process (`process.exit(137)`) at a precise
 * point in the commit sequence, then runs recovery in another real process and
 * verifies the project, revision, audit log, ledger and media association.
 *
 * Coverage statement: this is process death at an injected point, not a real
 * power loss and not a kernel crash. It proves the commit protocol recovers
 * from an interrupted write sequence; it does not prove behaviour under
 * hardware failure or filesystem corruption.
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { createWorkspace, makeCommand, readLines, readStateFile } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const CLI = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-edit.mjs');
const CONSOLE = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-owner-console.mjs');
const FREECUT_ROOT = process.env.COFRAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const SKIP = process.env.COFRAME_SKIP_INTEGRATION === '1';

function runCli(args) {
  const result = spawnSync(process.execPath, [CLI, ...args], { encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 });
  let parsed = null;
  try {
    parsed = JSON.parse(result.stdout);
  } catch {
    parsed = null;
  }
  return { status: result.status, stdout: result.stdout, stderr: result.stderr, parsed };
}

function paths(root, projectId) {
  const projectDir = path.join(root, 'projects', projectId);
  return {
    project: path.join(projectDir, 'project.json'),
    mediaLinks: path.join(projectDir, 'media-links.json'),
    coframe: path.join(projectDir, 'coframe'),
    sidecar: path.join(projectDir, 'coframe', 'edit-state.json'),
    oplog: path.join(projectDir, 'coframe', 'oplog.jsonl'),
    ledger: path.join(projectDir, 'coframe', 'idempotency.jsonl'),
    journal: path.join(projectDir, 'coframe', 'journal'),
  };
}

function seed(root, projectId) {
  const command = makeCommand({
    projectId,
    operationType: 'addClip',
    params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
    expectedRevision: 0,
    commandId: 'fault-cmd-1',
    idempotencyKey: 'fault-idem-1',
  });
  const file = path.join(root, 'command.json');
  fs.writeFileSync(file, JSON.stringify(command, null, 2));
  return { command, file };
}

function applyWithFault(root, file, point) {
  return runCli([
    'apply',
    '--workspace', root,
    '--command', file,
    '--freecut-root', FREECUT_ROOT,
    '--fault-at', point,
    '--fault-mode', 'exit',
  ]);
}

function recover(root, projectId) {
  // R00.2.5-T02-R2: recovery is an owner-only write. The AI entry
  // (`coframe-edit.mjs recover`) refuses it; a real owner key signs a
  // single-use grant through the owner console. The key is test-local.
  const keyFile = path.join(root, 'owner-test.key');
  if (!fs.existsSync(keyFile)) {
    const init = spawnSync(process.execPath, [CONSOLE, 'init-key', '--key', keyFile], {
      encoding: 'utf8',
      maxBuffer: 32 * 1024 * 1024,
    });
    assert.equal(init.status, 0, init.stderr);
  }
  const result = spawnSync(
    process.execPath,
    [
      CONSOLE,
      'recover',
      '--workspace', root,
      '--project', projectId,
      '--operator', 'fault-injection-test',
      '--reason', 'recover after injected process exit',
      '--key', keyFile,
    ],
    { encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 },
  );
  let parsed = null;
  try {
    parsed = JSON.parse(result.stdout);
  } catch {
    parsed = null;
  }
  return { status: result.status, stdout: result.stdout, stderr: result.stderr, parsed };
}

function applyNormally(root, file) {
  return runCli(['apply', '--workspace', root, '--command', file, '--freecut-root', FREECUT_ROOT]);
}

function view(result) {
  if (result?.schemaVersion === 'coframe.edit-result-replay/v1') {
    return { ...result.result, status: result.replay.marker, replay: result.replay };
  }
  return { ...result, replay: null };
}

const FAULT_POINTS = [
  'before-journal',
  'after-journal',
  'after-project',
  'after-media-links',
  'after-sidecar',
  'before-oplog',
  'after-oplog',
  'before-response',
];

for (const point of FAULT_POINTS) {
  test(`crash at ${point} is recovered without losing or duplicating the edit`, { skip: SKIP, timeout: 600_000 }, async (t) => {
    if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

    const { root, projectId } = createWorkspace({ projectId: `r1-fault-${point.replace(/[^a-z]/g, '')}` });
    const { command, file } = seed(root, projectId);
    const p = paths(root, projectId);
    const projectBefore = fs.readFileSync(p.project, 'utf8');

    const crashed = applyWithFault(root, file, point);
    assert.notEqual(crashed.status, 0, `the process must die at ${point}`);
    assert.match(crashed.stderr, new RegExp(`FAULT_INJECTED:${point}`));

    if (point === 'before-journal') {
      assert.equal(fs.readFileSync(p.project, 'utf8'), projectBefore, 'nothing may be committed before the journal');
      assert.equal(fs.existsSync(p.journal), false);
    } else {
      assert.ok(fs.existsSync(p.journal), 'the journal must be durable before any target write');
    }

    const firstRecovery = recover(root, projectId);
    assert.equal(firstRecovery.status, 0, firstRecovery.stderr);
    const secondRecovery = recover(root, projectId);
    assert.equal(secondRecovery.status, 0, secondRecovery.stderr);
    assert.equal(
      (secondRecovery.parsed.recovered ?? []).length + (secondRecovery.parsed.repairedAppends ?? []).length,
      0,
      'repeated recovery must be a no-op',
    );

    if (point === 'before-journal') {
      assert.equal(fs.readFileSync(p.project, 'utf8'), projectBefore, 'an uncommitted command must leave the project untouched');
      const blocked = applyNormally(root, file);
      assert.equal(view(blocked.parsed).status, 'applied', 'after an uncommitted crash the command may still be applied once');
      assert.equal(readStateFile(root, projectId).revision, 1);
      return;
    }

    // Everything else must have converged to the committed state.
    const project = JSON.parse(fs.readFileSync(p.project, 'utf8'));
    assert.equal(project.timeline.items.filter((item) => item.type === 'video').length, 1, 'the edit must be present exactly once');
    const sidecar = readStateFile(root, projectId);
    assert.equal(sidecar.revision, 1, 'revision must be 1, never lower and never doubled');
    assert.equal(sidecar.authoritativeHash, authoritativeEditStateHash(project));

    const oplog = readLines(p.oplog);
    const appliedEntries = oplog.filter((entry) => entry.type === 'command-applied');
    assert.equal(appliedEntries.length, 1, 'exactly one command-applied entry');
    assert.equal(oplog.filter((entry) => entry.type === 'command-result').length, 1);
    const ledger = readLines(p.ledger);
    assert.equal(ledger.length, 1, 'exactly one ledger entry');
    assert.equal(ledger[0].commandId, command.commandId);
    assert.equal(ledger[0].result.status, 'applied');

    const links = JSON.parse(fs.readFileSync(p.mediaLinks, 'utf8'));
    assert.ok(links.mediaIds.some((entry) => entry.id === 'm-video'), 'media association must be committed');

    // A retry in a fresh process must replay, never apply twice.
    const retry = applyNormally(root, file);
    assert.equal(view(retry.parsed).status, 'idempotent_replay', retry.stderr);
    assert.equal(readStateFile(root, projectId).revision, 1);
  });
}

test('a corrupt journal blocks editing instead of guessing', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-corrupt-journal' });
  const { file } = seed(root, projectId);
  const p = paths(root, projectId);
  fs.mkdirSync(p.journal, { recursive: true });
  fs.writeFileSync(path.join(p.journal, 'txn-broken.json'), '{ not json');

  const result = applyNormally(root, file);
  assert.equal(result.status, 2, result.stderr);
  assert.equal(result.parsed.status, 'rejected');
  assert.equal(result.parsed.code, 'RECOVERY_FAILED');
  assert.equal(
    JSON.parse(fs.readFileSync(p.project, 'utf8')).timeline.items.length,
    0,
    'no edit may happen while recovery is impossible',
  );
});

test('a truncated op log after a successful commit is repaired, and history stays consistent', { skip: SKIP, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) return t.skip('FreeCut harness not built');

  const { root, projectId } = createWorkspace({ projectId: 'r1-truncated-oplog' });
  const { file } = seed(root, projectId);
  const p = paths(root, projectId);

  const applied = applyNormally(root, file);
  assert.equal(applied.parsed.status, 'applied', applied.stderr);
  assert.equal(readLines(p.oplog).filter((entry) => entry.type === 'command-applied').length, 1);

  // Simulate an external truncation of the audit log.
  fs.writeFileSync(p.oplog, '');

  const second = makeCommand({
    projectId,
    operationType: 'setVolume',
    params: { itemId: applied.parsed.affected.clipIds[0], volumeDb: -6 },
    expectedRevision: 1,
  });
  const secondFile = path.join(root, 'second.json');
  fs.writeFileSync(secondFile, JSON.stringify(second, null, 2));

  const result = applyNormally(root, secondFile);
  assert.equal(result.parsed.status, 'applied', result.stderr);
  const oplog = readLines(p.oplog);
  assert.equal(
    oplog.filter((entry) => entry.type === 'command-applied').length,
    2,
    'the truncated entry must be repaired by reconcile before the new commit',
  );
  assert.equal(readStateFile(root, projectId).revision, 2);
});
