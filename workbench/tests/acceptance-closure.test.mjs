/**
 * R00.2-R1 acceptance closure: the new evidence required by the second
 * independent review before owner acceptance.
 *
 *  - RISK-18: path containment must be proven against real paths, not only
 *    `isSymbolicLink()`, so a Windows junction / reparse point is refused and
 *    the outside directory stays byte-identical.
 *  - RISK-20: the 200-entry appliedCommands index must not let a truncated
 *    ledger turn an already-applied command into a new edit.
 *  - RISK-22: journal step order and all preconditions are proven before the
 *    first write; any precondition failure keeps every file byte-identical.
 *  - RISK-23: a tampered journal hash field is quarantined with a conflict
 *    record and never replayed.
 *  - RISK-21: an oplog torn tail proven by the journal is quarantined and
 *    completed; an unprovable one is preserved and blocks.
 *
 * These tests never touch a real project: every workspace lives under the OS
 * temp directory.
 */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { EditCommandExecutor } from '../src/executor.mjs';
import { applyTransaction, journalDir, reconcileLocked, writeJournal } from '../src/journal.mjs';
import {
  HISTORY_ANCHOR_VERSION,
  editStatePath,
  ledgerAnchorHash,
  loadEditState,
  oplogPath,
} from '../src/state-store.mjs';
import {
  assertSnapshotEqual,
  commandFor,
  ledgerEntryFor,
  makeTransaction,
  resultFor,
  snapshotFiles,
  writeLedger,
} from './helpers/r1-fixtures.mjs';
import { createWorkspace } from './helpers/workspace.mjs';

const IS_WINDOWS = process.platform === 'win32';

function coframeDir(workspace) {
  return path.join(workspace.root, 'projects', workspace.projectId, 'coframe');
}

function projectFile(workspace) {
  return path.join(workspace.root, 'projects', workspace.projectId, 'project.json');
}

function assertNoNewFiles(dir, before) {
  const after = fs.existsSync(dir) ? fs.readdirSync(dir).sort() : [];
  assert.deepEqual(after, before, `no file may be created under ${dir}`);
}

function linkDirectory(target, link) {
  fs.symlinkSync(target, link, IS_WINDOWS ? 'junction' : 'dir');
}

// ---------------------------------------------------------------- RISK-18 ---

test('RISK-18: a junction project directory is refused and the outside dir stays empty', () => {
  const workspace = createWorkspace();
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-outside-'));
  const realProjectDir = path.join(workspace.root, 'projects', workspace.projectId);
  // Move the real project into `outside`, then expose it through a junction.
  fs.renameSync(realProjectDir, path.join(outside, workspace.projectId));
  linkDirectory(path.join(outside, workspace.projectId), realProjectDir);
  const outsideBefore = fs.readdirSync(path.join(outside, workspace.projectId)).sort();

  assert.throws(
    () => loadEditState(workspace.root, workspace.projectId, workspace.project),
    (error) => error.code === 'PATH_ESCAPE' || error.code === 'SYMLINK_REJECTED' || error.code === 'PATH_UNVERIFIABLE',
    'a junction project directory must not be accepted as the real project directory',
  );
  assertNoNewFiles(path.join(outside, workspace.projectId), outsideBefore);
});

test('RISK-18: a junction journals directory refuses journal writes byte-identically', () => {
  const workspace = createWorkspace();
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-outside-'));
  const dir = coframeDir(workspace);
  fs.mkdirSync(dir, { recursive: true });
  const journals = journalDir(workspace.root, workspace.projectId);
  linkDirectory(outside, journals);
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);

  assert.throws(
    () => writeJournal(workspace.root, workspace.projectId, txn),
    (error) => error.code === 'PATH_ESCAPE' || error.code === 'SYMLINK_REJECTED' || error.code === 'PATH_UNVERIFIABLE',
  );
  assert.deepEqual(fs.readdirSync(outside), [], 'no journal may be written outside the workspace root');
});

test('RISK-18: an ordinary NTFS directory still accepts a journal write', { skip: !IS_WINDOWS }, () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const file = writeJournal(workspace.root, workspace.projectId, txn);
  assert.ok(fs.existsSync(file));
});

// ---------------------------------------------------------------- RISK-22 ---

function orderedSteps(txn) {
  const byKind = new Map(txn.steps.map((step) => [step.kind, step]));
  return ['project', 'media-links', 'sidecar', 'oplog', 'ledger'].map((kind) => byKind.get(kind));
}

test('RISK-22: project at the last position is refused before any write', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const project = txn.steps.find((step) => step.kind === 'project');
  const reordered = { ...txn, steps: [...txn.steps.filter((step) => step.kind !== 'project'), project] };
  const ledger = path.join(coframeDir(workspace), 'idempotency.jsonl');
  const before = snapshotFiles([projectFile(workspace), ledger, path.join(coframeDir(workspace), 'oplog.jsonl')]);

  assert.throws(() => writeJournal(workspace.root, workspace.projectId, reordered), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');
  assertSnapshotEqual(assert, snapshotFiles([projectFile(workspace), ledger, path.join(coframeDir(workspace), 'oplog.jsonl')]), before);
});

test('RISK-22: duplicated or missing project steps are refused before any write', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const project = txn.steps.find((step) => step.kind === 'project');
  const duplicated = { ...txn, steps: [...txn.steps, project] };
  const missing = { ...txn, steps: txn.steps.filter((step) => step.kind !== 'project') };

  const files = [
    projectFile(workspace),
    path.join(coframeDir(workspace), 'idempotency.jsonl'),
    oplogPath(workspace.root, workspace.projectId),
    editStatePath(workspace.root, workspace.projectId),
  ];
  const before = snapshotFiles(files);
  assert.throws(() => writeJournal(workspace.root, workspace.projectId, duplicated), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');
  assert.throws(() => writeJournal(workspace.root, workspace.projectId, missing), (error) => error.code === 'JOURNAL_SCHEMA_INVALID');
  assertSnapshotEqual(assert, snapshotFiles(files), before);
});

test('RISK-22: a manual project edit after the journal keeps every file byte-identical', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = orderedSteps(makeTransaction(workspace.project, target));
  const prepared = { ...makeTransaction(workspace.project, target), steps: txn };
  writeJournal(workspace.root, workspace.projectId, prepared);

  const manual = structuredClone(workspace.project);
  manual.timeline.masterBusDb = -30;
  fs.writeFileSync(projectFile(workspace), JSON.stringify(manual, null, 2));

  const files = [
    projectFile(workspace),
    path.join(coframeDir(workspace), 'idempotency.jsonl'),
    oplogPath(workspace.root, workspace.projectId),
    editStatePath(workspace.root, workspace.projectId),
  ];
  const before = snapshotFiles(files);
  assert.throws(
    () => applyTransaction(workspace.root, workspace.projectId, prepared),
    (error) => error.code === 'RECOVERY_CONFLICT',
  );
  assertSnapshotEqual(assert, snapshotFiles(files), before);
});

// ---------------------------------------------------------------- RISK-23 ---

function sha256Hex(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

function writeTamperedJournal(workspace, txn) {
  const dir = journalDir(workspace.root, workspace.projectId);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${txn.txnId}.json`);
  fs.writeFileSync(file, JSON.stringify(txn, null, 2));
  return file;
}

test('RISK-23: a tampered projectHashBefore is quarantined once, never replayed', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const tampered = {
    ...txn,
    projectHashBefore: `sha256:${'0'.repeat(64)}`,
    steps: txn.steps.map((step) => (step.kind === 'project' ? { ...step, projectHashBefore: `sha256:${'0'.repeat(64)}` } : step)),
  };
  const file = writeTamperedJournal(workspace, tampered);
  const journalBytes = fs.readFileSync(file);
  const files = [projectFile(workspace), path.join(coframeDir(workspace), 'idempotency.jsonl'), oplogPath(workspace.root, workspace.projectId)];
  const before = snapshotFiles(files);

  assert.throws(
    () => reconcileLocked(workspace.root, workspace.projectId),
    (error) => error.code === 'RECOVERY_CONFLICT' && error.detail?.ownerAction === 'OWNER_REVIEW_REQUIRED',
  );
  assert.deepEqual(fs.readFileSync(file), journalBytes, 'the original journal must be preserved byte-for-byte');
  assertSnapshotEqual(assert, snapshotFiles(files), before);
  const conflicts = fs.readdirSync(journalDir(workspace.root, workspace.projectId)).filter((name) => name.includes('.conflict-'));
  assert.equal(conflicts.length, 1, 'exactly one conflict record must be written');

  // A repeated reconcile of the same bytes must not create unbounded records.
  assert.throws(() => reconcileLocked(workspace.root, workspace.projectId));
  const conflictsAgain = fs.readdirSync(journalDir(workspace.root, workspace.projectId)).filter((name) => name.includes('.conflict-'));
  assert.ok(conflictsAgain.length <= 2, `reconcile churn must stay bounded, saw ${conflictsAgain.length}`);
});

// ---------------------------------------------------------------- RISK-20 ---

function buildHistory(workspace, count) {
  const loaded = loadEditState(workspace.root, workspace.projectId, workspace.project);
  let state = { ...loaded.state, historyAnchor: { version: HISTORY_ANCHOR_VERSION, ledgerEntryCount: 0, ledgerHeadHash: ledgerAnchorHash([]) } };
  const entries = [];
  for (let index = 1; index <= count; index += 1) {
    const command = commandFor(workspace.projectId, {
      commandId: `cmd-h${index}`,
      idempotencyKey: `idem-h${index}`,
      expectedRevision: index - 1,
    });
    const result = resultFor(command, {
      revisionBefore: index - 1,
      revisionAfter: index,
      txnId: `txn-h${index}`,
      executedAt: new Date(1796000000000 + index * 1000).toISOString(),
    });
    state = {
      ...state,
      revision: index,
      appliedCommands: [...state.appliedCommands, entryOf(command, result)].slice(-200),
      historyAnchor: {
        version: HISTORY_ANCHOR_VERSION,
        ledgerEntryCount: index,
        ledgerHeadHash: ledgerAnchorHash(entries.concat(ledgerEntryFor(command, result, `txn-h${index}`))),
      },
      lastCommandId: command.commandId,
    };
    entries.push(ledgerEntryFor(command, result, `txn-h${index}`));
  }
  fs.writeFileSync(editStatePath(workspace.root, workspace.projectId), JSON.stringify(state, null, 2));
  writeLedger(workspace.root, workspace.projectId, entries);
  return { entries };
}

function entryOf(command, result) {
  return {
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    projectId: command.projectId,
    operationType: command.operationType,
    fingerprint: ledgerEntryFor(command, result).fingerprint,
    fingerprintVersion: 'coframe.request-fingerprint/v1',
    revisionBefore: result.revisionBefore,
    revisionAfter: result.revisionAfter,
    code: result.code,
    affected: result.affected,
    result,
    appliedAt: result.executedAt,
    txnId: result.txnId,
  };
}

function executorFor(workspace) {
  return new EditCommandExecutor({ workspaceRoot: workspace.root, freecutRoot: path.join(os.tmpdir(), 'no-freecut') });
}

test('RISK-20: a ledger truncated below the stored anchor blocks replay of an old command', () => {
  const workspace = createWorkspace();
  const { entries } = buildHistory(workspace, 250);
  // Sanity: the stored anchor accepts the genuine 250-record ledger.
  assert.equal(loadEditState(workspace.root, workspace.projectId, workspace.project).state.revision, 250);

  writeLedger(workspace.root, workspace.projectId, entries.slice(0, 240));
  const truncated = loadEditState(workspace.root, workspace.projectId, workspace.project);
  assert.equal(truncated.state.recoveryConflict, true, 'a truncated ledger must not be read as "no history"');
  assert.ok(
    (truncated.historyAudit?.reasons ?? []).includes('ledger-history-truncated'),
    `expected ledger-history-truncated, saw ${JSON.stringify(truncated.historyAudit?.reasons)}`,
  );

  return executorFor(workspace)
    .execute(commandFor(workspace.projectId, { commandId: 'cmd-h245', idempotencyKey: 'idem-h245', expectedRevision: 244 }))
    .then((result) => {
      assert.notEqual(result.status, 'applied', 'the truncated history must block the command');
      assert.ok(
        ['OWNER_REVIEW_REQUIRED', 'STATE_CORRUPTED', 'RECOVERY_REQUIRED', 'PROJECT_STATE_UNREADABLE'].includes(result.code),
        `unexpected code ${result.code}`,
      );
    });
});

test('RISK-20: the anchor holds beyond 1000 records and detects a truncated ledger', () => {
  const workspace = createWorkspace();
  const { entries } = buildHistory(workspace, 1000);
  assert.equal(loadEditState(workspace.root, workspace.projectId, workspace.project).state.revision, 1000);
  writeLedger(workspace.root, workspace.projectId, entries.slice(0, 600));
  const truncated = loadEditState(workspace.root, workspace.projectId, workspace.project);
  assert.equal(truncated.state.recoveryConflict, true);
});

// ---------------------------------------------------------------- RISK-21 ---

function oplogEntriesOf(txn) {
  const step = txn.steps.find((entry) => entry.kind === 'oplog');
  return step.entries.map((entry, index) => ({ ...entry, txnId: txn.txnId, seq: index }));
}

test('RISK-21: a torn oplog tail proven by the journal is quarantined and completed exactly once', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  writeJournal(workspace.root, workspace.projectId, txn);
  const entries = oplogEntriesOf(txn);
  const file = oplogPath(workspace.root, workspace.projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const second = JSON.stringify(entries[1]);
  const torn = `${JSON.stringify(entries[0])}\n${second.slice(0, Math.floor(second.length * 0.6))}`;
  fs.writeFileSync(file, torn);

  const applied = applyTransaction(workspace.root, workspace.projectId, {
    ...txn,
    steps: txn.steps.map((step) => (step.kind === 'oplog' ? { ...step, entries } : step)),
  });
  assert.ok(applied);
  const text = fs.readFileSync(file, 'utf8');
  assert.ok(text.endsWith('\n'));
  const parsed = text.trim().split('\n').map((line) => JSON.parse(line));
  assert.equal(parsed.length, 2);
  const evidence = fs.readdirSync(coframeDir(workspace)).filter((name) => name.includes('torn'));
  assert.equal(evidence.length, 1);
  const quarantined = fs.readFileSync(path.join(coframeDir(workspace), evidence[0]));
  assert.ok(quarantined.length > 0);
  assert.equal(second.startsWith(quarantined.toString('utf8')), true);
});

test('RISK-21: an unprovable torn oplog tail is preserved byte-for-byte and blocks', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  writeJournal(workspace.root, workspace.projectId, txn);
  const file = oplogPath(workspace.root, workspace.projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const original = '{"unrelated":"partial"';
  fs.writeFileSync(file, original);
  assert.throws(
    () => applyTransaction(workspace.root, workspace.projectId, txn, { only: ['oplog'] }),
    (error) => error.code === 'JSONL_TORN_TAIL_UNVERIFIABLE',
  );
  assert.equal(fs.readFileSync(file, 'utf8'), original);
});

test('RISK-21: an unprovable torn oplog tail rejects a new command without writing anything', async () => {
  const workspace = createWorkspace();
  const file = oplogPath(workspace.root, workspace.projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const original = '{"unrelated":"partial"';
  fs.writeFileSync(file, original);
  const project = fs.readFileSync(projectFile(workspace));
  const executor = executorFor(workspace);
  const result = await executor.execute({ ...commandFor(workspace.projectId), expectedRevision: 0 });
  assert.equal(result.status, 'rejected');
  assert.ok(['JSONL_TORN_TAIL_UNVERIFIABLE', 'OWNER_REVIEW_REQUIRED', 'RECOVERY_REQUIRED', 'STATE_CORRUPTED'].includes(result.code), `unexpected code ${result.code}`);
  assert.equal(fs.readFileSync(file, 'utf8'), original);
  assert.deepEqual(fs.readFileSync(projectFile(workspace)), project);
});

// -------------------------------------- RISK-18: root and coframe junctions ---

function listTree(dir, base = '') {
  if (!fs.existsSync(dir)) return [];
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const rel = base ? `${base}/${entry.name}` : entry.name;
    if (entry.isDirectory()) out.push(...listTree(path.join(dir, entry.name), rel));
    else out.push(rel);
  }
  return out.sort();
}

/** Every file under `dir` with its bytes, so a write can be proven absent. */
function snapshotTree(dir) {
  return listTree(dir).map((rel) => ({ rel, sha256: sha256Hex(fs.readFileSync(path.join(dir, rel))) }));
}

test('RISK-18: a junction workspace root is refused and its target gains no file', () => {
  const workspace = createWorkspace();
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-outside-'));
  const movedRoot = path.join(outside, 'workspace-root');
  fs.renameSync(workspace.root, movedRoot);
  linkDirectory(movedRoot, workspace.root);
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const before = snapshotTree(movedRoot);

  assert.throws(
    () => writeJournal(workspace.root, workspace.projectId, txn),
    (error) => error.code === 'PATH_ESCAPE' || error.code === 'SYMLINK_REJECTED' || error.code === 'PATH_UNVERIFIABLE',
    'a workspace root that is a junction must not be written through',
  );
  assert.deepEqual(snapshotTree(movedRoot), before, 'the junction target must not gain any file');
});

test('RISK-18: a junction coframe directory keeps its journal byte-identical and writes nothing', () => {
  const workspace = createWorkspace();
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-outside-'));
  const dir = coframeDir(workspace);
  const realCoframe = path.join(outside, 'coframe');
  fs.mkdirSync(journalDir(workspace.root, workspace.projectId), { recursive: true });
  fs.writeFileSync(path.join(journalDir(workspace.root, workspace.projectId), 'txn-existing.json'), '{"sentinel":"original"}\n');
  // Replace the real coframe directory with a junction to the outside copy.
  fs.renameSync(dir, realCoframe);
  linkDirectory(realCoframe, dir);
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const projectBytes = fs.readFileSync(projectFile(workspace));
  const before = snapshotTree(realCoframe);

  assert.throws(
    () => writeJournal(workspace.root, workspace.projectId, txn),
    (error) => error.code === 'PATH_ESCAPE' || error.code === 'SYMLINK_REJECTED' || error.code === 'PATH_UNVERIFIABLE',
  );
  assert.deepEqual(snapshotTree(realCoframe), before, 'the junction target must not gain a journal file');
  assert.equal(
    fs.readFileSync(path.join(realCoframe, 'journal', 'txn-existing.json'), 'utf8'),
    '{"sentinel":"original"}\n',
  );
  assert.deepEqual(fs.readFileSync(projectFile(workspace)), projectBytes);
});

// ------------------------ RISK-22: duplicate ledger/sidecar and illegal order ---

test('RISK-22: duplicated ledger/sidecar steps and illegal order are refused with zero writes', () => {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  const stepOf = (kind) => txn.steps.find((step) => step.kind === kind);
  const duplicatedLedger = { ...txn, steps: [...txn.steps, stepOf('ledger')] };
  const duplicatedSidecar = { ...txn, steps: [...txn.steps, stepOf('sidecar')] };
  const illegalOrder = {
    ...txn,
    steps: [stepOf('project'), stepOf('sidecar'), stepOf('media-links'), stepOf('oplog'), stepOf('ledger')],
  };

  const files = [
    projectFile(workspace),
    path.join(coframeDir(workspace), 'idempotency.jsonl'),
    oplogPath(workspace.root, workspace.projectId),
    editStatePath(workspace.root, workspace.projectId),
    path.join(workspace.root, 'projects', workspace.projectId, 'media-links.json'),
  ];
  const before = snapshotFiles(files);
  const journalBefore = fs.existsSync(journalDir(workspace.root, workspace.projectId))
    ? fs.readdirSync(journalDir(workspace.root, workspace.projectId)).sort()
    : [];

  for (const bad of [duplicatedLedger, duplicatedSidecar, illegalOrder]) {
    assert.throws(
      () => writeJournal(workspace.root, workspace.projectId, bad),
      (error) => error.code === 'JOURNAL_SCHEMA_INVALID',
      'a structurally invalid step plan must be refused',
    );
  }
  assertSnapshotEqual(assert, snapshotFiles(files), before);
  const journalAfter = fs.existsSync(journalDir(workspace.root, workspace.projectId))
    ? fs.readdirSync(journalDir(workspace.root, workspace.projectId)).sort()
    : [];
  assert.deepEqual(journalAfter, journalBefore, 'no journal file may be written for a refused plan');
});
