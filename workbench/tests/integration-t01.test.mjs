/**
 * R00.2.5-T01 integration test: real addText + addTransition through the
 * versioned command layer against the built FreeCut harness.
 *
 * Starts from an independent copy of the accepted 7-clip R00.2 project, runs
 * the two new commands through the real timeline action layer, and checks the
 * transaction properties the task book requires: positive revision change,
 * idempotent replay, same-commandId/different-params refusal, stale revision
 * refusal, save/reopen persistence and the inverse (undo) path.
 *
 * Needs `.tools/freecut-upstream/dist/headless.html`; set
 * COFRAME_SKIP_INTEGRATION=1 to skip on machines without a workbench build.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import { toTimelineV1 } from '../src/timeline-v1.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const WORKSPACE = path.join(REPO_ROOT, '.tools', 'r00.2.5-t01', 'itest');
const SOURCE = path.join(REPO_ROOT, '.tools', 'r00.2', 'owner-acceptance', '02-acceptance-workspace');
const FREECUT_ROOT = process.env.COFRAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const PROJECT_ID = 'r002-owner-undo-7';
const SKIP = process.env['COFRAME_SKIP_INTEGRATION'] === '1';
const LEFT_CLIP = 'cdb51891-00da-433c-a81f-f70fde9c13eb';
const RIGHT_CLIP = '6b3ee0e4-c338-4ed8-acd2-ca1273f3be37';
const TEXT_ID = 'text-t01-itest-text';

function seedWorkspace() {
  fs.rmSync(WORKSPACE, { recursive: true, force: true });
  fs.cpSync(SOURCE, WORKSPACE, { recursive: true });
}

function command({ commandId, operationType, params, expectedRevision, idempotencyKey }) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    source: { kind: 'ai', actor: 'r00.2.5-t01-integration', tool: 'node:test' },
    idempotencyKey: idempotencyKey ?? commandId,
  };
}

function readProject() {
  return loadProjectDocument(WORKSPACE, PROJECT_ID).project;
}

function assertNoOverlap(timeline, label) {
  for (const track of timeline.tracks) {
    const clips = timeline.clips
      .filter((clip) => clip.trackId === track.id)
      .sort((a, b) => a.timeline.startFrame - b.timeline.startFrame);
    for (let index = 1; index < clips.length; index += 1) {
      assert.ok(
        clips[index - 1].timeline.endFrame <= clips[index].timeline.startFrame,
        `${label}: clips overlap on ${track.id}`,
      );
    }
  }
}

test('addText and addTransition are real, idempotent and reload-safe', { skip: SKIP ? 'COFRAME_SKIP_INTEGRATION=1' : false, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) {
    t.skip(`FreeCut harness not built at ${path.join(FREECUT_ROOT, 'dist')}`);
    return;
  }
  seedWorkspace();
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: WORKSPACE, freecutRoot: FREECUT_ROOT, bridge });
  try {
    // --- 0. accepted 7-clip start state -----------------------------------
    const initial = executor.readState(PROJECT_ID);
    assert.equal(initial.revision, 9);
    const startTimeline = toTimelineV1(readProject());
    assert.equal(startTimeline.clips.length, 7);
    assert.equal(startTimeline.tracks.length, 3);

    // --- 1. addText creates an overlay track and a real TextItem ----------
    const addText = await executor.execute(
      command({
        commandId: 'it01-addtext',
        operationType: 'addText',
        params: { text: '旅行中的第一站', startFrame: 10, durationInFrames: 60, fontSize: 96, color: '#ffffff' },
        expectedRevision: 9,
      }),
    );
    assert.equal(addText.status, 'applied', addText.message);
    assert.equal(addText.revisionAfter, 10);
    assert.equal(addText.idempotentReplay, false);
    assert.equal(addText.affected.clipIds.length, 1);
    let timeline = toTimelineV1(readProject());
    assert.equal(timeline.tracks.length, 4, 'addText must add its own overlay video track');
    assert.equal(timeline.clips.length, 8);
    const text = timeline.clips.find((clip) => clip.id === addText.affected.clipIds[0]);
    assert.equal(text.kind, 'text');
    assert.equal(text.timeline.startFrame, 10);
    assert.equal(text.timeline.durationFrames, 60);
    assert.equal(text.text.content, '旅行中的第一站');
    assert.equal(text.text.fontSize, 96);
    assert.equal(text.text.color, '#ffffff');
    const overlayTrack = timeline.tracks.find((track) => track.id === text.trackId);
    assert.equal(overlayTrack.kind, 'video');
    assert.equal(overlayTrack.order, -1);
    assertNoOverlap(timeline, 'after addText');
    const snapshotAfterText = JSON.stringify(timeline);

    // --- 2. replay is a no-op that reports the same revision --------------
    const replay = await executor.execute(
      command({
        commandId: 'it01-addtext',
        operationType: 'addText',
        params: { text: '旅行中的第一站', startFrame: 10, durationInFrames: 60, fontSize: 96, color: '#ffffff' },
        expectedRevision: 9,
      }),
    );
    assert.equal(replay.result.status, 'applied', replay.result.message);
    assert.equal(replay.replay.idempotentReplay, true);
    assert.equal(replay.result.revisionAfter, 10);
    assert.equal(JSON.stringify(toTimelineV1(readProject())), snapshotAfterText);

    // --- 3. same commandId with different params is refused ---------------
    const reused = await executor.execute(
      command({
        commandId: 'it01-addtext',
        operationType: 'addText',
        params: { text: '不同的文字', startFrame: 10, durationInFrames: 60 },
        expectedRevision: 10,
      }),
    );
    assert.equal(reused.status, 'rejected');
    assert.equal(reused.code, ERROR_CODES.DUPLICATE_COMMAND);
    assert.equal(JSON.stringify(toTimelineV1(readProject())), snapshotAfterText);

    // --- 4. addTransition creates a real crossfade between adjacent clips -
    const addTransition = await executor.execute(
      command({
        commandId: 'it01-addtransition',
        operationType: 'addTransition',
        params: { leftClipId: LEFT_CLIP, rightClipId: RIGHT_CLIP, type: 'crossfade', durationInFrames: 10, alignment: 0.5 },
        expectedRevision: 10,
      }),
    );
    assert.equal(addTransition.status, 'applied', addTransition.message);
    assert.equal(addTransition.revisionAfter, 11);
    timeline = toTimelineV1(readProject());
    assert.equal(timeline.transitions.length, 1);
    const transition = timeline.transitions[0];
    assert.equal(transition.leftClipId, LEFT_CLIP);
    assert.equal(transition.rightClipId, RIGHT_CLIP);
    assert.equal(transition.type, 'crossfade');
    assert.equal(transition.durationFrames, 10);
    assert.equal(transition.alignment, 0.5);
    assert.equal(transition.startFrame, 40, 'crossfade must start 5 frames before the cut');
    const left = timeline.clips.find((clip) => clip.id === LEFT_CLIP);
    const right = timeline.clips.find((clip) => clip.id === RIGHT_CLIP);
    assert.equal(left.timeline.startFrame, 0);
    assert.equal(left.timeline.durationFrames, 45);
    assert.equal(right.timeline.startFrame, 45);
    assert.equal(right.timeline.durationFrames, 35);
    assert.equal(timeline.clips.find((clip) => clip.text?.content === '旅行中的第一站').text.content, '旅行中的第一站');

    // --- 5. stale revision and invalid geometry do not touch the project --
    const stale = await executor.execute(
      command({
        commandId: 'it01-stale',
        operationType: 'addText',
        params: { text: '过期', startFrame: 0, durationInFrames: 10 },
        expectedRevision: 10,
      }),
    );
    assert.equal(stale.status, 'rejected');
    assert.equal(stale.code, ERROR_CODES.REVISION_CONFLICT);
    const nonAdjacent = await executor.execute(
      command({
        commandId: 'it01-bad-transition',
        operationType: 'addTransition',
        params: { leftClipId: LEFT_CLIP, rightClipId: 'e3d3a285-d3e8-4115-bde0-849efb3bb7b7', durationInFrames: 10 },
        expectedRevision: 11,
      }),
    );
    assert.equal(nonAdjacent.status, 'rejected');
    assert.equal(nonAdjacent.code, ERROR_CODES.TRANSITION_INVALID);
    assert.equal(executor.readState(PROJECT_ID).revision, 11);

    // --- 6. save/reopen: a fresh executor sees both edits ------------------
    const reopened = new EditCommandExecutor({ workspaceRoot: WORKSPACE, freecutRoot: FREECUT_ROOT });
    const reopenedState = reopened.readState(PROJECT_ID);
    assert.equal(reopenedState.revision, 11);
    const reloaded = toTimelineV1(readProject());
    assert.equal(reloaded.clips.length, 8);
    assert.equal(reloaded.transitions.length, 1);
    assert.equal(reloaded.clips.find((clip) => clip.text?.content === '旅行中的第一站').timeline.startFrame, 10);

    // --- 7. undo path: removeTransition is UI-only in this upstream ---------
    // The T01 contract exposes 8 operation types; transition removal has no
    // headless operation, so the command layer must refuse it instead of
    // pretending. The UI Ctrl+Z path is the only transition undo, and that is
    // why the owner acceptance must verify it in the browser.
    const undoTransition = await executor.execute(
      command({
        commandId: 'it01-undo-transition',
        operationType: 'removeTransition',
        params: { transitionId: transition.id },
        expectedRevision: 11,
      }),
    );
    assert.equal(undoTransition.status, 'rejected');
    assert.equal(undoTransition.code, ERROR_CODES.UNSUPPORTED_OPERATION);
    const undoText = await executor.execute(
      command({
        commandId: 'it01-undo-text',
        operationType: 'removeClip',
        params: { itemIds: [addText.affected.clipIds[0]], linked: false },
        expectedRevision: 11,
      }),
    );
    assert.equal(undoText.status, 'applied', undoText.message);
    const restored = toTimelineV1(readProject());
    assert.equal(restored.clips.length, 7);
    assert.equal(restored.transitions.length, 1, 'transition removal has no headless operation; it stays');
    assert.equal(restored.tracks.length, 4, 'headless has no removeTrack; the empty overlay track remains');
    assert.equal(
      restored.tracks.filter((track) => track.kind === 'video').length,
      2,
      'the empty overlay video track is expected to remain after undo',
    );
    assertNoOverlap(restored, 'after inverse');
  } finally {
    await bridge.close();
  }
});
