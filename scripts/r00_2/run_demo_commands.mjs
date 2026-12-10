/**
 * R00.2.4 demo driver: runs the six real edit operations as versioned commands
 * against the isolated R00.2 workspace, then records every command/result pair
 * as evidence.
 *
 * Usage:
 *   node scripts/r00_2/run_demo_commands.mjs [--reset] [--build]
 *
 * The project document is the authoritative state; ids returned by earlier
 * commands are used by later ones, so the sequence proves real chaining rather
 * than a pre-baked fixture.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION } from '../../workbench/src/command-schema.mjs';
import { EditCommandExecutor } from '../../workbench/src/executor.mjs';
import { toTimelineV1 } from '../../workbench/src/timeline-v1.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const WORKSPACE = path.join(REPO_ROOT, '.tools', 'r00.2', 'workspace');
const FREECUT_ROOT = path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const PROJECT_ID = 'r002-command-demo';
const EVIDENCE = path.join(REPO_ROOT, '.tools', 'r00.2', 'evidence', 'commands');
const VIDEO_MEDIA = 'hoian-arrival';
const MUSIC_MEDIA = 'music-light-audio';

const args = new Set(process.argv.slice(2));

function seedProject() {
  const dir = path.join(WORKSPACE, 'projects', PROJECT_ID);
  fs.rmSync(path.join(dir, 'coframe'), { recursive: true, force: true });
  const project = {
    id: PROJECT_ID,
    name: 'R00.2 Command Demo',
    description: 'Six real edit commands executed by the CoFrame command layer',
    createdAt: Date.now(),
    updatedAt: Date.now(),
    duration: 0,
    schemaVersion: 15,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: {
      tracks: [
        { id: 'track-v1', name: 'V1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 0, kind: 'video', syncLock: true, volume: 0, items: [] },
        { id: 'track-a1', name: 'A1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 1, kind: 'audio', syncLock: true, volume: 0, items: [] },
        { id: 'track-a2', name: 'A2', height: 100, locked: false, visible: true, muted: false, solo: false, order: 2, kind: 'audio', syncLock: true, volume: 0, items: [] },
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
    JSON.stringify({ version: '1.0', mediaIds: [{ id: VIDEO_MEDIA, addedAt: Date.now() }, { id: MUSIC_MEDIA, addedAt: Date.now() + 1 }] }, null, 2),
  );
}

let seq = 0;
function envelope(operationType, params, expectedRevision) {
  seq += 1;
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: `demo-cmd-${String(seq).padStart(4, '0')}`,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    source: { kind: 'ai', actor: 'coframe-demo-planner', tool: 'scripts/r00_2/run_demo_commands.mjs' },
    idempotencyKey: `demo-idem-${String(seq).padStart(4, '0')}`,
    issuedAt: new Date().toISOString(),
  };
}

async function main() {
  if (args.has('--reset') || !fs.existsSync(path.join(WORKSPACE, 'projects', PROJECT_ID, 'coframe', 'edit-state.json'))) {
    seedProject();
  }
  fs.mkdirSync(EVIDENCE, { recursive: true });
  const executor = await EditCommandExecutor.create({
    workspaceRoot: WORKSPACE,
    freecutRoot: FREECUT_ROOT,
    build: args.has('--build'),
  });
  const results = [];
  const run = async (operationType, params) => {
    const revision = executor.readState(PROJECT_ID).revision;
    const command = envelope(operationType, params, revision);
    const result = await executor.execute(command);
    const record = { command, result };
    fs.writeFileSync(
      path.join(EVIDENCE, `${command.commandId}-${operationType}.json`),
      JSON.stringify(record, null, 2),
    );
    console.error(`[${result.status}] ${operationType} rev ${result.revisionBefore}->${result.revisionAfter} ${result.code}`);
    if (result.status !== 'applied') throw new Error(`${operationType} rejected: ${result.code} ${result.message}`);
    results.push(result);
    return result;
  };

  try {
    // 1. addClip: first video clip from a trim window.
    const a = await run('addClip', {
      mediaId: VIDEO_MEDIA,
      startFrame: 0,
      sourceInFrame: 15,
      sourceOutFrame: 105,
    });
    const aVideoId = a.affected.clipIds.find((id) => id) ?? a.affected.clipIds[0];
    // 2. addClip: background music on the audio track.
    await run('addClip', {
      mediaId: MUSIC_MEDIA,
      startFrame: 0,
      durationInFrames: 170,
      trackId: 'track-a2',
    });
    // 3. splitClip: cut the first clip in half at frame 45.
    const split = await run('splitClip', { itemId: aVideoId, frame: 45 });
    const rightId = split.inverse.params.itemIds[0];
    // 4. trimClip: shave 10 frames off the right half's head.
    await run('trimClip', { itemId: rightId, edge: 'start', change: 'shrink', frames: 10 });
    // 5. moveClip: close the gap so the two halves stay contiguous.
    await run('moveClip', { itemId: rightId, startFrame: 45 });
    // 6. addClip: second video clip after the first segment.
    const b = await run('addClip', {
      mediaId: VIDEO_MEDIA,
      startFrame: 80,
      sourceInFrame: 300,
      sourceOutFrame: 390,
    });
    const bVideoId = b.affected.clipIds[0];
    // 7. setVolume: bring the music under the dialogue.
    const musicClip = toTimelineV1(
      JSON.parse(fs.readFileSync(path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json'), 'utf8')),
    ).clips.find((clip) => clip.kind === 'audio' && clip.mediaId === MUSIC_MEDIA);
    await run('setVolume', { itemId: musicClip.id, volumeDb: -6 });
    // 8. addClip + 9. removeClip: prove removal is real, not cosmetic.
    const temp = await run('addClip', {
      mediaId: VIDEO_MEDIA,
      startFrame: 170,
      sourceInFrame: 500,
      sourceOutFrame: 530,
    });
    await run('removeClip', { itemId: temp.affected.clipIds[0] });

    const project = JSON.parse(
      fs.readFileSync(path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json'), 'utf8'),
    );
    const timeline = toTimelineV1(project);
    const summary = {
      projectId: PROJECT_ID,
      projectFile: path.relative(REPO_ROOT, path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json')),
      revision: executor.readState(PROJECT_ID).revision,
      commands: results.map((result) => ({
        commandId: result.commandId,
        operationType: result.operationType,
        status: result.status,
        revisionBefore: result.revisionBefore,
        revisionAfter: result.revisionAfter,
        affected: result.affected,
      })),
      finalTimeline: {
        fps: timeline.project.rate,
        tracks: timeline.tracks.map((track) => ({ id: track.id, kind: track.kind })),
        clips: timeline.clips.map((clip) => ({
          id: clip.id,
          kind: clip.kind,
          mediaId: clip.mediaId,
          trackId: clip.trackId,
          startFrame: clip.timeline.startFrame,
          durationFrames: clip.timeline.durationFrames,
          startUs: clip.timeline.startUs,
          durationUs: clip.timeline.durationUs,
          sourceInFrame: clip.source?.inFrame ?? null,
          sourceOutFrame: clip.source?.outFrame ?? null,
          volumeDb: clip.volumeDb,
          linkedGroupId: clip.linkedGroupId,
        })),
        durationFrames: Math.max(...timeline.clips.map((clip) => clip.timeline.endFrame), 0),
        durationUs: Math.max(...timeline.clips.map((clip) => clip.timeline.endUs), 0),
      },
    };
    fs.writeFileSync(path.join(REPO_ROOT, '.tools', 'r00.2', 'evidence', 'demo-command-summary.json'), JSON.stringify(summary, null, 2));
    console.log(JSON.stringify(summary, null, 2));
  } finally {
    await executor.close();
  }
}

main().catch((error) => {
  console.error(error.stack ?? String(error));
  process.exitCode = 1;
});
