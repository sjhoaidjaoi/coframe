/**
 * R00.2.5-T02: batchEdit — one atomic transaction over the eight edit operations.
 *
 * These tests run against the real FreeCut action layer and a private temporary
 * workspace per test (F-01), never against `.tools/r00.2/workspace` or a real
 * user project. Pure contract checks (validation, size limits, references) run
 * without the bridge so they also cover machines without a workbench build.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { BATCH_MAX_OPERATIONS, COMMAND_SCHEMA_VERSION, ERROR_CODES, validateCommand } from '../src/command-schema.mjs';
import { EditCommandExecutor, FaultInjectionError } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import { createOwnerPrincipal, generateOwnerKey } from '../src/principal.mjs';
import { buildRecoveryPlan, createRecoveryGrant } from '../src/recovery-authorization.mjs';
import { toTimelineV1 } from '../src/timeline-v1.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';
import { createWorkspace, readLines, readStateFile } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const FREECUT_ROOT = process.env.COFRAAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const SKIP =
  process.env.COFRAAME_SKIP_INTEGRATION === '1' || !fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'));

const PROJECT_ID = 'p1';
const VIDEO = 'm-video';
const AUDIO = 'm-audio';
const A = 'clip-a';
const B = 'clip-b';
const C = 'clip-c';

function envelope({ commandId, operationType, params, expectedRevision, source, force, overrideReason, idempotencyKey }) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    source: source ?? { kind: 'ai', actor: 'r00.2.5-t02-batch', tool: 'node:test' },
    idempotencyKey: idempotencyKey ?? commandId,
    ...(force === undefined ? {} : { force }),
    ...(overrideReason === undefined ? {} : { overrideReason }),
  };
}

function batch({ commandId, expectedRevision, operations, source, force, overrideReason, batchId }) {
  return envelope({
    commandId,
    expectedRevision,
    operationType: 'batchEdit',
    params: { batchId: batchId ?? `batch-${commandId}`, operations },
    source,
    force,
    overrideReason,
  });
}

/** A 3-clip project (A|B|C, 6 s each with 2 s handles at both ends). */
async function seedProject(executor) {
  const clips = [
    { key: 'A', startFrame: 0 },
    { key: 'B', startFrame: 179 },
    { key: 'C', startFrame: 358 },
  ];
  const ids = {};
  let revision = 0;
  for (const clip of clips) {
    const result = await executor.execute(
      envelope({
        commandId: `seed-${clip.key}`,
        expectedRevision: revision,
        operationType: 'addClip',
        params: { mediaId: VIDEO, startFrame: clip.startFrame, sourceInFrame: 60, sourceOutFrame: 239 },
      }),
    );
    assert.equal(result.status, 'applied', `seed ${clip.key}: ${JSON.stringify(result)}`);
    revision += 1;
    // addClip assigns fresh ids; the first affected id is the video clip, the
    // second is its linked audio companion.
    ids[clip.key] = result.affected.clipIds[0];
  }
  return { revision, ids };
}

function clipIdsOfType(project, type) {
  return project.timeline.items.filter((item) => item.type === type);
}

function snapshot(root, projectId) {
  const projectFile = path.join(root, 'projects', projectId, 'project.json');
  const oplog = path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl');
  return {
    project: fs.readFileSync(projectFile, 'utf8'),
    oplog: fs.existsSync(oplog) ? fs.readFileSync(oplog, 'utf8') : '',
    state: readStateFile(root, projectId),
  };
}

function mixedOperations(ids) {
  const { A, B, C } = ids;
  return [
    // 1. move an existing clip out of the way
    { opId: 'mv-c', operationType: 'moveClip', params: { itemId: C, startFrame: 900 } },
    // 2. add a clip
    { opId: 'add-d', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 540, sourceInFrame: 60, sourceOutFrame: 239 } },
    // 3. add another clip, then trim it
    { opId: 'add-e', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 360, sourceInFrame: 60, sourceOutFrame: 239 } },
    // 4. trim the clip created above through a real id produced earlier
    { opId: 'trim-e', operationType: 'trimClip', params: { itemId: '@add-e.clipIds.0', edge: 'end', change: 'shrink', frames: 60 } },
    // 5. split the clip added in step 2
    { opId: 'split-d', operationType: 'splitClip', params: { itemId: '@add-d.clipIds.0', frame: 600 } },
    // 6. remove the second half of that split
    { opId: 'rm-d2', operationType: 'removeClip', params: { itemIds: ['@split-d.clipIds.1'] } },
    // 7. gain change on a video clip
    { opId: 'vol-b', operationType: 'setVolume', params: { itemId: B, volumeDb: -6 } },
    // 8. subtitle over the opening shot (forces an overlay track)
    { opId: 'text-1', operationType: 'addText', params: { text: '河北师范大学', startFrame: 30, durationInFrames: 90 } },
    // 9. crossfade on the untouched A|B cut
    { opId: 'xfade', operationType: 'addTransition', params: { leftClipId: A, rightClipId: B, type: 'crossfade', durationInFrames: 15 } },
    // 10. audio bed
    { opId: 'add-f', operationType: 'addClip', params: { mediaId: AUDIO, trackId: 'track-a1', startFrame: 1200, sourceInFrame: 0, sourceOutFrame: 299 } },
    // 11. gain change on the audio bed
    { opId: 'vol-f', operationType: 'setVolume', params: { itemId: '@add-f.clipIds.0', volumeDb: -3 } },
    // 12. subtitle in a free window of the video track
    { opId: 'text-2', operationType: 'addText', params: { text: '怀天下，求真知', startFrame: 660, durationInFrames: 90 } },
    // 13. gain change on the moved clip
    { opId: 'vol-c', operationType: 'setVolume', params: { itemId: C, volumeDb: -12 } },
  ];
}

// ---------------------------------------------------------------------------
// Pure contract checks (no bridge needed)
// ---------------------------------------------------------------------------

test('batchEdit validation: empty, oversized, nested, lock and unknown operations are refused', () => {
  const base = { batchId: 'b-1', operations: [] };
  const validate = (params, extra = {}) =>
    validateCommand(
      envelope({ commandId: 'c-validate', operationType: 'batchEdit', params, expectedRevision: 1, ...extra }),
    );

  assert.equal(validate(base).code, ERROR_CODES.BATCH_INVALID, 'empty batch');
  assert.equal(
    validate({ batchId: 'b-1', operations: [{ operationType: 'batchEdit', params: { batchId: 'inner', operations: [] } }] }).code,
    ERROR_CODES.BATCH_INVALID,
    'nested batch',
  );
  assert.equal(
    validate({ batchId: 'b-1', operations: [{ operationType: 'lockItems', params: { items: [{ itemId: A }] } }] }).code,
    ERROR_CODES.LOCK_REQUIRES_HUMAN,
    'embedded lock mutation',
  );
  assert.equal(
    validate({ batchId: 'b-1', operations: [{ operationType: 'removeTransition', params: {} }] }).code,
    ERROR_CODES.UNSUPPORTED_OPERATION,
    'unknown operation',
  );
  assert.equal(
    validate({
      batchId: 'b-1',
      operations: [
        { opId: 'dup', operationType: 'setVolume', params: { itemId: A, volumeDb: -1 } },
        { opId: 'dup', operationType: 'setVolume', params: { itemId: B, volumeDb: -1 } },
      ],
    }).code,
    ERROR_CODES.BATCH_INVALID,
    'duplicate operation id',
  );
  assert.equal(
    validate({
      batchId: 'b-1',
      operations: [{ opId: 'later', operationType: 'trimClip', params: { itemId: '@later.clipIds.0', edge: 'end', change: 'shrink', frames: 1 } }],
    }).code,
    ERROR_CODES.BATCH_INVALID,
    'self reference',
  );
  assert.equal(
    validate({
      batchId: 'b-1',
      operations: [
        { opId: 'first', operationType: 'trimClip', params: { itemId: '@second.clipIds.0', edge: 'end', change: 'shrink', frames: 1 } },
        { opId: 'second', operationType: 'trimClip', params: { itemId: '@first.clipIds.0', edge: 'end', change: 'shrink', frames: 1 } },
      ],
    }).code,
    ERROR_CODES.BATCH_INVALID,
    'forward reference',
  );
  assert.equal(
    validate({
      batchId: 'b-1',
      operations: [{ opId: 'bad', operationType: 'trimClip', params: { itemId: A, edge: 'end', change: 'shrink', frames: 0 } }],
    }).code,
    ERROR_CODES.TIMELINE_RANGE_INVALID,
    'invalid inner params are reported with the operation index',
  );

  const oversized = Array.from({ length: BATCH_MAX_OPERATIONS + 1 }, (_, index) => ({
    opId: `op-${index}`,
    operationType: 'setVolume',
    params: { itemId: A, volumeDb: -1 },
  }));
  assert.equal(validate({ batchId: 'b-1', operations: oversized }).code, ERROR_CODES.BATCH_TOO_LARGE);

  const exact = Array.from({ length: BATCH_MAX_OPERATIONS }, (_, index) => ({
    opId: `op-${index}`,
    operationType: 'setVolume',
    params: { itemId: A, volumeDb: -1 },
  }));
  assert.equal(validate({ batchId: 'b-1', operations: exact }).ok, true, 'exactly 200 operations is allowed');
});

test('batchEdit validation: the operation index is named in inner errors', () => {
  const result = validateCommand(
    envelope({
      commandId: 'c-inner',
      operationType: 'batchEdit',
      expectedRevision: 1,
      params: {
        batchId: 'b-inner',
        operations: [
          { opId: 'ok', operationType: 'setVolume', params: { itemId: A, volumeDb: -1 } },
          { opId: 'bad', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 0, sourceInFrame: 10 } },
        ],
      },
    }),
  );
  assert.equal(result.ok, false);
  assert.match(result.message, /operations\[1\]/);
  assert.match(result.message, /addClip/);
});

// ---------------------------------------------------------------------------
// Real action-layer integration
// ---------------------------------------------------------------------------

test('R00.2.5-T02: 13 mixed operations commit as one atomic batch', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
  try {
    const { revision, ids } = await seedProject(executor);
    const operations = mixedOperations(ids);
    const before = snapshot(ws.root, PROJECT_ID);
    assert.equal(before.state.revision, revision);
    assert.equal(before.state.appliedCommands.length, revision);

    const result = await executor.execute(
      batch({ commandId: 'batch-main', expectedRevision: revision, operations }),
    );
    assert.equal(result.status, 'applied', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.OK);
    assert.equal(result.revisionBefore, revision);
    assert.equal(result.revisionAfter, revision + 1);
    assert.ok(result.affected.clipIds.length >= 4, 'the batch reports the clips it created');
    assert.ok(result.verification.passed);

    const project = loadProjectDocument(ws.root, PROJECT_ID).project;
    const timeline = toTimelineV1(project);
    const texts = timeline.clips.filter((clip) => clip.kind === 'text');
    assert.equal(texts.length, 2);
    assert.deepEqual(texts.map((clip) => clip.text.content).sort(), ['怀天下，求真知', '河北师范大学'].sort());
    assert.equal(timeline.transitions.length, 1);
    assert.equal(timeline.transitions[0].type, 'crossfade');

    const byId = (id) => timeline.clips.find((clip) => clip.id === id);
    assert.equal(byId(ids.B).volumeDb, -6);
    assert.equal(byId(ids.C).volumeDb, -12);
    assert.equal(byId(ids.C).timeline.startFrame, 900);
    // E was created at 360 and trimmed by 60 frames through a reference.
    const eClip = timeline.clips.find((clip) => clip.kind === 'video' && clip.timeline.startFrame === 360);
    assert.ok(eClip, 'the trimmed clip starts at 360');
    assert.equal(eClip.timeline.durationFrames, 119);
    // D was split at 600 and its second half removed through a reference.
    assert.equal(timeline.clips.filter((clip) => clip.kind === 'video' && clip.timeline.startFrame >= 540 && clip.timeline.startFrame < 720).length, 1);
    assert.equal(timeline.clips.filter((clip) => clip.kind === 'video' && clip.timeline.startFrame === 600).length, 0);

    // No overlaps on either track.
    for (const track of timeline.tracks) {
      const clips = timeline.clips
        .filter((clip) => clip.trackId === track.id)
        .sort((a, b) => a.timeline.startFrame - b.timeline.startFrame);
      for (let index = 1; index < clips.length; index += 1) {
        assert.ok(clips[index - 1].timeline.endFrame <= clips[index].timeline.startFrame, `overlap on ${track.id}`);
      }
    }

    const after = snapshot(ws.root, PROJECT_ID);
    assert.equal(after.state.revision, revision + 1);
    assert.equal(after.state.appliedCommands.length, revision + 1);
    // Exactly one transaction appended: one command-applied + one command-result.
    const applied = readLines(path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'oplog.jsonl')).filter(
      (entry) => entry.type === 'command-applied' && entry.commandId === 'batch-main',
    );
    assert.equal(applied.length, 1);
    assert.equal(applied[0].batch.batchId, 'batch-batch-main');
    assert.equal(applied[0].batch.operations.length, operations.length);
    assert.deepEqual(applied[0].batch.operations.map((op) => op.operationType), operations.map((op) => op.operationType));

    // Idempotent replay of the whole batch: same revision, no duplicate text.
    const replay = await executor.execute(
      batch({ commandId: 'batch-main', expectedRevision: revision, operations }),
    );
    assert.equal(replay.replay?.marker, 'idempotent_replay', JSON.stringify(replay));
    assert.equal(replay.result?.status, 'applied');
    const afterReplay = snapshot(ws.root, PROJECT_ID);
    assert.equal(afterReplay.state.revision, revision + 1);
    assert.equal(toTimelineV1(loadProjectDocument(ws.root, PROJECT_ID).project).clips.filter((clip) => clip.kind === 'text').length, 2);

    // Same batchId under a different commandId is a conflict, not a second run.
    const duplicateBatch = await executor.execute(
      batch({
        commandId: 'batch-other',
        batchId: 'batch-batch-main',
        expectedRevision: revision + 1,
        operations,
      }),
    );
    assert.equal(duplicateBatch.status, 'rejected');
    assert.equal(duplicateBatch.code, ERROR_CODES.DUPLICATE_COMMAND);
    // Same commandId with different content is an idempotency conflict. The
    // EditCommand/v1 error set has no dedicated idempotency code, so the
    // executor reports DUPLICATE_COMMAND with an "idempotency conflict" reason.
    const changed = await executor.execute(
      batch({
        commandId: 'batch-main',
        expectedRevision: revision,
        operations: operations.slice(0, 3),
      }),
    );
    assert.equal(changed.status, 'rejected');
    assert.equal(changed.code, ERROR_CODES.DUPLICATE_COMMAND);
    assert.match(changed.message, /idempotency conflict/);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: a failing operation leaves zero partial edits', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
  try {
    const { revision, ids } = await seedProject(executor);
    const before = snapshot(ws.root, PROJECT_ID);

    // The first operation is perfectly valid; the second would overlap clip A.
    const result = await executor.execute(
      batch({
        commandId: 'batch-fail',
        expectedRevision: revision,
        operations: [
          { opId: 'ok-add', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 1200, sourceInFrame: 60, sourceOutFrame: 239 } },
          { opId: 'bad-add', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 100, sourceInFrame: 60, sourceOutFrame: 239 } },
          { opId: 'ok-vol', operationType: 'setVolume', params: { itemId: ids.C, volumeDb: -9 } },
        ],
      }),
    );
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.revisionBefore, revision);
    assert.equal(result.revisionAfter, revision);
    assert.equal(result.verification.passed, false);
    assert.match(result.message, /operation 2\/3 \(bad-add addClip\)/);

    const after = snapshot(ws.root, PROJECT_ID);
    assert.equal(after.project, before.project, 'project.json is byte-identical');
    // A rejected attempt is audited as `command-rejected`; it must never appear
    // as a committed `command-applied` entry.
    const afterEntries = readLines(path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'oplog.jsonl'));
    assert.equal(
      afterEntries.filter((entry) => entry.type === 'command-applied' && entry.commandId === 'batch-fail').length,
      0,
      'the rejected batch was never committed',
    );
    assert.equal(
      afterEntries.filter((entry) => entry.type === 'command-applied').length,
      before.state.appliedCommands.length,
      'no operation was applied',
    );
    assert.equal(after.state.revision, before.state.revision);
    assert.equal(after.state.authoritativeHash, before.state.authoritativeHash);
    assert.equal(after.state.appliedCommands.length, before.state.appliedCommands.length);
    // The valid first operation was also rolled back: no clip at 1200, C unchanged.
    const project = loadProjectDocument(ws.root, PROJECT_ID).project;
    assert.equal(toTimelineV1(project).clips.filter((clip) => clip.timeline.startFrame === 1200).length, 0);
    assert.equal(toTimelineV1(project).clips.filter((clip) => clip.timeline.startFrame === 100).length, 0);
    assert.equal(toTimelineV1(project).clips.find((clip) => clip.id === ids.C).timeline.startFrame, 358);

    // The project is still usable afterwards, at the same revision.
    const followUp = await executor.execute(
      envelope({
        commandId: 'after-fail',
        expectedRevision: revision,
        operationType: 'setVolume',
        params: { itemId: ids.C, volumeDb: -9 },
      }),
    );
    assert.equal(followUp.status, 'applied', JSON.stringify(followUp));
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02-R1: a batch failing on its third operation rolls back byte-for-byte', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
  const raw = (file) => (fs.existsSync(file) ? fs.readFileSync(file) : null);
  try {
    const { revision, ids } = await seedProject(executor);
    const projectFile = path.join(ws.root, 'projects', PROJECT_ID, 'project.json');
    const stateFile = path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'edit-state.json');
    const failuresDir = path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'journal');
    const before = {
      project: raw(projectFile),
      state: raw(stateFile),
      locks: readStateFile(ws.root, PROJECT_ID).locks,
      applied: readStateFile(ws.root, PROJECT_ID).appliedCommands.length,
    };

    // Operations 1 and 2 are legal and take effect on a temporary timeline; the
    // third one is refused by the action layer (it would overlap clip A), so the
    // rollback must undo two real intermediate edits, not a no-op.
    const command = batch({
      commandId: 'batch-third-fail',
      expectedRevision: revision,
      operations: [
        { opId: 'ok-add-1', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 1200, sourceInFrame: 60, sourceOutFrame: 239 } },
        { opId: 'ok-vol-2', operationType: 'setVolume', params: { itemId: ids.C, volumeDb: -9 } },
        { opId: 'bad-add-3', operationType: 'addClip', params: { mediaId: VIDEO, startFrame: 100, sourceInFrame: 60, sourceOutFrame: 239 } },
      ],
    });
    const result = await executor.execute(command);
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.VERIFICATION_FAILED);
    assert.equal(result.revisionBefore, revision);
    assert.equal(result.revisionAfter, revision);
    assert.equal(result.verification.passed, false);
    assert.match(result.message, /operation 3\/3 \(bad-add-3 addClip\)/);

    // 1-2. project.json and edit-state.json are byte-identical.
    assert.ok(before.project.equals(raw(projectFile)), 'project.json is byte-identical');
    assert.ok(before.state.equals(raw(stateFile)), 'edit-state.json is byte-identical');
    // 3. LockSet identical, 4. revision did not move, 5. no committed command.
    const afterState = readStateFile(ws.root, PROJECT_ID);
    assert.deepEqual(afterState.locks, before.locks, 'the lock set is unchanged');
    assert.equal(afterState.revision, revision);
    assert.equal(afterState.appliedCommands.length, before.applied);
    assert.equal(afterState.authoritativeHash, readStateFile(ws.root, PROJECT_ID).authoritativeHash);
    const applied = readLines(path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'oplog.jsonl')).filter(
      (entry) => entry.type === 'command-applied' && entry.commandId === 'batch-third-fail',
    );
    assert.equal(applied.length, 0, 'the refused batch left no committed command');
    // 6. no partial timeline edit, 7. no duplicated clip/text/transition.
    const timeline = toTimelineV1(loadProjectDocument(ws.root, PROJECT_ID).project);
    assert.equal(timeline.clips.filter((clip) => clip.timeline.startFrame === 1200).length, 0, 'the first temporary edit was rolled back');
    assert.equal(timeline.clips.find((clip) => clip.id === ids.C).volumeDb, 0, 'the second temporary edit was rolled back');
    assert.equal(timeline.clips.filter((clip) => clip.kind === 'text').length, 0);
    assert.equal(timeline.transitions.length, 0);

    // The refusal is auditable but the valid journal of earlier commands stays.
    assert.ok(fs.statSync(path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'oplog.jsonl')).size > 0);
    if (fs.existsSync(failuresDir)) {
      const leftovers = fs.readdirSync(failuresDir).filter((name) => name.includes('batch-third-fail'));
      assert.equal(leftovers.length, 0, 'no transaction journal is left behind for a refused batch');
    }

    // Replaying the refused batch is refused again, even with the same bytes.
    const replay = await executor.execute(command);
    assert.equal(replay.status, 'rejected', JSON.stringify(replay));
    assert.ok(before.project.equals(raw(projectFile)), 'project.json is still byte-identical after the replay');
    assert.ok(before.state.equals(raw(stateFile)), 'edit-state.json is still byte-identical after the replay');

    // 8. a later legal edit still applies at the same revision.
    const followUp = await executor.execute(
      envelope({
        commandId: 'after-third-fail',
        expectedRevision: revision,
        operationType: 'setVolume',
        params: { itemId: ids.C, volumeDb: -9 },
      }),
    );
    assert.equal(followUp.status, 'applied', JSON.stringify(followUp));
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revision + 1);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: a crash after the journal is recovered exactly once', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
  try {
    const { revision, ids } = await seedProject(executor);

    let fired = 0;
    const crashing = new EditCommandExecutor({
      workspaceRoot: ws.root,
      freecutRoot: FREECUT_ROOT,
      bridge,
      faultHook: (point) => {
        if (point === 'after-journal' && fired === 0) {
          fired += 1;
          throw new FaultInjectionError(`test crash at ${point}`);
        }
      },
    });
    const command = batch({ commandId: 'batch-crash', expectedRevision: revision, operations: mixedOperations(ids) });
    await assert.rejects(() => crashing.execute(command), FaultInjectionError);
    assert.equal(fired, 1);

    // The prepared journal is the only evidence; the project is still at `before`.
    const projectMid = loadProjectDocument(ws.root, PROJECT_ID).project;
    assert.equal(toTimelineV1(projectMid).clips.filter((clip) => clip.kind === 'text').length, 0);

    // Recovery applies the whole transaction, then a retry replays.
    // R00.2.5-T02-R2: recovery is owner-only; the AI executor above can no longer
    // perform it, so this test signs a single-use owner grant like the console.
    const owner = createOwnerPrincipal({ actor: 'owner-batch-recovery', key: generateOwnerKey() });
    const ownerExecutor = new EditCommandExecutor({
      workspaceRoot: ws.root,
      freecutRoot: FREECUT_ROOT,
      bridge,
      principal: owner,
    });
    const plan = buildRecoveryPlan(ws.root, PROJECT_ID);
    await ownerExecutor.recover(PROJECT_ID, { authorization: createRecoveryGrant({ principal: owner, plan }) });
    const project = loadProjectDocument(ws.root, PROJECT_ID).project;
    assert.equal(toTimelineV1(project).clips.filter((clip) => clip.kind === 'text').length, 2);
    assert.equal(project.timeline.transitions.length, 1);
    const state = readStateFile(ws.root, PROJECT_ID);
    assert.equal(state.revision, revision + 1);

    const retry = await executor.execute(command);
    assert.equal(retry.replay?.marker, 'idempotent_replay');
    assert.equal(toTimelineV1(loadProjectDocument(ws.root, PROJECT_ID).project).clips.filter((clip) => clip.kind === 'text').length, 2);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: a stale revision refuses the whole batch before any action', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
  try {
    const { revision, ids } = await seedProject(executor);
    const before = snapshot(ws.root, PROJECT_ID);
    const result = await executor.execute(
      batch({ commandId: 'batch-stale', expectedRevision: revision - 1, operations: mixedOperations(ids) }),
    );
    assert.equal(result.status, 'rejected');
    assert.equal(result.code, ERROR_CODES.REVISION_CONFLICT);
    assert.equal(snapshot(ws.root, PROJECT_ID).project, before.project);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});
