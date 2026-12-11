/**
 * R00.2.4 integration test: six real editing operations against the fixed
 * FreeCut workbench, plus rejection paths, revision protection, idempotency,
 * manual/structured alternation and reload-from-disk.
 *
 * This test launches one real Chrome page against the built FreeCut harness and
 * drives `window.freecut.editProject` (the real timeline action layer). It needs
 * `.tools/freecut-upstream/dist/headless.html`; set COFRAME_SKIP_INTEGRATION=1 to
 * skip on machines without a workbench build.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import { readOpLog } from '../src/state-store.mjs';
import { authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { timelineStateHash, toTimelineV1 } from '../src/timeline-v1.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const WORKSPACE = process.env.COFRAME_INTEGRATION_WORKSPACE
  ? path.resolve(process.env.COFRAME_INTEGRATION_WORKSPACE)
  : path.join(REPO_ROOT, '.tools', 'r00.2', 'workspace');
const FREECUT_ROOT = process.env.COFRAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const PROJECT_ID = process.env.COFRAME_INTEGRATION_PROJECT ?? 'r002-itest';
const SKIP = process.env.COFRAME_SKIP_INTEGRATION === '1';

const MEDIA_ID = 'hoian-arrival';
const AUDIO_MEDIA_ID = 'music-light-audio';

function seedProject() {
  const dir = path.join(WORKSPACE, 'projects', PROJECT_ID);
  fs.mkdirSync(dir, { recursive: true });
  const project = {
    id: PROJECT_ID,
    name: 'R00.2 Integration',
    description: 'Six real edit commands against the FreeCut action layer',
    createdAt: Date.now(),
    updatedAt: Date.now(),
    duration: 0,
    schemaVersion: 15,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: {
      tracks: [
        { id: 'track-v1', name: 'V1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 0, kind: 'video', syncLock: true, volume: 0, items: [] },
        { id: 'track-a1', name: 'A1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 1, kind: 'audio', syncLock: true, volume: 0, items: [] },
      ],
      items: [],
      currentFrame: 0,
      zoomLevel: 1,
      transitions: [],
      keyframes: [],
      masterBusDb: 0,
    },
  };
  fs.writeFileSync(path.join(dir, 'project.json'), JSON.stringify(project, null, 2));
  fs.writeFileSync(
    path.join(dir, 'media-links.json'),
    JSON.stringify({ version: '1.0', mediaIds: [{ id: MEDIA_ID, addedAt: Date.now() }, { id: AUDIO_MEDIA_ID, addedAt: Date.now() + 1 }] }, null, 2),
  );
  // Remove any stale sidecar so the test starts at revision 0.
  fs.rmSync(path.join(dir, 'coframe'), { recursive: true, force: true });
}

let commandSeq = 0;
function command({ operationType, params, expectedRevision }) {
  commandSeq += 1;
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: `itest-cmd-${String(commandSeq).padStart(3, '0')}`,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    // This integration test drives the versioned command layer from the automation
    // (AI) entry, so every command is issued as `source.kind: 'ai'`. Trusted human
    // authority is exercised separately in trusted-authority.test.mjs.
    source: { kind: 'ai', actor: 'r00.2-integration', tool: 'node:test' },
    idempotencyKey: `itest-idem-${String(commandSeq).padStart(3, '0')}`,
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
        `${label}: clips overlap on ${track.id} (${clips[index - 1].id} vs ${clips[index].id})`,
      );
    }
  }
}

test('six real edit operations through the versioned command layer', { skip: SKIP ? 'COFRAME_SKIP_INTEGRATION=1' : false, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) {
    t.skip(`FreeCut harness not built at ${path.join(FREECUT_ROOT, 'dist')}`);
    return;
  }
  seedProject();
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: WORKSPACE, freecutRoot: FREECUT_ROOT, bridge });
  const applied = [];
  try {
    // --- 0. initial state -------------------------------------------------
    const initial = executor.readState(PROJECT_ID);
    assert.equal(initial.revision, 0);

    // --- 1. addClip A with an explicit source window ----------------------
    const addA = await executor.execute(
      command({ operationType: 'addClip', params: { mediaId: MEDIA_ID, startFrame: 0, sourceInFrame: 15, sourceOutFrame: 105 }, expectedRevision: 0 }),
    );
    assert.equal(addA.status, 'applied', addA.message);
    assert.equal(addA.revisionAfter, 1);
    applied.push(addA);
    let timeline = toTimelineV1(readProject());
    const pairA = timeline.linkedGroups.find((group) => group.clipIds.includes(addA.affected.clipIds[0]));
    assert.equal(pairA.clipIds.length, 2, 'addClip must create a linked video+audio pair');
    const videoA = timeline.clips.find((clip) => clip.id === addA.affected.clipIds.find((id) => timeline.clips.find((c) => c.id === id)?.kind === 'video'));
    const audioA = timeline.clips.find((clip) => clip.linkedGroupId === videoA.linkedGroupId && clip.kind === 'audio');
    assert.equal(videoA.timeline.startFrame, 0);
    assert.equal(videoA.timeline.durationFrames, 90);
    assert.equal(videoA.source.inFrame, 15);
    assert.equal(videoA.source.outFrame, 105);
    assert.equal(audioA.timeline.startFrame, 0);
    assert.equal(audioA.timeline.durationFrames, 90);
    assert.equal(audioA.source.inFrame, 15, 'linked audio must share the video source window');

    // --- 2. addClip B later on the same track -----------------------------
    const addB = await executor.execute(
      command({ operationType: 'addClip', params: { mediaId: MEDIA_ID, startFrame: 90, sourceInFrame: 300, sourceOutFrame: 390 }, expectedRevision: 1 }),
    );
    assert.equal(addB.status, 'applied', addB.message);
    assert.equal(addB.revisionAfter, 2);
    applied.push(addB);
    const videoB = toTimelineV1(readProject()).clips.find((clip) => clip.id === addB.affected.clipIds[0] && clip.kind === 'video');
    assert.equal(videoB.timeline.startFrame, 90);

    // --- 3. moveClip B, linked audio follows ------------------------------
    const move = await executor.execute(
      command({ operationType: 'moveClip', params: { itemId: videoB.id, startFrame: 180 }, expectedRevision: 2 }),
    );
    assert.equal(move.status, 'applied', move.message);
    timeline = toTimelineV1(readProject());
    const movedVideo = timeline.clips.find((clip) => clip.id === videoB.id);
    const movedAudio = timeline.clips.find((clip) => clip.linkedGroupId === movedVideo.linkedGroupId && clip.kind === 'audio');
    assert.equal(movedVideo.timeline.startFrame, 180);
    assert.equal(movedAudio.timeline.startFrame, 180);
    assert.equal(movedVideo.timeline.durationFrames, 90);

    // --- 4. splitClip A at frame 45 ---------------------------------------
    const split = await executor.execute(
      command({ operationType: 'splitClip', params: { itemId: videoA.id, frame: 45 }, expectedRevision: 3 }),
    );
    assert.equal(split.status, 'applied', split.message);
    timeline = toTimelineV1(readProject());
    const left = timeline.clips.find((clip) => clip.id === videoA.id);
    assert.equal(left.timeline.startFrame, 0);
    assert.equal(left.timeline.durationFrames, 45);
    const right = timeline.clips.find((clip) => clip.trackId === left.trackId && clip.timeline.startFrame === 45 && clip.kind === 'video');
    assert.ok(right, 'split must create a right-hand video clip at frame 45');
    assert.equal(right.timeline.durationFrames, 45);
    const rightAudio = timeline.clips.find((clip) => clip.trackId === movedAudio.trackId && clip.timeline.startFrame === 45 && clip.kind === 'audio');
    assert.ok(rightAudio, 'split must split the linked audio at the same frame');

    // --- 5. trimClip the right half in by 10 frames ------------------------
    const trim = await executor.execute(
      command({ operationType: 'trimClip', params: { itemId: right.id, edge: 'start', change: 'shrink', frames: 10 }, expectedRevision: 4 }),
    );
    assert.equal(trim.status, 'applied', trim.message);
    timeline = toTimelineV1(readProject());
    const trimmed = timeline.clips.find((clip) => clip.id === right.id);
    assert.equal(trimmed.timeline.startFrame, 55);
    assert.equal(trimmed.timeline.durationFrames, 35);
    assert.equal(trimmed.source.inFrame, right.source.inFrame + 10);

    // --- 6. setVolume on the trimmed audio ---------------------------------
    const trimmedAudio = toTimelineV1(readProject()).clips.find(
      (clip) => clip.linkedGroupId === trimmed.linkedGroupId && clip.kind === 'audio',
    );
    const volumeCommand = command({
      operationType: 'setVolume',
      params: { itemId: trimmedAudio.id, volumeDb: -6.5 },
      expectedRevision: 5,
    });
    const volume = await executor.execute(volumeCommand);
    assert.equal(volume.status, 'applied', volume.message);
    assert.equal(toTimelineV1(readProject()).clips.find((clip) => clip.id === trimmedAudio.id).volumeDb, -6.5);

    // --- 7. removeClip the trimmed pair (linked) ---------------------------
    const removal = await executor.execute(
      command({ operationType: 'removeClip', params: { itemId: trimmed.id }, expectedRevision: 6 }),
    );
    assert.equal(removal.status, 'applied', removal.message);
    assert.equal(removal.revisionAfter, 7);
    timeline = toTimelineV1(readProject());
    assert.equal(timeline.clips.some((clip) => clip.id === trimmed.id), false);
    assert.equal(timeline.clips.some((clip) => clip.id === trimmedAudio.id), false);
    assertNoOverlap(timeline, 'after remove');

    // --- 8. rejection paths leave the project untouched --------------------
    const mediaDur = JSON.parse(fs.readFileSync(path.join(WORKSPACE, 'media', MEDIA_ID, 'metadata.json'), 'utf8'));
    const sourceDuration = Math.round(mediaDur.duration * mediaDur.fps);
    const beforeRejected = fs.readFileSync(path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json'), 'utf8');
    const outOfBounds = await executor.execute(
      command({ operationType: 'addClip', params: { mediaId: MEDIA_ID, startFrame: 400, sourceInFrame: 0, sourceOutFrame: sourceDuration + 120 }, expectedRevision: 7 }),
    );
    assert.equal(outOfBounds.status, 'rejected');
    assert.equal(outOfBounds.code, ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS);

    const missingItem = await executor.execute(
      command({ operationType: 'moveClip', params: { itemId: 'no-such-clip', startFrame: 0 }, expectedRevision: 7 }),
    );
    assert.equal(missingItem.status, 'rejected');
    assert.equal(missingItem.code, ERROR_CODES.ITEM_NOT_FOUND);

    const missingMedia = await executor.execute(
      command({ operationType: 'addClip', params: { mediaId: 'no-such-media', startFrame: 0 }, expectedRevision: 7 }),
    );
    assert.equal(missingMedia.status, 'rejected');
    assert.equal(missingMedia.code, ERROR_CODES.MEDIA_NOT_FOUND);

    // Extending the tail past the media length is a pure source-bound violation.
    const extendPastSource = await executor.execute(
      command({ operationType: 'trimClip', params: { itemId: left.id, edge: 'end', change: 'extend', frames: 1200 }, expectedRevision: 7 }),
    );
    assert.equal(extendPastSource.status, 'rejected');
    assert.equal(extendPastSource.code, ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS);

    // Extending the head of a clip that starts at frame 0 is a timeline-bound violation.
    const extendBeforeZero = await executor.execute(
      command({ operationType: 'trimClip', params: { itemId: left.id, edge: 'start', change: 'extend', frames: 40 }, expectedRevision: 7 }),
    );
    assert.equal(extendBeforeZero.status, 'rejected');
    assert.equal(extendBeforeZero.code, ERROR_CODES.TIMELINE_RANGE_INVALID);

    const splitAtEdge = await executor.execute(
      command({ operationType: 'splitClip', params: { itemId: left.id, frame: 45 }, expectedRevision: 7 }),
    );
    assert.equal(splitAtEdge.status, 'rejected');
    assert.equal(splitAtEdge.code, ERROR_CODES.SPLIT_OUT_OF_RANGE);

    const badVolume = await executor.execute(
      command({ operationType: 'setVolume', params: { itemId: left.id, volumeDb: 40 }, expectedRevision: 7 }),
    );
    assert.equal(badVolume.status, 'rejected');
    assert.equal(badVolume.code, ERROR_CODES.COMMAND_INVALID);

    assert.equal(
      fs.readFileSync(path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json'), 'utf8'),
      beforeRejected,
      'rejections must not modify the project document',
    );
    assert.equal(executor.readState(PROJECT_ID).revision, 7, 'rejections must not advance the revision');

    // --- 9. revision conflict ---------------------------------------------
    const stale = await executor.execute(
      command({ operationType: 'setVolume', params: { itemId: left.id, volumeDb: 0 }, expectedRevision: 2 }),
    );
    assert.equal(stale.status, 'rejected');
    assert.equal(stale.code, ERROR_CODES.REVISION_CONFLICT);
    assert.equal(stale.revisionBefore, 7);

    // --- 10. idempotent replay of an applied command ----------------------
    const replay = await executor.execute(volumeCommand);
    assert.equal(replay.schemaVersion, 'coframe.edit-result-replay/v1');
    assert.equal(replay.replay.marker, 'idempotent_replay');
    assert.equal(replay.replay.idempotentReplay, true);
    assert.equal(replay.result.revisionAfter, volume.revisionAfter);
    assert.equal(executor.readState(PROJECT_ID).revision, 7);

    const keyReuse = await executor.execute({
      ...command({ operationType: 'setVolume', params: { itemId: left.id, volumeDb: -3 }, expectedRevision: 7 }),
      idempotencyKey: volumeCommand.idempotencyKey,
    });
    assert.equal(keyReuse.status, 'rejected');
    assert.equal(keyReuse.code, ERROR_CODES.DUPLICATE_COMMAND);

    // --- 11. manual (out-of-band) edit then continue with commands --------
    const beforeManual = executor.readState(PROJECT_ID);
    assert.equal(beforeManual.drift, false);
    const projected = toTimelineV1(readProject());
    const manualTarget = projected.clips.find((clip) => clip.kind === 'video');
    // Persist the manual edit the way the editor UI would (same document, same action layer).
    const manualDoc = JSON.parse(JSON.stringify(readProject()));
    // The editor UI moves a linked pair together, so the simulated manual edit
    // emits one moveItem per linked member — exactly what the UI drag does.
    const manualOps = projected.clips
      .filter((clip) => clip.linkedGroupId === manualTarget.linkedGroupId)
      .map((clip) => ({ op: 'moveItem', id: clip.id, from: clip.timeline.startFrame + 15 }));
    const direct = await bridge.apply({ project: manualDoc, ops: manualOps, media: [] });
    fs.writeFileSync(path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json'), JSON.stringify({ ...direct.project, updatedAt: Date.now() }, null, 2));

    const afterManual = executor.readState(PROJECT_ID);
    assert.equal(afterManual.drift, true, 'an out-of-band manual edit must be detected');
    assert.equal(afterManual.revision, 7, 'read-only state inspection must not advance revision');
    assert.equal(afterManual.requiresRecovery, true);

    const staleAfterManual = await executor.execute(
      command({ operationType: 'setVolume', params: { itemId: left.id, volumeDb: -1 }, expectedRevision: 7 }),
    );
    assert.equal(staleAfterManual.status, 'rejected');
    assert.equal(staleAfterManual.code, ERROR_CODES.REVISION_CONFLICT);

    const resumed = await executor.execute(
      command({ operationType: 'setVolume', params: { itemId: left.id, volumeDb: -1 }, expectedRevision: 8 }),
    );
    assert.equal(resumed.status, 'applied', resumed.message);
    assert.equal(resumed.revisionAfter, 9);

    // --- 12. inverse operation restores the previous value ----------------
    const prevVolume = toTimelineV1(readProject()).clips.find((clip) => clip.id === left.id).volumeDb;
    const inverseResult = await executor.execute({
      schemaVersion: COMMAND_SCHEMA_VERSION,
      commandId: 'itest-cmd-inverse',
      projectId: PROJECT_ID,
      expectedRevision: 9,
      operationType: 'setVolume',
      params: { itemId: left.id, volumeDb: 0 },
      source: { kind: 'system', actor: 'inverse-check', tool: 'node:test' },
      idempotencyKey: 'itest-idem-inverse',
    });
    assert.equal(inverseResult.status, 'applied', inverseResult.message);
    assert.equal(inverseResult.revisionAfter, 10);
    assert.notEqual(prevVolume, 0);
    assert.equal(toTimelineV1(readProject()).clips.find((clip) => clip.id === left.id).volumeDb, 0);

    // --- 13. reload from disk: document, hash and revision agree ----------
    const reloaded = readProject();
    const finalTimeline = toTimelineV1(reloaded);
    const finalState = executor.readState(PROJECT_ID);
    assert.equal(finalState.revision, 10);
    assert.equal(finalState.stateHash, authoritativeEditStateHash(reloaded));
    assert.equal(finalState.hashVersion, 'coframe.edit-state-hash/v2');
    assertNoOverlap(finalTimeline, 'final');
    for (const clip of finalTimeline.clips) {
      assert.equal(clip.timeline.endUs, clip.timeline.startUs + clip.timeline.durationUs);
    }
    for (const group of finalTimeline.linkedGroups) {
      const members = finalTimeline.clips.filter((clip) => group.clipIds.includes(clip.id));
      const starts = new Set(members.map((clip) => clip.timeline.startFrame));
      const durations = new Set(members.map((clip) => clip.timeline.durationFrames));
      assert.equal(starts.size, 1, `linked group ${group.id} drifted in start frame`);
      assert.equal(durations.size, 1, `linked group ${group.id} drifted in duration`);
    }

    // --- 14. op log is complete and append-only ---------------------------
    const log = readOpLog(WORKSPACE, PROJECT_ID);
    const appliedEntries = log.filter((entry) => entry.type === 'command-applied');
    const rejectedEntries = log.filter((entry) => entry.type === 'command-rejected');
    const externalEntries = log.filter((entry) => entry.type === 'external-change');
    // addClip x2, moveClip, splitClip, trimClip, setVolume, removeClip,
    // plus the resumed command after the manual edit and the inverse restore.
    assert.equal(appliedEntries.length, 9, 'every applied command must be logged');
    assert.ok(rejectedEntries.length >= 7);
    assert.equal(externalEntries.length, 1);
    for (const entry of appliedEntries) {
      assert.ok(entry.stateHash, 'applied entries must record the resulting state hash');
      assert.ok(entry.verification.passed, 'applied entries must record passing verification');
    }

    // --- 15. closing state summary for the evidence file ------------------
    const summary = {
      projectId: PROJECT_ID,
      revision: finalState.revision,
      clips: finalTimeline.clips.length,
      linkedGroups: finalTimeline.linkedGroups.length,
      tracks: finalTimeline.tracks.length,
      appliedCommands: appliedEntries.length,
      rejectedCommands: rejectedEntries.length,
      externalChanges: externalEntries.length,
      stateHash: finalState.stateHash,
    };
    fs.mkdirSync(path.join(REPO_ROOT, '.tools', 'r00.2', 'evidence'), { recursive: true });
    fs.writeFileSync(
      path.join(REPO_ROOT, '.tools', 'r00.2', 'evidence', 'integration-summary.json'),
      JSON.stringify(summary, null, 2),
    );
    t.diagnostic(JSON.stringify(summary));
  } finally {
    await executor.close();
    await bridge.close();
  }
});
