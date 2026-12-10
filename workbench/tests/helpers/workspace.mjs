/**
 * Shared fixtures for R00.2-R1 tests.
 *
 * Every test workspace is created under the OS temp directory so a test can
 * never damage a real user project. Media entries only need `metadata.json`
 * plus a placeholder source file for command execution; real export tests use
 * the real media in `.tools/r00.2/workspace`.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { COMMAND_SCHEMA_VERSION } from '../../src/command-schema.mjs';

export const DEFAULT_MEDIA = [
  {
    id: 'm-video',
    fileName: 'clip.mp4',
    mimeType: 'video/mp4',
    duration: 40,
    fps: 30,
    width: 1280,
    height: 720,
    codec: 'avc',
    audioCodec: 'aac',
  },
  {
    id: 'm-audio',
    fileName: 'music.wav',
    mimeType: 'audio/wav',
    duration: 34,
    fps: 30,
    width: 0,
    height: 0,
    codec: 'pcm',
  },
];

export function createWorkspace({ projectId = 'p1', media = DEFAULT_MEDIA, items = [], tracks } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-r1-'));
  const projectDir = path.join(root, 'projects', projectId);
  fs.mkdirSync(projectDir, { recursive: true });

  const project = {
    id: projectId,
    name: 'R00.2-R1 fixture',
    description: 'isolated test project',
    createdAt: 1796000000000,
    updatedAt: 1796000000000,
    duration: 0,
    schemaVersion: 15,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: {
      tracks: tracks ?? [
        { id: 'track-v1', name: 'V1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 0, kind: 'video', syncLock: true, volume: 0, items: [] },
        { id: 'track-a1', name: 'A1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 1, kind: 'audio', syncLock: true, volume: 0, items: [] },
      ],
      items,
      currentFrame: 0,
      zoomLevel: 1,
      transitions: [],
      keyframes: [],
      masterBusDb: 0,
    },
  };
  fs.writeFileSync(path.join(projectDir, 'project.json'), JSON.stringify(project, null, 2));
  fs.writeFileSync(
    path.join(projectDir, 'media-links.json'),
    JSON.stringify({ version: '1.0', mediaIds: media.map((entry, index) => ({ id: entry.id, addedAt: 1796000000000 + index })) }, null, 2),
  );

  for (const entry of media) {
    const dir = path.join(root, 'media', entry.id);
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, entry.fileName), 'placeholder-source');
    fs.writeFileSync(
      path.join(dir, 'metadata.json'),
      JSON.stringify(
        {
          id: entry.id,
          storageType: 'workspace',
          fileName: entry.fileName,
          fileSize: 18,
          mimeType: entry.mimeType,
          duration: entry.duration,
          width: entry.width,
          height: entry.height,
          fps: entry.fps,
          codec: entry.codec,
          audioCodec: entry.audioCodec ?? null,
          audioCodecSupported: true,
          videoCodecSupported: true,
          tags: [],
          createdAt: 1796000000000,
          updatedAt: 1796000000000,
        },
        null,
        2,
      ),
    );
  }

  return { root, projectId, project, projectDir, coframeDir: path.join(projectDir, 'coframe') };
}

export function readProject(root, projectId) {
  return JSON.parse(fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8'));
}

export function readStateFile(root, projectId) {
  return JSON.parse(fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'edit-state.json'), 'utf8'));
}

export function readLines(file) {
  if (!fs.existsSync(file)) return [];
  return fs
    .readFileSync(file, 'utf8')
    .split('\n')
    .filter((line) => line.trim().length > 0)
    .map((line) => JSON.parse(line));
}

let seq = 0;

export function makeCommand({ projectId, operationType, params, expectedRevision, commandId, idempotencyKey, source }) {
  seq += 1;
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: commandId ?? `cmd-${seq}`,
    projectId,
    expectedRevision,
    operationType,
    params,
    source: source ?? { kind: 'system', actor: 'r00.2-r1-test', tool: 'node:test' },
    idempotencyKey: idempotencyKey ?? `idem-${seq}`,
  };
}
