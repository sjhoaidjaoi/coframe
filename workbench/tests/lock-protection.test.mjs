/**
 * R00.2.5-T02: the human LockSet protects reviewed material from AI edits.
 *
 * Every test runs against the real FreeCut action layer in a private temporary
 * workspace (F-01) and drives the real command layer; nothing here inspects the
 * lock-set module in isolation.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES, validateCommand } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import { createOwnerPrincipal, generateOwnerKey, signOwnerCommand } from '../src/principal.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';
import { toTimelineV1 } from '../src/timeline-v1.mjs';
import { createWorkspace, readStateFile } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const FREECUT_ROOT = process.env.COFRAAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const SKIP =
  process.env.COFRAAME_SKIP_INTEGRATION === '1' || !fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'));

const PROJECT_ID = 'p1';
const VIDEO = 'm-video';

const AI = { kind: 'ai', actor: 'r00.2.5-t02-lock', tool: 'node:test' };
const HUMAN = { kind: 'human', actor: 'owner', tool: 'node:test' };

/**
 * R00.2.5-T02-R1: human authority is bound by the host entry, not by
 * `source.kind`. This executor simulates the owner console (it holds an owner
 * key and signs every human command); the payload alone grants nothing.
 */
const OWNER = createOwnerPrincipal({ actor: 'owner', key: generateOwnerKey() });
/** Sign the normalized command exactly as the owner console does. */
const owner = (command) => {
  const validated = validateCommand(command);
  assert.equal(validated.ok, true, JSON.stringify(validated));
  return signOwnerCommand(validated.command, OWNER);
};

function envelope({ commandId, operationType, params, expectedRevision, source, force, overrideReason }) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    source: source ?? AI,
    idempotencyKey: commandId,
    ...(force === undefined ? {} : { force }),
    ...(overrideReason === undefined ? {} : { overrideReason }),
  };
}

/** Three 179-frame shots (A|B|C) with linked audio companions and 2 s handles. */
async function seedProject(executor) {
  const starts = ['A', 'B', 'C'].map((key, index) => ({ key, startFrame: index * 179 }));
  const ids = {};
  let revision = 0;
  for (const clip of starts) {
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
    ids[clip.key] = result.affected.clipIds[0];
  }
  return { revision, ids };
}

function timelineOf(root) {
  return toTimelineV1(loadProjectDocument(root, PROJECT_ID).project);
}

function audioCompanionOf(root, videoId) {
  const timeline = timelineOf(root);
  const video = timeline.clips.find((clip) => clip.id === videoId);
  assert.ok(video?.linkedGroupId, 'the seeded clip has a linked audio companion');
  return timeline.clips.find((clip) => clip.linkedGroupId === video.linkedGroupId && clip.kind === 'audio');
}

async function lock(executor, root, items, revision) {
  const result = await executor.execute(
    owner(
      envelope({
        commandId: `lock-${revision}-${items.length}`,
        expectedRevision: revision,
        operationType: 'lockItems',
        params: { items },
        source: HUMAN,
      }),
    ),
  );
  assert.equal(result.status, 'applied', `lock: ${JSON.stringify(result)}`);
  return readStateFile(root, PROJECT_ID).revision;
}

test('R00.2.5-T02: a locked clip refuses every direct AI edit', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { ids } = await seedProject(executor);
    let revision = await lock(executor, ws.root, [{ itemId: ids.A }], 3);
    const before = fs.readFileSync(path.join(ws.root, 'projects', PROJECT_ID, 'project.json'), 'utf8');

    const edits = [
      ['remove-locked', 'removeClip', { itemIds: [ids.A] }],
      ['move-locked', 'moveClip', { itemId: ids.A, startFrame: 900 }],
      ['trim-locked', 'trimClip', { itemId: ids.A, edge: 'end', change: 'shrink', frames: 30 }],
      ['split-locked', 'splitClip', { itemId: ids.A, frame: 90 }],
      ['volume-locked', 'setVolume', { itemId: ids.A, volumeDb: -12 }],
    ];
    for (const [commandId, operationType, params] of edits) {
      const result = await executor.execute(
        envelope({ commandId, operationType, params, expectedRevision: revision }),
      );
      assert.equal(result.status, 'rejected', `${operationType}: ${JSON.stringify(result)}`);
      assert.equal(result.code, ERROR_CODES.LOCKED_RANGE_CONFLICT, operationType);
      assert.equal(result.revisionAfter, revision, `${operationType} must not bump the revision`);
      assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revision);
    }
    assert.equal(fs.readFileSync(path.join(ws.root, 'projects', PROJECT_ID, 'project.json'), 'utf8'), before);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: text and audio locks are honoured too', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { revision, ids } = await seedProject(executor);
    const textResult = await executor.execute(
      envelope({
        commandId: 'add-title',
        expectedRevision: revision,
        operationType: 'addText',
        params: { text: '河北师范大学', startFrame: 10, durationInFrames: 60 },
      }),
    );
    assert.equal(textResult.status, 'applied', JSON.stringify(textResult));
    const textId = textResult.affected.clipIds[0];
    const audio = audioCompanionOf(ws.root, ids.B);

    let current = await lock(executor, ws.root, [{ itemId: textId }, { itemId: audio.id }], revision + 1);

    for (const [commandId, operationType, params, expectedItem] of [
      ['rm-text', 'removeClip', { itemIds: [textId] }, textId],
      ['move-text', 'moveClip', { itemId: textId, startFrame: 40 }, textId],
      ['rm-audio', 'removeClip', { itemIds: [audio.id], linked: false }, audio.id],
      ['vol-audio', 'setVolume', { itemId: audio.id, volumeDb: -9 }, audio.id],
    ]) {
      const result = await executor.execute(
        envelope({ commandId, operationType, params, expectedRevision: current }),
      );
      assert.equal(result.status, 'rejected', `${commandId}: ${JSON.stringify(result)}`);
      assert.equal(result.code, ERROR_CODES.LOCKED_RANGE_CONFLICT);
      assert.ok(
        JSON.stringify(result.lockConflicts ?? []).includes(expectedItem),
        `${commandId} reports the locked item`,
      );
    }
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: a transition that rewrites a locked neighbour is refused', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { ids } = await seedProject(executor);
    const revision = await lock(executor, ws.root, [{ itemId: ids.B }], 3);

    // addTransition writes transitionIds onto both neighbours: the locked left
    // clip would change as a side effect, which post-edit verification catches.
    const result = await executor.execute(
      envelope({
        commandId: 'transition-over-locked',
        operationType: 'addTransition',
        params: { leftClipId: ids.A, rightClipId: ids.B, type: 'crossfade', durationInFrames: 15 },
        expectedRevision: revision,
      }),
    );
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.LOCKED_RANGE_CONFLICT);
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revision);
    assert.equal(timelineOf(ws.root).transitions.length, 0);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: a locked time range refuses writes inside the window', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { revision } = await seedProject(executor);
    const current = await lock(executor, ws.root, [{ trackId: 'track-v1', startFrame: 0, endFrame: 179 }], revision);

    const blocked = await executor.execute(
      envelope({
        commandId: 'add-in-range',
        operationType: 'addClip',
        params: { mediaId: VIDEO, startFrame: 100, sourceInFrame: 60, sourceOutFrame: 150 },
        expectedRevision: current,
      }),
    );
    assert.equal(blocked.status, 'rejected', JSON.stringify(blocked));
    assert.equal(blocked.code, ERROR_CODES.LOCKED_RANGE_CONFLICT);

    const allowed = await executor.execute(
      envelope({
        commandId: 'add-outside-range',
        operationType: 'addClip',
        params: { mediaId: VIDEO, startFrame: 1200, sourceInFrame: 60, sourceOutFrame: 150 },
        expectedRevision: current,
      }),
    );
    assert.equal(allowed.status, 'applied', JSON.stringify(allowed));
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: a batch touching a lock is refused as a whole', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { ids } = await seedProject(executor);
    const revision = await lock(executor, ws.root, [{ itemId: ids.A }], 3);
    const before = fs.readFileSync(path.join(ws.root, 'projects', PROJECT_ID, 'project.json'), 'utf8');

    const result = await executor.execute(
      envelope({
        commandId: 'batch-over-lock',
        operationType: 'batchEdit',
        params: {
          batchId: 'batch-over-lock',
          operations: [
            // valid on its own, would have moved C out of the way
            { opId: 'mv-c', operationType: 'moveClip', params: { itemId: ids.C, startFrame: 900 } },
            // hits the human lock
            { opId: 'vol-a', operationType: 'setVolume', params: { itemId: ids.A, volumeDb: -6 } },
            { opId: 'text-1', operationType: 'addText', params: { text: '河北师范大学', startFrame: 30, durationInFrames: 60 } },
          ],
        },
        expectedRevision: revision,
      }),
    );
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.LOCKED_RANGE_CONFLICT);
    assert.ok(result.verification.checks.some((check) => check.name.startsWith('batch:op:vol-a') && !check.passed));
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revision);
    assert.equal(fs.readFileSync(path.join(ws.root, 'projects', PROJECT_ID, 'project.json'), 'utf8'), before);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: locks persist across reopen and only a human unlock releases them', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const first = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { ids } = await seedProject(first);
    await lock(first, ws.root, [{ itemId: ids.B }], 3);
    await bridge.close?.();

    // A new process/bridge sees the same LockSet, still protected.
    const bridge2 = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
    const second = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge: bridge2, principal: OWNER });
    try {
      const state = readStateFile(ws.root, PROJECT_ID);
      assert.equal(state.locks.entries.length, 1);
      assert.equal(state.locks.entries[0].itemId, ids.B);
      const blocked = await second.execute(
        envelope({
          commandId: 'rm-b-after-reopen',
          operationType: 'removeClip',
          params: { itemIds: [ids.B] },
          expectedRevision: state.revision,
        }),
      );
      assert.equal(blocked.code, ERROR_CODES.LOCKED_RANGE_CONFLICT);

      const released = await second.execute(
        owner(
          envelope({
            commandId: 'unlock-b',
            operationType: 'unlockItems',
            params: { lockIds: [state.locks.entries[0].lockId] },
            expectedRevision: state.revision,
            source: HUMAN,
          }),
        ),
      );
      assert.equal(released.status, 'applied', JSON.stringify(released));
      const current = readStateFile(ws.root, PROJECT_ID);
      assert.equal(current.locks.entries.length, 0);

      const allowed = await second.execute(
        envelope({
          commandId: 'rm-b-unlocked',
          operationType: 'removeClip',
          params: { itemIds: [ids.B] },
          expectedRevision: current.revision,
        }),
      );
      assert.equal(allowed.status, 'applied', JSON.stringify(allowed));
    } finally {
      await bridge2.close?.();
    }
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('R00.2.5-T02: an AI caller cannot mint a lock override or take a lock', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge, principal: OWNER });
  try {
    const { revision, ids } = await seedProject(executor);

    const aiLock = await executor.execute(
      envelope({
        commandId: 'ai-lock',
        operationType: 'lockItems',
        params: { items: [{ itemId: ids.A }] },
        expectedRevision: revision,
        source: AI,
      }),
    );
    assert.equal(aiLock.status, 'rejected', JSON.stringify(aiLock));
    assert.equal(aiLock.code, ERROR_CODES.LOCK_REQUIRES_HUMAN);

    const current = await lock(executor, ws.root, [{ itemId: ids.A }], revision);

    // force=true is the only override path, and only a human may use it.
    const forged = await executor.execute(
      envelope({
        commandId: 'ai-force',
        operationType: 'removeClip',
        params: { itemIds: [ids.A] },
        expectedRevision: current,
        source: AI,
        force: true,
        overrideReason: 'the AI decided this shot is redundant',
      }),
    );
    assert.equal(forged.status, 'rejected', JSON.stringify(forged));
    assert.equal(forged.code, ERROR_CODES.LOCK_OVERRIDE_REQUIRES_HUMAN);

    // A human override is audited and allowed.
    const humanOverride = await executor.execute(
      owner(
        envelope({
          commandId: 'human-force',
          operationType: 'removeClip',
          params: { itemIds: [ids.A] },
          expectedRevision: current,
          source: HUMAN,
          force: true,
          overrideReason: 'owner decided the opening shot is no longer needed',
        }),
      ),
    );
    assert.equal(humanOverride.status, 'applied', JSON.stringify(humanOverride));
    // The override is recorded in the append-only owner audit, not just oplog.
    const audit = fs
      .readFileSync(path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'owner-authorizations.jsonl'), 'utf8')
      .trim()
      .split('\n')
      .map((line) => JSON.parse(line));
    assert.ok(
      audit.some((entry) => entry.commandId === 'human-force' && entry.force === true && entry.actor === 'owner'),
      JSON.stringify(audit),
    );
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});
