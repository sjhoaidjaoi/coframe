import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  COMMAND_SCHEMA_VERSION,
  ERROR_CODES,
  RESULT_SCHEMA_VERSION,
  STATE_SCHEMA_VERSION,
  validateCommand,
} from '../src/command-schema.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import {
  appendOpLog,
  findAppliedCommand,
  loadEditState,
  readOpLog,
  recordApplied,
  saveEditState,
} from '../src/state-store.mjs';

function makeWorkspace() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-state-'));
  fs.mkdirSync(path.join(root, 'projects', 'p1'), { recursive: true });
  const project = {
    id: 'p1',
    name: 'State Fixture',
    schemaVersion: 15,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: { tracks: [{ id: 'v1', kind: 'video', order: 0 }], items: [], transitions: [], keyframes: [] },
  };
  fs.writeFileSync(path.join(root, 'projects', 'p1', 'project.json'), JSON.stringify(project, null, 2));
  return { root, project };
}

function command(overrides = {}) {
  const validated = validateCommand({
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: 'cmd-1',
    projectId: 'p1',
    expectedRevision: 0,
    operationType: 'setVolume',
    params: { itemId: 'c1', volumeDb: -6 },
    source: { kind: 'system', actor: 'test' },
    idempotencyKey: 'idem-1',
    ...overrides,
  });
  assert.equal(validated.ok, true, validated.message);
  return validated.command;
}

test('first read initializes revision 0 and persists the sidecar', () => {
  const { root, project } = makeWorkspace();
  const loaded = loadEditState(root, 'p1', project);
  assert.equal(loaded.state.revision, 0);
  assert.equal(loaded.drift, false);
  assert.equal(loaded.recovered, false);
  assert.ok(fs.existsSync(path.join(root, 'projects', 'p1', 'coframe', 'edit-state.json')));
  const log = readOpLog(root, 'p1');
  assert.equal(log[0].type, 'state-initialized');
});

test('an out-of-band timeline change advances the revision once', () => {
  const { root, project } = makeWorkspace();
  const first = loadEditState(root, 'p1', project);
  const edited = structuredClone(project);
  edited.timeline.items.push({
    id: 'c1',
    type: 'video',
    trackId: 'v1',
    from: 0,
    durationInFrames: 30,
    mediaId: 'm1',
  });
  const second = loadEditState(root, 'p1', edited);
  assert.equal(second.drift, true);
  assert.equal(second.previousRevision, first.state.revision);
  assert.equal(second.state.revision, 1);
  assert.equal(second.state.externalChangeCount, 1);
  assert.equal(readOpLog(root, 'p1').at(-1).type, 'external-change');

  // A later read with the same document must not keep bumping the revision.
  const third = loadEditState(root, 'p1', edited);
  assert.equal(third.drift, false);
  assert.equal(third.state.revision, 1);
});

test('an edit the projection cannot see still advances the revision', () => {
  const { root, project } = makeWorkspace();
  loadEditState(root, 'p1', project);
  const edited = structuredClone(project);
  edited.timeline.items.push({
    id: 'c1',
    type: 'video',
    trackId: 'v1',
    from: 0,
    durationInFrames: 30,
    mediaId: 'm1',
    transform: { x: 0, y: 0 },
  });
  const first = loadEditState(root, 'p1', edited);
  assert.equal(first.state.revision, 1);

  // The R00.2-R1 defect: transform.x is invisible to the projection digest.
  const moved = structuredClone(edited);
  moved.timeline.items[0].transform.x = 120;
  const second = loadEditState(root, 'p1', moved);
  assert.equal(second.drift, true, 'a transform change must be detected as an out-of-band edit');
  assert.equal(second.state.revision, 2);
});

test('applied command index replays identical content and refuses mismatches', () => {
  const { root, project } = makeWorkspace();
  const { state } = loadEditState(root, 'p1', project);
  const cmd = command();
  const result = {
    schemaVersion: RESULT_SCHEMA_VERSION,
    commandId: cmd.commandId,
    projectId: cmd.projectId,
    operationType: cmd.operationType,
    status: 'applied',
    code: ERROR_CODES.OK,
    message: 'setVolume applied',
    revisionBefore: 0,
    revisionAfter: 1,
    idempotentReplay: false,
    affected: { clipIds: ['c1'], linkedClipIds: ['c1'] },
    verification: { passed: true, checks: [] },
    inverse: { operationType: 'setVolume', params: { itemId: 'c1', volumeDb: 0 } },
    durationMs: 1,
    executedAt: new Date().toISOString(),
    txnId: 'txn-state-1',
  };
  const next = recordApplied(state, cmd, result);
  saveEditState(root, 'p1', next);

  // Same id, same key, same content -> replay.
  const replay = findAppliedCommand(next, cmd);
  assert.equal(replay.duplicate, true);
  assert.equal(replay.sameWork, true);

  // Same key, different commandId, identical content -> still the same work.
  const sameContentNewId = findAppliedCommand(next, command({ commandId: 'cmd-2' }));
  assert.equal(sameContentNewId.duplicate, true);
  assert.equal(sameContentNewId.sameWork, true);

  // Same id and key but different params -> must NOT be treated as a replay.
  const differentParams = findAppliedCommand(next, command({ params: { itemId: 'c1', volumeDb: -12 } }));
  assert.equal(differentParams.duplicate, true);
  assert.equal(differentParams.sameWork, false);
  assert.equal(differentParams.reason, 'command-id-content-mismatch');

  // Same key, different params -> conflict.
  const keyConflict = findAppliedCommand(
    next,
    command({ commandId: 'cmd-3', params: { itemId: 'c2', volumeDb: -3 } }),
  );
  assert.equal(keyConflict.sameWork, false);

  const fresh = findAppliedCommand(next, command({ commandId: 'cmd-4', idempotencyKey: 'idem-4' }));
  assert.equal(fresh.duplicate, false);
});

test('the op log appends without rewriting history', () => {
  const { root } = makeWorkspace();
  appendOpLog(root, 'p1', { type: 'a', revision: 0 });
  appendOpLog(root, 'p1', { type: 'b', revision: 1 });
  const entries = readOpLog(root, 'p1');
  assert.deepEqual(entries.map((entry) => entry.type), ['a', 'b']);
});

test('the recorded hash is the authoritative edit-state hash', () => {
  const { root, project } = makeWorkspace();
  const { state, hash } = loadEditState(root, 'p1', project);
  assert.equal(state.authoritativeHash, hash);
  assert.equal(state.hashVersion, EDIT_STATE_HASH_VERSION);
  assert.equal(hash, authoritativeEditStateHash(project));
});

test('a legacy v1 sidecar is migrated explicitly, not reset', () => {
  const { root, project } = makeWorkspace();
  const dir = path.join(root, 'projects', 'p1', 'coframe');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(
    path.join(dir, 'edit-state.json'),
    JSON.stringify(
      {
        schemaVersion: 'coframe.edit-state/v1',
        projectId: 'p1',
        revision: 7,
        timelineHash: 'sha256:legacy',
        appliedCommands: [],
        externalChangeCount: 2,
      },
      null,
      2,
    ),
  );
  const loaded = loadEditState(root, 'p1', project);
  assert.equal(loaded.migrated, true);
  assert.equal(loaded.state.revision, 7, 'migration must not reset the revision');
  assert.equal(loaded.state.schemaVersion, STATE_SCHEMA_VERSION);
  assert.equal(loaded.state.authoritativeHash, authoritativeEditStateHash(project));
  assert.equal(loaded.state.legacyTimelineHash, 'sha256:legacy');
  assert.equal(readOpLog(root, 'p1').at(-1).type, 'state-migrated');
});
