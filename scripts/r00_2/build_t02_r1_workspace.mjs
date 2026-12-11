/**
 * R00.2.5-T02-R1: build the real HEBTU campus acceptance projects through the
 * CoFrame command layer (never by hand-editing project.json).
 *
 * Output:
 *   .tools/r00.2.5-t02-r1/workspace/            real editable workspace
 *   .tools/r00.2.5-t02-r1/evidence/commands/    every command + result
 *   .tools/r00.2.5-t02-r1/evidence/projects.json timeline before/after per project
 *
 * The media is the single clean HEBTU aerial clip supplied by the owner
 * (originals/2121391a...mp4, 1280x720, 30 fps, HEVC, 64.2 s). Several projects
 * therefore use different time ranges of ONE source; this is recorded as
 * same-origin material, not as independent camera sources.
 *
 * Usage: node scripts/r00_2/build_t02_r1_workspace.mjs [--reset] [--build]
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION } from '../../workbench/src/command-schema.mjs';
import { EditCommandExecutor } from '../../workbench/src/executor.mjs';
import {
  createOwnerPrincipal,
  generateOwnerKey,
  signOwnerCommand,
} from '../../workbench/src/principal.mjs';
import { toTimelineV1 } from '../../workbench/src/timeline-v1.mjs';
import { loadProjectDocument } from '../../workbench/src/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const ROOT = path.join(REPO_ROOT, '.tools', 'r00.2.5-t02-r1');
const WORKSPACE = path.join(ROOT, 'workspace');
const EVIDENCE = path.join(ROOT, 'evidence');
const FREECUT_ROOT = path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const LIBRARY = path.join(REPO_ROOT, 'media_data', 'acceptance', 'HEBTU-Campus-V1');

const SOURCE = {
  assetId: '2121391a596afa9ee1d69342a702cb40',
  file: path.join(LIBRARY, 'originals', '2121391a596afa9ee1d69342a702cb40.mp4'),
  mediaId: 'hebtu-campus-aerial',
  fileName: 'hebtu-campus-aerial.mp4',
  duration: 64.2,
  width: 1280,
  height: 720,
  fps: 30,
  codec: 'hevc',
  audioCodec: 'aac',
};

const args = new Set(process.argv.slice(2));

// ---------------------------------------------------------------- workspace --
function seedWorkspace() {
  if (args.has('--reset')) fs.rmSync(WORKSPACE, { recursive: true, force: true });
  fs.mkdirSync(WORKSPACE, { recursive: true });
  const workspaceFile = path.join(WORKSPACE, '.freecut-workspace.json');
  if (!fs.existsSync(workspaceFile)) {
    fs.writeFileSync(workspaceFile, JSON.stringify({ schemaVersion: '2.0', createdAt: Date.now() }, null, 2));
  }
  const mediaDir = path.join(WORKSPACE, 'media', SOURCE.mediaId);
  fs.mkdirSync(mediaDir, { recursive: true });
  if (!fs.existsSync(path.join(mediaDir, SOURCE.fileName))) {
    fs.copyFileSync(SOURCE.file, path.join(mediaDir, SOURCE.fileName));
  }
  fs.writeFileSync(
    path.join(mediaDir, 'metadata.json'),
    JSON.stringify(
      {
        id: SOURCE.mediaId,
        storageType: 'workspace',
        fileName: SOURCE.fileName,
        fileSize: fs.statSync(SOURCE.file).size,
        fileLastModified: fs.statSync(SOURCE.file).mtimeMs,
        mimeType: 'video/mp4',
        duration: SOURCE.duration,
        width: SOURCE.width,
        height: SOURCE.height,
        fps: SOURCE.fps,
        codec: SOURCE.codec,
        bitrate: 1373025,
        audioCodec: SOURCE.audioCodec,
        audioCodecSupported: true,
        videoCodecSupported: true,
        tags: ['hebtu-campus-v1'],
        createdAt: Date.now(),
        updatedAt: Date.now(),
        keyframeTimestamps: [],
        coframeAssetId: SOURCE.assetId,
        coframeSource: 'originals/2121391a... (owner-supplied, local acceptance use)',
      },
      null,
      2,
    ),
  );
}

function projectSkeleton(id, name, description) {
  return {
    id,
    name,
    description,
    createdAt: Date.now(),
    updatedAt: Date.now(),
    duration: 0,
    schemaVersion: 15,
    // Native source resolution: the source is 1280x720, so the project is
    // 1280x720 too. Rendering it into a 1920x1080 timeline would be upscaling,
    // which the acceptance rules forbid for native-HD claims.
    metadata: { width: SOURCE.width, height: SOURCE.height, fps: SOURCE.fps },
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
}

function seedProject(id, name, description) {
  const dir = path.join(WORKSPACE, 'projects', id);
  fs.rmSync(path.join(dir, 'coframe'), { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'project.json'), JSON.stringify(projectSkeleton(id, name, description), null, 2));
  fs.writeFileSync(
    path.join(dir, 'media-links.json'),
    JSON.stringify({ version: '1.0', mediaIds: [{ id: SOURCE.mediaId, addedAt: Date.now() }] }, null, 2),
  );
}

// ------------------------------------------------------------------ commands --
let sequence = 0;
function command(projectId, operationType, params, expectedRevision, extra = {}) {
  sequence += 1;
  const id = extra.commandId ?? `t02r1-${String(sequence).padStart(4, '0')}`;
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: id,
    projectId,
    expectedRevision,
    operationType,
    params,
    source: extra.source ?? { kind: 'ai', actor: 'coframe-t02r1-builder', tool: 'scripts/r00_2/build_t02_r1_workspace.mjs' },
    idempotencyKey: extra.idempotencyKey ?? id,
    ...(extra.force === undefined ? {} : { force: extra.force }),
    ...(extra.overrideReason === undefined ? {} : { overrideReason: extra.overrideReason }),
  };
}

function writeCommandEvidence(projectId, record) {
  const dir = path.join(EVIDENCE, 'commands', projectId);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${String(record.index).padStart(2, '0')}-${record.commandId}.json`);
  fs.writeFileSync(file, JSON.stringify(record, null, 2));
  return path.relative(REPO_ROOT, file);
}

function timelineView(project) {
  const timeline = toTimelineV1(project);
  return {
    width: project.metadata.width,
    height: project.metadata.height,
    fps: project.metadata.fps,
    durationFrames: timeline.clips.reduce((max, clip) => Math.max(max, clip.timeline.endFrame), 0),
    clips: timeline.clips.map((clip) => ({
      id: clip.id,
      kind: clip.kind,
      trackId: clip.trackId,
      startFrame: clip.timeline.startFrame,
      endFrame: clip.timeline.endFrame,
      durationFrames: clip.timeline.durationFrames,
      text: clip.text?.content ?? null,
      volumeDb: clip.volumeDb ?? null,
    })),
    transitions: timeline.transitions,
  };
}

async function runCommands(executor, projectId, list) {
  const results = [];
  let revision = executor.readState(projectId).revision;
  for (const [index, spec] of list.entries()) {
    const envelope = command(projectId, spec.operationType, spec.params, revision, spec);
    const result = await executor.execute(envelope);
    const record = {
      index: index + 1,
      projectId,
      commandId: envelope.commandId,
      operationType: spec.operationType,
      params: spec.params,
      expectedRevision: revision,
      status: result.status,
      code: result.code,
      revisionBefore: result.revisionBefore,
      revisionAfter: result.revisionAfter,
      affected: result.affected ?? null,
      message: result.message ?? null,
      evidenceFile: null,
    };
    record.evidenceFile = writeCommandEvidence(projectId, record);
    results.push(record);
    if (result.status !== 'applied') {
      throw new Error(`${projectId} ${spec.operationType} rejected: ${result.code} ${result.message ?? ''}`);
    }
    revision = result.revisionAfter;
  }
  return results;
}

// FreeCut timeline frames are half-open [startFrame, endFrame); a 149-frame
// window therefore ends where the next clip may start (endFrame === next.start).
const clipOps = (mediaId) => [
  { operationType: 'addClip', params: { mediaId, startFrame: 0, sourceInFrame: 0, sourceOutFrame: 149 } },
  { operationType: 'addClip', params: { mediaId, startFrame: 149, sourceInFrame: 300, sourceOutFrame: 449 } },
  { operationType: 'addClip', params: { mediaId, startFrame: 298, sourceInFrame: 900, sourceOutFrame: 1049 } },
];

async function main() {
  fs.mkdirSync(EVIDENCE, { recursive: true });
  seedWorkspace();
  const bridge = await EditCommandExecutor.create({
    workspaceRoot: WORKSPACE,
    freecutRoot: FREECUT_ROOT,
    build: args.has('--build'),
  });
  const aiExecutor = bridge;
  const ownerKey = generateOwnerKey();
  const owner = createOwnerPrincipal({ actor: 'owner', key: ownerKey });
  const ownerExecutor = new EditCommandExecutor({
    workspaceRoot: WORKSPACE,
    freecutRoot: FREECUT_ROOT,
    bridge: bridge.bridge,
    principal: owner,
  });
  const evidence = { schemaVersion: 'coframe.t02r1-projects/v1', generatedAt: new Date().toISOString(), projects: {} };

  try {
    // ---------------------------------------------------------- 01 baseline --
    const p1 = 'heb01-baseline';
    seedProject(p1, 'HEBTU-01 baseline', 'Real HEBTU campus clips imported and trimmed through the command layer; no text, no transition');
    const before1 = timelineView(loadProjectDocument(WORKSPACE, p1).project);
    evidence.projects[p1] = { timelineBefore: before1, commands: await runCommands(aiExecutor, p1, clipOps(SOURCE.mediaId)) };
    evidence.projects[p1].timelineAfter = timelineView(loadProjectDocument(WORKSPACE, p1).project);

    // -------------------------------------------------------------- 02 text --
    const p2 = 'heb02-text';
    seedProject(p2, 'HEBTU-02 text', 'Same campus clips plus a real addText subtitle');
    evidence.projects[p2] = {
      commands: await runCommands(aiExecutor, p2, [
        ...clipOps(SOURCE.mediaId),
        { operationType: 'addText', params: { text: '河北师范大学', startFrame: 30, durationInFrames: 90 } },
      ]),
    };
    evidence.projects[p2].timelineAfter = timelineView(loadProjectDocument(WORKSPACE, p2).project);

    // -------------------------------------------------------- 03 transition --
    const p3 = 'heb03-transition';
    seedProject(p3, 'HEBTU-03 transition', 'Same campus clips plus one legal crossfade between the first two shots');
    evidence.projects[p3] = { commands: await runCommands(aiExecutor, p3, clipOps(SOURCE.mediaId)) };
    const p3Timeline = timelineView(loadProjectDocument(WORKSPACE, p3).project);
    const p3Clips = p3Timeline.clips
      .filter((clip) => clip.kind === 'video')
      .sort((a, b) => a.startFrame - b.startFrame);
    evidence.projects[p3].commands.push(
      ...(await runCommands(aiExecutor, p3, [
        {
          operationType: 'addTransition',
          params: { leftClipId: p3Clips[0].id, rightClipId: p3Clips[1].id, type: 'crossfade', durationInFrames: 15 },
        },
      ])),
    );
    evidence.projects[p3].timelineAfter = timelineView(loadProjectDocument(WORKSPACE, p3).project);

    // ------------------------------------------------------- 04 batch (12+) --
    const p4 = 'heb04-batch-edit';
    seedProject(p4, 'HEBTU-04 batch edit', '13 mixed operations committed as one atomic batchEdit');
    const seed4 = await runCommands(aiExecutor, p4, [
      { operationType: 'addClip', params: { mediaId: SOURCE.mediaId, startFrame: 0, sourceInFrame: 0, sourceOutFrame: 249 } },
      { operationType: 'addClip', params: { mediaId: SOURCE.mediaId, startFrame: 249, sourceInFrame: 600, sourceOutFrame: 849 } },
    ]);
    let revision4 = aiExecutor.readState(p4).revision;
    const ids4 = evidence.projects[p4] = { commands: seed4 };
    const videoIds = toTimelineV1(loadProjectDocument(WORKSPACE, p4).project)
      .clips.filter((clip) => clip.kind === 'video')
      .sort((a, b) => a.timeline.startFrame - b.timeline.startFrame)
      .map((clip) => clip.id);
    ids4.timelineBefore = timelineView(loadProjectDocument(WORKSPACE, p4).project);
    const batch = command(p4, 'batchEdit', {
      batchId: 'hebtu-batch-13',
      operations: [
          { opId: 'op-01-add-c', operationType: 'addClip', params: { mediaId: SOURCE.mediaId, startFrame: 498, sourceInFrame: 1200, sourceOutFrame: 1349 } },
          { opId: 'op-02-split-c', operationType: 'splitClip', params: { itemId: '@op-01-add-c.clipIds.0', frame: 568 } },
          { opId: 'op-03-rm-tail', operationType: 'removeClip', params: { itemIds: ['@op-02-split-c.clipIds.1'] } },
          { opId: 'op-04-add-d', operationType: 'addClip', params: { mediaId: SOURCE.mediaId, startFrame: 568, sourceInFrame: 1500, sourceOutFrame: 1649 } },
          { opId: 'op-05-trim-d-head', operationType: 'trimClip', params: { itemId: '@op-04-add-d.clipIds.0', edge: 'start', change: 'shrink', frames: 20 } },
          { opId: 'op-06-move-d', operationType: 'moveClip', params: { itemId: '@op-04-add-d.clipIds.0', startFrame: 568 } },
          { opId: 'op-07-split-d', operationType: 'splitClip', params: { itemId: '@op-04-add-d.clipIds.0', frame: 620 } },
          { opId: 'op-08-xfade-c-d', operationType: 'addTransition', params: { leftClipId: '@op-02-split-c.clipIds.0', rightClipId: '@op-04-add-d.clipIds.0', type: 'crossfade', durationInFrames: 14 } },
          { opId: 'op-09-xfade-a-b', operationType: 'addTransition', params: { leftClipId: videoIds[0], rightClipId: videoIds[1], type: 'crossfade', durationInFrames: 12 } },
          { opId: 'op-10-text-1', operationType: 'addText', params: { text: '河北师范大学', startFrame: 20, durationInFrames: 90 } },
          { opId: 'op-11-text-2', operationType: 'addText', params: { text: '校园 · 秋日', startFrame: 330, durationInFrames: 90 } },
          { opId: 'op-12-vol-a', operationType: 'setVolume', params: { itemId: videoIds[0], volumeDb: -6 } },
          { opId: 'op-13-vol-b', operationType: 'setVolume', params: { itemId: videoIds[1], volumeDb: -3 } },
          { opId: 'op-14-vol-d', operationType: 'setVolume', params: { itemId: '@op-04-add-d.clipIds.0', volumeDb: -9 } },
        ],
    }, revision4, { commandId: 't02r1-batch-13' });
    const batchResult = await aiExecutor.execute(batch);
    ids4.commands.push({
      index: 3,
      projectId: p4,
      commandId: batch.commandId,
      operationType: 'batchEdit',
      params: batch.params,
      status: batchResult.status,
      code: batchResult.code,
      revisionBefore: batchResult.revisionBefore,
      revisionAfter: batchResult.revisionAfter,
      affected: batchResult.affected ?? null,
      evidenceFile: writeCommandEvidence(p4, { index: 3, commandId: batch.commandId, status: batchResult.status, code: batchResult.code, revisionBefore: batchResult.revisionBefore, revisionAfter: batchResult.revisionAfter, operationType: 'batchEdit', params: batch.params }),
    });
    if (batchResult.status !== 'applied') throw new Error(`batch failed: ${batchResult.code} ${batchResult.message}`);
    ids4.timelineAfter = timelineView(loadProjectDocument(WORKSPACE, p4).project);

    // --------------------------------------------------------- 05 locked edit --
    const p5 = 'heb05-locked-edit';
    seedProject(p5, 'HEBTU-05 locked edit', 'Two owner-locked shots; an AI batch touching a locked shot is refused as a whole, the unlocked shot can still change');
    evidence.projects[p5] = { commands: await runCommands(aiExecutor, p5, clipOps(SOURCE.mediaId)) };
    const p5Videos = toTimelineV1(loadProjectDocument(WORKSPACE, p5).project)
      .clips.filter((clip) => clip.kind === 'video')
      .sort((a, b) => a.timeline.startFrame - b.timeline.startFrame);
    const lockCommand = {
      ...command(p5, 'lockItems', { items: [{ itemId: p5Videos[1].id }, { itemId: p5Videos[2].id }], reason: 'owner approved these two campus shots' }, ownerExecutor.readState(p5).revision, {
        commandId: 't02r1-owner-lock',
        source: { kind: 'human', actor: 'owner', tool: 'coframe-owner-console.mjs' },
      }),
    };
    const signedLock = signOwnerCommand(
      // normalize first so the digest matches the command the executor verifies
      (await import('../../workbench/src/command-schema.mjs')).validateCommand(lockCommand).command,
      owner,
    );
    const lockResult = await ownerExecutor.execute(signedLock);
    evidence.projects[p5].lock = {
      commandId: signedLock.commandId,
      status: lockResult.status,
      code: lockResult.code,
      revisionAfter: lockResult.revisionAfter,
      lockIds: lockResult.affected?.lockIds ?? null,
      keyId: owner.keyId,
    };
    if (lockResult.status !== 'applied') throw new Error(`owner lock failed: ${lockResult.code} ${lockResult.message}`);

    // AI batch touching a locked shot must be refused whole.
    const revision5 = ownerExecutor.readState(p5).revision;
    const conflict = command(p5, 'batchEdit', {
      batchId: 'hebtu-locked-conflict',
      operations: [
        { opId: 'edit-unlocked', operationType: 'setVolume', params: { itemId: p5Videos[0].id, volumeDb: -6 } },
        { opId: 'trim-locked', operationType: 'trimClip', params: { itemId: p5Videos[1].id, edge: 'end', change: 'shrink', frames: 30 } },
      ],
    }, revision5, { commandId: 't02r1-ai-locked-conflict' });
    const conflictResult = await aiExecutor.execute(conflict);
    evidence.projects[p5].lockedConflict = {
      commandId: conflict.commandId,
      status: conflictResult.status,
      code: conflictResult.code,
      message: conflictResult.message,
      revisionBefore: conflictResult.revisionBefore,
      revisionAfter: conflictResult.revisionAfter,
    };

    // The unlocked shot may still be edited.
    const allowed = await runCommands(aiExecutor, p5, [
      { operationType: 'setVolume', params: { itemId: p5Videos[0].id, volumeDb: -6 } },
      { operationType: 'addText', params: { text: '校园 · 秋日', startFrame: 20, durationInFrames: 90 } },
    ]);
    evidence.projects[p5].commands.push(...allowed);
    evidence.projects[p5].timelineAfter = timelineView(loadProjectDocument(WORKSPACE, p5).project);
    evidence.projects[p5].locksInSidecar = ownerExecutor.readState(p5).locks;

    fs.writeFileSync(path.join(EVIDENCE, 'projects.json'), JSON.stringify(evidence, null, 2));
    // Keep the owner key out of the repo: it is only used in this process.
    console.log(JSON.stringify({ ok: true, projects: Object.keys(evidence.projects), source: SOURCE.assetId }, null, 2));
  } finally {
    await aiExecutor.close();
    await ownerExecutor.close();
  }
}

main().catch((error) => {
  console.error(error?.stack ?? String(error));
  process.exitCode = 1;
});
